"""Calm-mode pacing for GLORIX worker/account usage.

Why this exists (2026-12-19): after the OB56 engine ports and the
banned-bot purge landed, live logs showed fresh replacement bots being
permanently banned within ~40-160s of worker launch. The purge/replace
loop worked, but it fed fresh accounts into bans: the pool burned from
40 to 9, squads sat at 1-2/4, and the old 6/h replacement cap was hit.
Calm mode makes bot usage gentle and deliberate:

* replacements are capped (default 1/hour/squad) and delayed after a
  purge (default 10 min) instead of launching instantly;
* a pool bot must age (default 30 min) before any worker launches on it;
* the watchdog tops a squad up at most once per cooldown (default
  10 min) and restarts dropped workers with a growing backoff
  (60s -> 120s -> ... -> 10 min cap) instead of instant re-logins;
* at most N workers run at once (default 8); extra workers queue;
* worker starts are staggered (default 25s apart) so a boot does not
  fire 20+ logins in the same second.

Everything is env-tunable; set CALM_ENABLED=0 to fall back to the old
pacing defaults. Log lines from this module are prefixed [CALM].

This module is deliberately dependency-free (stdlib only) so the pacing
logic can be unit-tested without importing the web app or the engine.
"""

import asyncio
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple


# ==================== ENV KNOBS ====================

def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float, lo: float = 0.0, hi: float = 86400.0) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return float(default)
    try:
        return max(lo, min(hi, float(raw)))
    except Exception:
        return float(default)


def _env_int(name: str, default: int, lo: int = 0, hi: int = 100000) -> int:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return int(default)
    try:
        return max(lo, min(hi, int(float(raw))))
    except Exception:
        return int(default)


CALM_ENABLED = _env_bool("CALM_ENABLED", True)

# Per-squad replacement cap (successful replacements per rolling hour).
REPLACEMENT_MAX_PER_HOUR = _env_int(
    "CALM_REPLACEMENT_MAX_PER_HOUR", 1 if CALM_ENABLED else 6, 0, 100)
# Minimum seconds between a purge (dead bot removed) and its replacement launch.
REPLACEMENT_DELAY_SEC = _env_float(
    "CALM_REPLACEMENT_DELAY_SEC", 600 if CALM_ENABLED else 0)
# Minimum pool age (seconds since pooled_at) before a worker may launch.
MIN_POOL_AGE_SEC = _env_float(
    "CALM_MIN_POOL_AGE_SEC", 1800 if CALM_ENABLED else 0, 0, 7 * 86400)
# Watchdog: at most one top-up attempt per squad per this many seconds.
TOPUP_COOLDOWN_SEC = _env_float(
    "CALM_TOPUP_COOLDOWN_SEC", 600 if CALM_ENABLED else 120)
# Worker restart/reconnect backoff: base, doubling per consecutive drop.
WORKER_BACKOFF_BASE_SEC = _env_float(
    "CALM_WORKER_BACKOFF_BASE_SEC", 60 if CALM_ENABLED else 0, 0, 3600)
WORKER_BACKOFF_MAX_SEC = _env_float(
    "CALM_WORKER_BACKOFF_MAX_SEC", 600, 0, 86400)
# Global cap on simultaneously active workers; extras queue.
MAX_WORKERS = _env_int(
    "CALM_MAX_WORKERS", 8 if CALM_ENABLED else 1000, 1, 1000)
# Minimum spacing between worker starts.
STAGGER_SEC = _env_float(
    "CALM_STAGGER_SEC", 25 if CALM_ENABLED else 0, 0, 3600)


def summary() -> str:
    return (
        f"enabled={CALM_ENABLED} replacement_cap={REPLACEMENT_MAX_PER_HOUR}/h "
        f"replacement_delay={int(REPLACEMENT_DELAY_SEC)}s "
        f"min_pool_age={int(MIN_POOL_AGE_SEC)}s "
        f"topup_cooldown={int(TOPUP_COOLDOWN_SEC)}s "
        f"backoff={int(WORKER_BACKOFF_BASE_SEC)}s->{int(WORKER_BACKOFF_MAX_SEC)}s "
        f"max_workers={MAX_WORKERS} stagger={int(STAGGER_SEC)}s"
    )


# ==================== BACKOFF ====================

def backoff_delay(streak: int, base: float = WORKER_BACKOFF_BASE_SEC,
                  cap: float = WORKER_BACKOFF_MAX_SEC) -> float:
    """Delay before restart attempt #streak (1-based): base, 2*base, ... cap."""
    try:
        s = int(streak)
    except Exception:
        s = 0
    if s <= 0 or base <= 0:
        return 0.0
    return min(float(cap), float(base) * (2 ** (s - 1)))


class BackoffTracker:
    """Per-key restart backoff: each restart pushes the next allowed
    restart further out; reset() when the worker is seen healthy."""

    def __init__(self, base: float = WORKER_BACKOFF_BASE_SEC,
                 cap: float = WORKER_BACKOFF_MAX_SEC):
        self.base = float(base)
        self.cap = float(cap)
        self._streak: Dict[str, int] = {}
        self._next_at: Dict[str, float] = {}

    def record_restart(self, key: str, now: Optional[float] = None) -> float:
        """Register a restart; returns the backoff that now applies."""
        now = time.time() if now is None else float(now)
        key = str(key)
        streak = self._streak.get(key, 0) + 1
        self._streak[key] = streak
        delay = backoff_delay(streak, self.base, self.cap)
        self._next_at[key] = now + delay
        return delay

    def allowed(self, key: str, now: Optional[float] = None) -> bool:
        now = time.time() if now is None else float(now)
        return now >= self._next_at.get(str(key), 0.0)

    def remaining(self, key: str, now: Optional[float] = None) -> float:
        now = time.time() if now is None else float(now)
        return max(0.0, self._next_at.get(str(key), 0.0) - now)

    def streak(self, key: str) -> int:
        return self._streak.get(str(key), 0)

    def reset(self, key: str) -> None:
        self._streak.pop(str(key), None)
        self._next_at.pop(str(key), None)


# ==================== REPLACEMENT PACING ====================

class ReplacementPacer:
    """Per-squad replacement cap + post-purge delay.

    check() -> (allowed, reason, retry_after_sec). The delay is checked
    first (it is the more common hold right after a purge), then the
    rolling-hour cap of successful replacements.
    """

    def __init__(self, max_per_hour: int = REPLACEMENT_MAX_PER_HOUR,
                 delay_sec: float = REPLACEMENT_DELAY_SEC,
                 window_sec: float = 3600.0):
        self.max_per_hour = max(0, int(max_per_hour))
        self.delay_sec = float(delay_sec)
        self.window_sec = float(window_sec)
        self._replacements: Dict[str, List[float]] = {}
        self._last_purge: Dict[str, float] = {}

    def record_purge(self, gid: str, now: Optional[float] = None) -> None:
        now = time.time() if now is None else float(now)
        self._last_purge[str(gid)] = now

    def replacements_last_hour(self, gid: str, now: Optional[float] = None) -> int:
        now = time.time() if now is None else float(now)
        lst = [t for t in self._replacements.get(str(gid), [])
               if now - t < self.window_sec]
        self._replacements[str(gid)] = lst
        return len(lst)

    def check(self, gid: str, now: Optional[float] = None) -> Tuple[bool, str, float]:
        now = time.time() if now is None else float(now)
        gid = str(gid)
        last_purge = self._last_purge.get(gid)
        if last_purge is not None and self.delay_sec > 0:
            elapsed = now - last_purge
            if elapsed < self.delay_sec:
                return (False,
                        f"post-purge delay ({int(elapsed)}s of {int(self.delay_sec)}s)",
                        self.delay_sec - elapsed)
        recent = self.replacements_last_hour(gid, now)
        if recent >= self.max_per_hour:
            lst = self._replacements.get(gid, [])
            retry = self.window_sec - (now - min(lst)) if lst else self.window_sec
            return (False,
                    f"replacement cap reached ({recent}/{self.max_per_hour} this hour)",
                    max(0.0, retry))
        return (True, "ok", 0.0)

    def record_replacement(self, gid: str, now: Optional[float] = None) -> None:
        now = time.time() if now is None else float(now)
        self._replacements.setdefault(str(gid), []).append(now)


# ==================== COOLDOWN GATE (watchdog top-ups) ====================

class CooldownGate:
    """At most one successful try_acquire per key per cooldown window."""

    def __init__(self, cooldown_sec: float = TOPUP_COOLDOWN_SEC):
        self.cooldown_sec = float(cooldown_sec)
        self._last: Dict[str, float] = {}

    def try_acquire(self, key: str, now: Optional[float] = None) -> bool:
        now = time.time() if now is None else float(now)
        key = str(key)
        if now - self._last.get(key, 0.0) >= self.cooldown_sec:
            self._last[key] = now
            return True
        return False

    def remaining(self, key: str, now: Optional[float] = None) -> float:
        now = time.time() if now is None else float(now)
        return max(0.0, self.cooldown_sec - (now - self._last.get(str(key), 0.0)))


# ==================== POOL AGING ====================

def account_age_sec(acc: Dict[str, Any], now: Optional[float] = None) -> Optional[float]:
    """Seconds since the account entered the pool, or None if unknown."""
    try:
        pooled_at = float((acc or {}).get("pooled_at") or 0)
    except Exception:
        return None
    if pooled_at <= 0:
        return None
    now = time.time() if now is None else float(now)
    return now - pooled_at


def is_aged(acc: Dict[str, Any], min_age_sec: float = MIN_POOL_AGE_SEC,
            now: Optional[float] = None) -> bool:
    """True when the pool account is old enough to launch a worker on.

    Unknown age (no pooled_at) counts as young: pool_add always stamps
    pooled_at, so a missing stamp means the account did not come through
    the pool aging path.
    """
    if min_age_sec <= 0:
        return True
    age = account_age_sec(acc, now)
    return age is not None and age >= float(min_age_sec)


def select_aged(accounts: List[Dict[str, Any]],
                min_age_sec: float = MIN_POOL_AGE_SEC,
                now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], int]:
    """Split accounts into (aged in input order, young count)."""
    aged: List[Dict[str, Any]] = []
    young = 0
    for a in accounts or []:
        if is_aged(a, min_age_sec, now):
            aged.append(a)
        else:
            young += 1
    return aged, young


def young_ready_in_sec(accounts: List[Dict[str, Any]],
                       min_age_sec: float = MIN_POOL_AGE_SEC,
                       now: Optional[float] = None) -> Optional[float]:
    """Seconds until the next young account crosses the age threshold."""
    now = time.time() if now is None else float(now)
    best: Optional[float] = None
    for a in accounts or []:
        age = account_age_sec(a, now)
        if age is None:
            continue
        wait = float(min_age_sec) - age
        if wait > 0 and (best is None or wait < best):
            best = wait
    return best


# ==================== STAGGER + WORKER GATE ====================

class StaggerScheduler:
    """Hands out start times spaced at least stagger_sec apart."""

    def __init__(self, stagger_sec: float = STAGGER_SEC):
        self.stagger_sec = float(stagger_sec)
        self._next: float = 0.0

    def assign(self, now: float) -> float:
        start = max(float(now), self._next)
        self._next = start + self.stagger_sec
        return start

    def reset(self) -> None:
        self._next = 0.0


class WorkerGate:
    """Caps simultaneously active workers and staggers their starts.

    run(uid, coro_factory) waits for a free slot, then for its stagger
    start time, then runs the worker coroutine to completion (workers
    are long-lived, so a slot is held for the worker's lifetime).
    Cancellation while queued/staggering never consumes a slot.
    """

    def __init__(self, max_workers: int = MAX_WORKERS,
                 stagger_sec: float = STAGGER_SEC,
                 log: Optional[Callable[[str], None]] = None):
        self.max_workers = max(1, int(max_workers))
        self.stagger_sec = float(stagger_sec)
        self._log = log
        self._sem: Optional[asyncio.Semaphore] = None
        self._lock: Optional[asyncio.Lock] = None
        self._scheduler = StaggerScheduler(self.stagger_sec)
        self.pending: set = set()   # queued for a slot or staggering
        self.active: set = set()    # worker coroutine running

    def _ensure(self) -> None:
        if self._sem is None:
            self._sem = asyncio.Semaphore(self.max_workers)
            self._lock = asyncio.Lock()

    def _emit(self, msg: str) -> None:
        if self._log is not None:
            try:
                self._log(msg)
            except Exception:
                pass

    def is_pending(self, uid: str) -> bool:
        return str(uid) in self.pending

    def stats(self) -> Dict[str, Any]:
        return {
            "max_workers": self.max_workers,
            "stagger_sec": self.stagger_sec,
            "active": len(self.active),
            "pending": len(self.pending),
        }

    async def run(self, uid: str, coro_factory: Callable[[], Any]) -> None:
        self._ensure()
        uid = str(uid)
        self.pending.add(uid)
        try:
            async with self._sem:
                if self.stagger_sec > 0:
                    async with self._lock:
                        now = time.monotonic()
                        start = self._scheduler.assign(now)
                        wait = start - now
                    if wait > 0.01:
                        self._emit(
                            f"[CALM] Worker {uid} staggered start in {wait:.0f}s "
                            f"(active {len(self.active)}/{self.max_workers}, "
                            f"queued {len(self.pending)})")
                        await asyncio.sleep(wait)
                self.pending.discard(uid)
                self.active.add(uid)
                try:
                    await coro_factory()
                finally:
                    self.active.discard(uid)
        finally:
            self.pending.discard(uid)
