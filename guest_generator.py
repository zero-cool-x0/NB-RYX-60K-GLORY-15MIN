# -*- coding: utf-8 -*-
"""
GLORIX — Fast & Stable Guest Account Generator, Bio Updater & Clan Join Helper
- Direct-IP Smart Sequential Pacing & Debounced 429 Circuit Breaker
- Rotating HTTP/HTTPS Proxy Support + Auto Dead-Proxy Cooldown
- Legacy + v2 Token Grant Fallback, Reliable GetLoginData & Clan Join Retries
- Non-429 Top-Up Pass so 4-Bot Squads Complete Reliably
"""

import hmac
import hashlib
import re
import httpx
import requests
from requests.adapters import HTTPAdapter
import string
import random
import secrets
import json
import time
import os
import uuid
import threading
import unicodedata
import storage
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Optional, List, Any, Tuple

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import urllib3
import socket

try:
    import db
except Exception:
    db = None

try:
    import reqClan_pb2
except Exception:
    reqClan_pb2 = None

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    import urllib3.util.connection as _u3_conn
    _u3_conn.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

# ==================== CONFIG ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.abspath(
    os.environ.get("ABIR_DATA_DIR")
    or os.environ.get("DATA_DIR")
    or os.path.join(CURRENT_DIR, "data")
)
os.makedirs(DATA_DIR, exist_ok=True)
ACCOUNTS_FILE = os.path.join(DATA_DIR, "accounts.json")
DEVICES_FILE = os.path.join(DATA_DIR, "devices.json")
PROXIES_FILE = os.path.join(DATA_DIR, "proxies.txt")

try:
    GEN_MAX_WORKERS = max(4, min(24, int(os.environ.get("GEN_MAX_WORKERS", "16") or "16")))
except (TypeError, ValueError):
    GEN_MAX_WORKERS = 16

try:
    DIRECT_REGISTER_GAP = max(1.2, min(5.0, float(os.environ.get("DIRECT_REGISTER_GAP", "2.3") or "2.3")))
except (TypeError, ValueError):
    DIRECT_REGISTER_GAP = 2.3

REGISTER_DELAY_SEC = 0.0

_RAW_PROXY_ENV = str(
    os.environ.get("PROXY_URLS")
    or os.environ.get("PROXY_URL")
    or os.environ.get("GEN_PROXY_LIST")
    or ""
).strip()


class Config:
    ACCOUNTS_FILE = ACCOUNTS_FILE
    API_HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    API_SECRET_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"

    AES_KEY = b"4>!?DMF*4U+:T$.4"
    AES_IV = b"tru1*eN!tIC.b}j~"

    CLIENT_SECRET = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    APP_ID = 100067
    RELEASE_VER = "OB56"
    GAME_VERSION = "1.135.3"
    GAME_VERSION_CODE = "2019121489"
    GA_SV = str(int(time.time()))
    UNITY_VERSION = "2018.4.12f1"

    URL_GUEST_REGISTER = "https://100067.connect.garena.com/api/v2/oauth/guest:register"
    URL_TOKEN_GRANT = "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant"
    URL_TOKEN_GRANT_LEGACY = "https://100067.connect.garena.com/oauth/guest/token/grant"
    URL_MAJOR_LOGIN = "https://loginbp.ppmainecoonghj.com/MajorLogin"
    URL_MAJOR_REGISTER = "https://loginbp.ppmainecoonghj.com/MajorRegister"
    URL_NEWBIE_CHOICE = "https://loginbp.ppmainecoonghj.com/ChooseNewbieChoice"
    URL_GETLOGIN_IND = "https://clientbp.freefireind.in/GetLoginData"

    REGION_LANG = {
        "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
        "ME": "ar", "CIS": "ru", "TH": "th", "EU": "en", "US": "en",
        "SAC": "es", "LK": "en", "VN": "vi", "BR": "pt", "NA": "en"
    }

    BRAND = "GLORIX"
    PASSWORD_PREFIX = "ABIR"
    NICK_PREFIX = os.environ.get("BOT_NAME_PREFIX", "ɴʙʀʏx") or "ɴʙʀʏx"


REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228", "103.205.180.12", "103.108.144.50"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18", "117.211.89.20"],
    "ME": ["178.130.120.15", "82.167.12.33", "212.100.220.14"],
    "SG": ["103.252.112.5", "118.189.15.22", "165.225.112.44"],
    "ID": ["103.10.66.12", "180.252.88.19", "114.124.200.55"],
    "PK": ["110.37.224.15", "182.185.120.25"],
    "VN": ["14.161.20.15", "113.160.224.10", "171.244.10.18"],
    "TH": ["1.46.128.10", "49.228.100.12", "171.96.200.14"],
    "BR": ["177.71.128.15", "187.45.192.20", "200.160.2.10"],
    "NA": ["104.244.42.10", "172.56.21.14", "198.51.100.22"],
    "US": ["104.244.42.10", "172.56.21.14", "198.51.100.22"],
    "SAC": ["181.48.10.12", "190.210.44.15"],
    "EU": ["185.60.112.15", "195.12.230.20"],
}

REGIONAL_AREAS = {
    "BD": [("Dhaka", "A"), ("Chittagong", "B"), ("Rajshahi", "C"), ("Sylhet", "E"), ("Khulna", "D")],
    "IND": [("Mumbai", "A"), ("Delhi", "B"), ("Bangalore", "C"), ("Kolkata", "D")],
    "ME": [("Riyadh", "A"), ("Dubai", "B"), ("Jeddah", "C"), ("Cairo", "D")],
    "SG": [("Singapore", "A")],
    "ID": [("Jakarta", "A"), ("Surabaya", "B"), ("Bandung", "C")],
    "PK": [("Karachi", "A"), ("Lahore", "B"), ("Islamabad", "C")],
    "VN": [("Hanoi", "A"), ("Ho Chi Minh", "B")],
    "TH": [("Bangkok", "A"), ("Chiang Mai", "B")],
    "BR": [("Sao Paulo", "A"), ("Rio de Janeiro", "B")],
    "NA": [("New York", "A"), ("Los Angeles", "B")],
    "US": [("New York", "A"), ("Los Angeles", "B")],
    "SAC": [("Bogota", "A"), ("Lima", "B")],
    "EU": [("Frankfurt", "A"), ("London", "B")],
}

DEVICES = [
    ("samsung SM-E135F", "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)", "Mali-G52", "OpenGL ES 3.2 v1.r38p1-01bet0-mbs2v41_0.6d20ec041e51b2f2d25dfc265586ebe8"),
]

DEVICE_MODELS = [
    ("samsung SM-E135F", "14"),
]

USER_AGENTS = [
    "GarenaMSDK/4.0.44(samsung SM-E135F;Android 14;bn;BD;app 1.135.3 2019121489;)",
    "GarenaMSDK/4.0.44(Samsung SM-E135F;Android 14;en;BD;app 1.135.3 2019121489;)",
]

FIELD_22 = bytes.fromhex(
    "474752450101010074020000a1c032da9739fca9d42675b36ae2d8bb1eb62363db9e9aacf5e31b69bba429f196af2a8d"
    "07fc613241718f7b614109fa3ad737f74ed07d8102719606abe4a08b9535b4edebc820f32a71b5ec6c13691b95ff26dc"
    "3fc04c7b56961743ba398580cc82fe653005f417a05814f4d9a724a4b0c88954c141c765de7ee4833cf72db56cb65b04"
    "1440fbc85cb901eb6a8c391989645e18233d40eb488411d71cda9af027b9746d05a8d4eafa737db9dd4a876eee8ccb5a"
    "7d76ae9ac3c786a2e601bc0ebd50696a34b3b0e0e6ba74b4608cd73b3a513acda9eddc05d23dad74b4840d99e1c7abb7"
    "d880c1519806124ba63aeda42a5658e45b7311d5a7d0e1d1e17c95bb83c9f23c6d5ffa32ef2aa1314084727fff95704f"
    "5194e2f79cd02c5dd5407a31fade65f53246d7f1f2672ebad8ecbd5cef2f55358f20307b80642f2b694bb34bb51a3eeb"
    "f615f9e0dc8157f15adea4fb1187daeaf11141c5f4299bdfebf5da802ffcaa2d2c1dcda0ecba2af2fb95a03a93a60189"
    "508f1d55a3e8759fc12f1589a40be776f941250127a3a4c50cfb3c5272201181c615a479ff73b269f4d0ad427ec9579fe"
    "c714ce46821db1285f3aa6c4ac08c18d209dd1db665c497f24926fb63ffc299236bc12b8b0a8eec7b02fa1bd2a0d163b"
    "52520706a96aeda5b715144ad6f43760ac1b8e64d5513c4eb0a7beb8f1fc45acc92a8f7cee77fee3e3411a94fb81921a"
    "b347a61284d2031899677a0efe11a4fa40a46e53ff3d9e1e333de215eeaab16d8f16885c45f1a11cf28d4fe3d08f58d3"
    "4a0a326bb9bc4374fc5ebf3f8df781630b04d106791397c26a37f891aeb1722b72c3c21789f0753d63d508b2705d62a4b"
    "5671aefae8e902c041dea04bdbf71523a85bbbb3798e162133017d4751665cd1f6f3959dd5d48d7873541b8c0ade5731"
    "e94b8177f6b089"
)
KEYSTREAM = bytes([
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30,
    0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31,
    0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30
])

_VERSION_CONFIG_CACHE: Dict[str, Tuple[float, Tuple[str, str, str, str, str]]] = {}
_VERSION_CACHE_TTL = 1800.0
_VERCFG_SIGN_CACHE: Dict[str, str] = {"IND": "1.763c4ba554933976", "BD": "1.d730388340c30660", "SG": "1.f03abb0051baf3c6"}
DEFAULT_VERCFG_SIGN = "1.d730388340c30660"
_HTTP_REL_OVERRIDE: Dict[str, str] = {}


def _rel_candidates(release_v: str, host: str = "default") -> List[str]:
    rv = str(release_v or "OB56").strip() or "OB56"
    if rv == "OB55":
        rv = "OB56"
    return [rv]
_FILE_LOCK = threading.Lock()
_CACHE_LOCK = threading.Lock()
_VER_FETCH_LOCK = threading.Lock()
_POOL_LOCK = threading.Lock()
_SHARED_GEN_POOL: Optional[ThreadPoolExecutor] = None

# Proxy pool management + dead-proxy cooldown tracking
_IP_LOCK = threading.Lock()
_PROXY_LIST_CACHE: List[str] = []
_PROXY_RR_IDX: int = 0
_PROXY_BAD_UNTIL: Dict[str, float] = {}

# Direct-IP sequential pacing + debounced 429 circuit breaker
_DIRECT_REG_LOCK = threading.Lock()
_DIRECT_SEM = threading.BoundedSemaphore(1)
_DIRECT_NEXT_AT: float = 0.0
_DIRECT_STRIKES: int = 0
_DIRECT_LAST_429: float = 0.0
_DIRECT_COOLDOWN_UNTIL: float = 0.0


def _acquire_direct_register_slot() -> Tuple[bool, int]:
    """
    Strictly pace direct-IP guest:register calls and respect active 429 cooldown.
    Returns (allowed, wait_remaining_sec).
    """
    global _DIRECT_NEXT_AT, _DIRECT_STRIKES
    while True:
        wait_for = 0.0
        with _DIRECT_REG_LOCK:
            now = time.time()
            if _DIRECT_COOLDOWN_UNTIL > now:
                return False, max(1, int(_DIRECT_COOLDOWN_UNTIL - now))
            if _DIRECT_STRIKES > 0 and (now - _DIRECT_LAST_429) > 120.0:
                _DIRECT_STRIKES = 0
            if now < _DIRECT_NEXT_AT:
                wait_for = _DIRECT_NEXT_AT - now
            else:
                gap = DIRECT_REGISTER_GAP if _DIRECT_STRIKES == 0 else min(5.0, DIRECT_REGISTER_GAP + 0.8 * _DIRECT_STRIKES)
                _DIRECT_NEXT_AT = now + gap + random.uniform(0.2, 0.65)
                return True, 0
        time.sleep(min(wait_for, 1.0))


def _report_direct_register_429(retry_after_hdr: Optional[str] = None) -> int:
    global _DIRECT_NEXT_AT, _DIRECT_STRIKES, _DIRECT_LAST_429, _DIRECT_COOLDOWN_UNTIL
    with _DIRECT_REG_LOCK:
        now = time.time()
        if (now - _DIRECT_LAST_429) >= 4.0 or _DIRECT_STRIKES == 0:
            _DIRECT_STRIKES = min(4, _DIRECT_STRIKES + 1)
        _DIRECT_LAST_429 = now
        cd = 12 * (2 ** (_DIRECT_STRIKES - 1))  # 12s -> 24s -> 48s -> 60s max
        if retry_after_hdr and str(retry_after_hdr).strip().isdigit():
            cd = max(cd, int(str(retry_after_hdr).strip()))
        cd = min(65, max(10, cd))
        _DIRECT_COOLDOWN_UNTIL = max(_DIRECT_COOLDOWN_UNTIL, now + cd)
        _DIRECT_NEXT_AT = max(_DIRECT_NEXT_AT, _DIRECT_COOLDOWN_UNTIL)
        return max(1, int(_DIRECT_COOLDOWN_UNTIL - now))


def _report_direct_register_ok() -> None:
    global _DIRECT_STRIKES, _DIRECT_COOLDOWN_UNTIL
    with _DIRECT_REG_LOCK:
        _DIRECT_COOLDOWN_UNTIL = 0.0
        if _DIRECT_STRIKES > 0:
            _DIRECT_STRIKES = max(0, _DIRECT_STRIKES - 1)


def _normalize_proxy_line(raw: str) -> Optional[str]:
    s = str(raw or "").strip()
    if not s or s.startswith("#"):
        return None
    if "://" in s:
        return s
    parts = s.split(":")
    if len(parts) == 2:
        return f"http://{parts[0]}:{parts[1]}"
    if len(parts) == 4:
        return f"http://{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"
    return None


def reload_proxies(extra_raw: str = "") -> List[str]:
    global _PROXY_LIST_CACHE
    raw_items: List[str] = []
    src = extra_raw or _RAW_PROXY_ENV
    if src:
        raw_items.extend(re.split(r"[\n,;]+", src))
    raw_items.extend(storage.kv_get_text("proxies", "").splitlines())
    cleaned, seen = [], set()
    for item in raw_items:
        p = _normalize_proxy_line(item)
        if p and p not in seen:
            seen.add(p)
            cleaned.append(p)
    with _IP_LOCK:
        _PROXY_LIST_CACHE = cleaned
        for k in list(_PROXY_BAD_UNTIL.keys()):
            if k not in seen:
                _PROXY_BAD_UNTIL.pop(k, None)
    return cleaned


def save_proxies_text(raw_text: str) -> List[str]:
    lines = []
    for line in str(raw_text or "").splitlines():
        p = _normalize_proxy_line(line)
        if p:
            lines.append(p)
    with _FILE_LOCK:
        storage.kv_set_text("proxies", "\n".join(lines) + ("\n" if lines else ""))
    with _IP_LOCK:
        _PROXY_BAD_UNTIL.clear()
    return reload_proxies()


def get_proxies_text() -> str:
    txt = storage.kv_get_text("proxies", "")
    if txt:
        return txt
    return "\n".join(_PROXY_LIST_CACHE)


def get_proxy_count() -> int:
    with _IP_LOCK:
        return len(_PROXY_LIST_CACHE)


reload_proxies()


def get_cooldown_remaining() -> int:
    with _DIRECT_REG_LOCK:
        rem = int(_DIRECT_COOLDOWN_UNTIL - time.time())
        return max(0, rem)


def get_cooldown_info() -> Tuple[int, str]:
    rem = get_cooldown_remaining()
    if rem > 0:
        return rem, f"Garena rate-limit cooldown ({rem}s left) — configure proxies in Admin Panel to bypass"
    return 0, ""


def get_cooldown_status() -> Dict[str, Any]:
    rem = get_cooldown_remaining()
    return {
        "cooling_down": rem > 0,
        "remaining": rem,
        "strikes": _DIRECT_STRIKES,
        "proxies": get_proxy_count(),
        "pool": pool_status(),
    }


# ==================== Ready-account pool ====================
# Pre-generated guest accounts kept ready so squad launches do not have to hit
# Garena's register endpoint at launch time (the source of 429 failures on a
# single direct IP). A background refiller tops the pool up slowly during idle
# time; launches draw from the pool first and only generate on demand for any
# shortfall. Pool accounts are real guest accounts (also saved to accounts.json
# by create_one) and bots re-login with uid+password at start, so a pooled
# account stays usable even if its stored token ages.
POOL_FILE = os.path.join(DATA_DIR, "pool_accounts.json")
POOL_TARGET = max(0, min(200, int(os.environ.get("POOL_TARGET_ACCOUNTS", "40") or "40")))
POOL_MAX_AGE_SEC = 7 * 86400
_POOL_LOCK = threading.Lock()

# Keep in sync with app.py's _DEAD_KV_KEY: accounts app.py has marked
# permanently dead (banned / login-dead) must never be drawn from the pool.
DEAD_KV_KEY = "dead_accounts"


def _dead_uid_set() -> set:
    try:
        d = storage.kv_get(DEAD_KV_KEY)
        if isinstance(d, dict):
            return {str(x) for x in d.get("uids", [])}
        if isinstance(d, list):
            return {str(x) for x in d}
    except Exception:
        pass
    return set()


def _pool_load() -> List[Dict[str, Any]]:
    d = storage.kv_get("pool_accounts")
    items = d if isinstance(d, list) else []
    now = time.time()
    dead = _dead_uid_set()
    fresh = []
    removed = 0
    for a in items:
        if not isinstance(a, dict) or not a.get("uid") or not a.get("password"):
            removed += 1
            continue
        if str(a.get("uid")) in dead:
            # Permanently dead/banned — purge from the pool for good so
            # pool_count drops and the refiller tops the pool back up.
            removed += 1
            continue
        if now - float(a.get("pooled_at") or 0) > POOL_MAX_AGE_SEC:
            removed += 1
            continue
        fresh.append(a)
    if removed:
        try:
            _pool_save(fresh)
        except Exception:
            pass
    return fresh


def _pool_save(items: List[Dict[str, Any]]) -> None:
    storage.kv_set("pool_accounts", items)


def pool_status() -> Dict[str, Any]:
    with _POOL_LOCK:
        items = _pool_load()
    by_region: Dict[str, int] = {}
    for a in items:
        r = str(a.get("region") or "BD").upper()
        by_region[r] = by_region.get(r, 0) + 1
    return {"total": len(items), "by_region": by_region, "target": POOL_TARGET}


def pool_count(region: str) -> int:
    r = str(region or "BD").upper()
    with _POOL_LOCK:
        return sum(1 for a in _pool_load() if str(a.get("region") or "BD").upper() == r)


def pool_take(region: str, count: int) -> List[Dict[str, Any]]:
    """Pop up to `count` ready accounts for `region` (oldest first)."""
    r = str(region or "BD").upper()
    want = max(0, int(count or 0))
    if want == 0:
        return []
    with _POOL_LOCK:
        items = _pool_load()
        taken: List[Dict[str, Any]] = []
        rest: List[Dict[str, Any]] = []
        for a in items:
            if len(taken) < want and str(a.get("region") or "BD").upper() == r:
                taken.append(a)
            else:
                rest.append(a)
        if taken:
            _pool_save(rest)
        return taken


def pool_take_aged(region: str, count: int, min_age_sec: float) -> List[Dict[str, Any]]:
    """Pop up to `count` accounts aged >= min_age_sec (oldest first).

    Calm mode: young accounts stay in the pool to age; only aged ones are
    handed out for worker launches. min_age_sec <= 0 behaves like pool_take.
    """
    r = str(region or "BD").upper()
    want = max(0, int(count or 0))
    if want == 0:
        return []
    min_age = float(min_age_sec or 0)
    now = time.time()
    with _POOL_LOCK:
        items = _pool_load()
        taken: List[Dict[str, Any]] = []
        rest: List[Dict[str, Any]] = []
        for a in items:
            age = now - float(a.get("pooled_at") or 0)
            if len(taken) < want and str(a.get("region") or "BD").upper() == r and age >= min_age:
                taken.append(a)
            else:
                rest.append(a)
        if taken:
            _pool_save(rest)
        return taken


def pool_age_stats(region: str, min_age_sec: float) -> Dict[str, Any]:
    """Aged/young counts for `region` plus seconds until the next young
    account crosses the age threshold (None when no young account waits)."""
    r = str(region or "BD").upper()
    min_age = float(min_age_sec or 0)
    now = time.time()
    aged = 0
    young = 0
    ready_in: Optional[float] = None
    with _POOL_LOCK:
        items = _pool_load()
    for a in items:
        if str(a.get("region") or "BD").upper() != r:
            continue
        age = now - float(a.get("pooled_at") or 0)
        if age >= min_age:
            aged += 1
        else:
            young += 1
            wait = min_age - age
            if ready_in is None or wait < ready_in:
                ready_in = wait
    return {"aged": aged, "young": young, "young_ready_in_sec": ready_in}


def pool_add(accounts: List[Dict[str, Any]], region: str) -> int:
    """Add freshly generated accounts to the pool. Returns new pool size."""
    r = str(region or "BD").upper()
    with _POOL_LOCK:
        items = _pool_load()
        seen = {str(a.get("uid")) for a in items}
        dead = _dead_uid_set()
        now = time.time()
        for a in accounts or []:
            if not isinstance(a, dict) or not a.get("uid") or not a.get("password"):
                continue
            uid_s = str(a.get("uid"))
            if uid_s in seen or uid_s in dead:
                continue
            entry = dict(a)
            entry["region"] = r
            entry["pooled_at"] = now
            entry.pop("clan_joined", None)
            entry.pop("clan_join_msg", None)
            items.append(entry)
            seen.add(uid_s)
        _pool_save(items)
        return len(items)


def _mark_proxy_bad(proxy_url: Optional[str], cooldown_sec: float = 90.0) -> None:
    if not proxy_url:
        return
    with _IP_LOCK:
        _PROXY_BAD_UNTIL[proxy_url] = time.time() + cooldown_sec


def _pick_egress_proxy(exclude: Optional[set] = None) -> Optional[str]:
    global _PROXY_RR_IDX
    now = time.time()
    with _IP_LOCK:
        if not _PROXY_LIST_CACHE:
            return None
        n = len(_PROXY_LIST_CACHE)
        # First pass: avoid excluded & bad proxies
        for step in range(n):
            idx = (_PROXY_RR_IDX + step) % n
            cand = _PROXY_LIST_CACHE[idx]
            if exclude and cand in exclude:
                continue
            if _PROXY_BAD_UNTIL.get(cand, 0.0) > now:
                continue
            _PROXY_RR_IDX = (idx + 1) % n
            return cand
        # Second pass: only avoid excluded proxies
        for step in range(n):
            idx = (_PROXY_RR_IDX + step) % n
            cand = _PROXY_LIST_CACHE[idx]
            if exclude and cand in exclude:
                continue
            _PROXY_RR_IDX = (idx + 1) % n
            return cand
        _PROXY_RR_IDX = (_PROXY_RR_IDX + 1) % n
        return _PROXY_LIST_CACHE[0]


def get_shared_generator_pool() -> ThreadPoolExecutor:
    global _SHARED_GEN_POOL
    with _POOL_LOCK:
        if _SHARED_GEN_POOL is None:
            _SHARED_GEN_POOL = ThreadPoolExecutor(
                max_workers=GEN_MAX_WORKERS,
                thread_name_prefix="abir_gen",
            )
        return _SHARED_GEN_POOL


def _build_session(proxy_url: Optional[str] = None) -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    adapter = HTTPAdapter(pool_connections=8, pool_maxsize=8, max_retries=0)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    if proxy_url:
        s.proxies.update({"http": proxy_url, "https": proxy_url})
    return s


def _make_msdk_ua(lang: str = "bn", region: str = "BD", game_version: str = Config.GAME_VERSION) -> str:
    return f"GarenaMSDK/4.0.44(samsung SM-E135F;Android 14;{lang};{region.upper()};app {game_version} {Config.GAME_VERSION_CODE};)"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def encode_varint(n: int) -> bytes:
    if n < 0:
        return b""
    res = bytearray()
    while True:
        towrite = n & 0x7F
        n >>= 7
        if n:
            res.append(towrite | 0x80)
        else:
            res.append(towrite)
            break
    return bytes(res)


def decode_varint(data: bytes, offset: int) -> Tuple[Optional[int], int]:
    result = 0
    shift = 0
    while offset < len(data):
        b = data[offset]
        offset += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, offset
        shift += 7
        if shift > 64:
            return None, offset
    return None, offset


def decode_protobuf_dict(data: bytes) -> dict:
    result: Dict[str, Any] = {}
    offset = 0
    while offset < len(data):
        tag, offset = decode_varint(data, offset)
        if tag is None:
            break
        wire_type = tag & 0x07
        field_num = str(tag >> 3)
        if wire_type == 0:
            val, offset = decode_varint(data, offset)
            result[field_num] = {"type": "int", "data": val}
        elif wire_type == 2:
            length, offset = decode_varint(data, offset)
            if length is None or offset + length > len(data):
                break
            val_bytes = data[offset:offset + length]
            offset += length
            try:
                result[field_num] = {"type": "str", "data": val_bytes.decode("utf-8")}
            except Exception:
                result[field_num] = {"type": "bytes", "data": val_bytes}
        elif wire_type == 1:
            offset += 8
        elif wire_type == 5:
            offset += 4
        else:
            break
    return result


def create_proto(fields: Dict[Any, Any]) -> bytes:
    buf = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        value = fields[fn] if fn in fields else fields.get(str(fn))
        if value is None:
            continue
        if isinstance(value, bool):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(int(value)))
        elif isinstance(value, int):
            buf.extend(encode_varint((fn << 3) | 0))
            buf.extend(encode_varint(value))
        elif isinstance(value, str):
            enc = value.encode("utf-8")
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(enc)))
            buf.extend(enc)
        elif isinstance(value, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(value)))
            buf.extend(value)
        elif isinstance(value, dict):
            sub = create_proto(value)
            buf.extend(encode_varint((fn << 3) | 2))
            buf.extend(encode_varint(len(sub)))
            buf.extend(sub)
    return bytes(buf)


_FIELD_102_BYTES = create_proto({8: 3602980918476556118})


def _save_device_entries(uid_keys: List[str], device_id: str, client_ip: str, dev_tuple: Optional[Tuple[str, str, str, str]] = None) -> None:
    model, sys_sw, gpu_r, gpu_v = dev_tuple or random.choice(DEVICES)
    brand = model.split()[0] if model else "Xiaomi"
    entry = {
        "unique_device_id": device_id,
        "client_ip": client_ip,
        "brand": brand,
        "model": model,
        "gpu_renderer": gpu_r,
        "gpu_version": gpu_v,
        "system_software": sys_sw,
    }
    if db is not None and hasattr(db, "db_device_set"):
        for k in uid_keys:
            if k:
                try:
                    db.db_device_set(str(k), entry)
                except Exception:
                    pass
    with _FILE_LOCK:
        try:
            d = storage.kv_get("devices")
            devs = d if isinstance(d, dict) else {}
            for k in uid_keys:
                if k:
                    devs[str(k)] = dict(entry)
            if len(devs) > 2000:
                keys_keep = list(devs.keys())[-2000:]
                devs = {k: devs[k] for k in keys_keep}
            storage.kv_set("devices", devs)
        except Exception:
            pass


def _save_device_entry(uid_key: str, device_id: str, client_ip: str, dev_tuple: Optional[Tuple[str, str, str, str]] = None) -> None:
    _save_device_entries([uid_key], device_id, client_ip, dev_tuple=dev_tuple)


SUPERSCRIPT_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"


def normalize_name_prefix(prefix: Optional[str]) -> str:
    cleaned = str(prefix or "").replace(" ", "").strip()[:6]
    return cleaned if cleaned else "ɴʙʀʏx"


def generate_random_name(prefix: str = "ɴʙʀʏx") -> str:
    base = normalize_name_prefix(prefix)
    suffix = "".join(random.choices(SUPERSCRIPT_DIGITS, k=5))
    return f"{base}{suffix}"


PASSWORD_BASE = "ABIR_OFFICIAL_"


def generate_password() -> str:
    chars = string.digits + string.ascii_uppercase
    return PASSWORD_BASE + "".join(secrets.choice(chars) for _ in range(10))


def fetch_version_config(region: str = "BD", session: Optional[requests.Session] = None) -> Tuple[str, str, str, str, str]:
    reg = str(region or "BD").upper()
    now = time.time()
    with _CACHE_LOCK:
        cached = _VERSION_CONFIG_CACHE.get(reg)
        if cached and (now - cached[0]) < _VERSION_CACHE_TTL:
            return cached[1]

    with _VER_FETCH_LOCK:
        now = time.time()
        with _CACHE_LOCK:
            cached = _VERSION_CONFIG_CACHE.get(reg)
            if cached and (now - cached[0]) < _VERSION_CACHE_TTL:
                return cached[1]

        app_version = "1.135.1"
        s = session or _build_session()
        own_session = session is None
        try:
            try:
                _ps_pkg = "com.garena.game.ffi" if reg == "IND" else "com.dts.freefireth"
                ps = s.get(
                    f"https://play.google.com/store/apps/details?id={_ps_pkg}&hl=en&gl=US",
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=(2.0, 2.5),
                    verify=False,
                )
                if ps.status_code == 200:
                    matches = re.findall(r'\[\[\["(\d+\.\d+\.\d+)"\]\]', ps.text)
                    if matches:
                        best = max(matches, key=lambda v: tuple(int(x) for x in v.split(".")))
                        if tuple(int(x) for x in best.split(".")) >= (1, 135, 1):
                            app_version = best
            except Exception:
                pass

            lang = Config.REGION_LANG.get(reg, "en")
            url = (
                f"https://version.ggwhitehawk.com/live/ver.php?version={app_version}"
                f"&lang={lang}&device=android&channel=android&appstore=googleplay"
                f"&region={reg}&whitelist_version=1.3.0&whitelist_sp_version=1.0.0"
            )
            res = ("OB56", "1.135.3", "https://loginbp.ppmainecoonghj.com/", "https://ffmconnect.ppmainecoonghj.com", app_version)
            fetched_ok = False
            for _ in range(2):
                try:
                    r = s.get(url, timeout=(3.5, 5.0), verify=False)
                    if r.status_code == 200:
                        j = r.json()
                        server_url = j.get("server_url") or "https://loginbp.ppmainecoonghj.com/"
                        if not str(server_url).startswith(("http://", "https://")):
                            server_url = "https://" + str(server_url)
                        remote_version = j.get("remote_version") or "1.135.3"
                        latest_release = j.get("latest_release_version") or "OB56"
                        gops = [u.strip() for u in str(j.get("gop_url", "")).split(";") if u.strip()]
                        gop_1 = gops[0] if gops else "https://ffmconnect.ppmainecoonghj.com"
                        if not str(gop_1).startswith(("http://", "https://")):
                            gop_1 = "https://" + str(gop_1)
                        if j.get("vercfg_sign") and reg not in _VERCFG_SIGN_CACHE:
                            _VERCFG_SIGN_CACHE[reg] = str(j["vercfg_sign"])
                        res = (str(latest_release), str(remote_version), str(server_url), str(gop_1), app_version)
                        fetched_ok = True
                        break
                except Exception:
                    time.sleep(0.25)

            with _CACHE_LOCK:
                ts_store = now if fetched_ok else (now - _VERSION_CACHE_TTL + 120.0)
                _VERSION_CONFIG_CACHE[reg] = (ts_store, res)
            return res
        finally:
            if own_session:
                try:
                    s.close()
                except Exception:
                    pass


_REAL_CLIENT_PROFILE = {
    8:  "Android OS 14 / API-34 (UP1A.231005.007/E135FXXSEEZE2)",
    9:  "Handheld",
    10: "airtel",
    12: 1672,
    13: 750,
    14: "338",
    15: "ARMv7 VFPv3 NEON | 2002 | 8",
    16: 3702,
    17: "Mali-G52",
    18: "OpenGL ES 3.2 v1.r38p1-01bet0-mbs2v41_0.6d20ec041e51b2f2d25dfc265586ebe8",
    24: "Handheld",
    25: "samsung SM-E135F",
    41: "airtel",
    57: "7428b253defc164018c604a1ebbfebdf",
    60: 52037,
    61: 5355,
    62: 3723,
    63: 3,
    64: 5483,
    65: 52037,
    66: 5483,
    67: 52037,
    74: "/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/lib/arm64",
    77: "2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-luEmAzOfnaLrcevaINXDzw==/base.apk",
    94: "KqsHT3Yeqo3RLRl8efNiL3aL/1SHwlSrtK0DwNAqdkNBQz70TeVy+icaIwuR3UK4b65Uf3IG5xBFEv0uu+jQZI+rOYCmNCsXjJT4QcZaYgoaaUGG",
    96: '{"cur_rate":null,"support_etc2":false}',
    104: 53792,
    105: 1,
    106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685",
    107: DEFAULT_VERCFG_SIGN,
    108: FIELD_22,
}


def build_login_and_data_payloads(
    access_token: str, open_id: str, platform: Any, game_version: str,
    lang_code: str = "en", region: str = "BD", client_ip: Optional[str] = None,
    device_id: Optional[str] = None, device_profile: Optional[Dict[str, Any]] = None,
    client_version_code: Optional[str] = None,
) -> Tuple[bytes, bytes]:
    device_id = device_id or f"Google|{uuid.uuid4()}"
    plat_str = str(platform)
    plat_int = int(platform) if str(platform).isdigit() else 4
    now_str_val = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    reg_upper = region.upper()
    if not client_ip or client_ip == "direct":
        ip_pool = REGIONAL_IPS.get(reg_upper, REGIONAL_IPS["BD"])
        client_ip = random.choice(ip_pool)

    major_login = dict(_REAL_CLIENT_PROFILE)
    major_login[107] = _VERCFG_SIGN_CACHE.get(reg_upper, DEFAULT_VERCFG_SIGN)
    major_login.update({
        3:   now_str_val,
        4:   "free fire",
        5:   1 if plat_str in ("1", "4") else plat_int,
        7:   Config.GAME_VERSION,
        11:  "CarrierDataNetwork",
        19:  device_id,
        20:  client_ip,
        21:  lang_code,
        22:  str(open_id),
        23:  plat_str,
        26:  reg_upper,
        29:  str(access_token),
        30:  1,
        42:  "Cellular",
        73:  1,
        76:  1,
        78:  3,
        79:  2,
        81:  "64",
        83:  str(client_version_code or Config.GAME_VERSION_CODE),
        85:  3,
        86:  "OpenGLES2",
        87:  8191,
        88:  plat_int,
        92:  random.randint(8000, 18000),
        93:  "android",
        95:  111107,
        97:  1,
        98:  1,
        99:  plat_str,
        100: plat_str,
        102: _FIELD_102_BYTES,
        108: FIELD_22,
    })
    if reg_upper == "IND":
        major_login[57] = "dd9d4c174e0472d34b7fd34bd5924bc9"
        major_login[73] = 3
        major_login[74] = "/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/lib/arm64"
        major_login[76] = 3
        major_login[77] = "dd9d4c174e0472d34b7fd34bd5924bc9|/data/app/~~OlJmIW-Yzl-44x2WnJP4Nw==/com.garena.game.ffi-_eDk_pQQMiFk1YUeqwJBvQ==/base.apk"
        major_login[90] = "Mumbai"
        major_login[91] = "A"
        major_login[106] = "https://dl-tata.freefireind.in/live/ABHotUpdates/|https://core-tata.freefireind.in/live/ABHotUpdates/|dff941d41e6e3a9e76f05ed71fdc8d87"

    get_login_data = dict(major_login)
    get_login_data[99] = "0"
    get_login_data[103] = 1

    cipher1 = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
    enc_ml = cipher1.encrypt(pad(create_proto(major_login), AES.block_size))

    cipher2 = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
    enc_ld = cipher2.encrypt(pad(create_proto(get_login_data), AES.block_size))

    return enc_ml, enc_ld


def apply_account_bio(jwt_token: str, server_url: str, bio_text: str, release_ver: str = Config.RELEASE_VER, session: Optional[requests.Session] = None) -> bool:
    cli = GarenaClient(session=session)
    try:
        return cli.update_bio(bio_text, jwt_token, server_url, release_version=release_ver)
    finally:
        if session is None:
            try:
                cli.session.close()
            except Exception:
                pass


class GarenaClient:
    def __init__(self, session: Optional[requests.Session] = None, proxy_url: Optional[str] = None):
        self.proxy_url = proxy_url
        self.session = session or _build_session(proxy_url=proxy_url)
        self.last_error: str = ""
        self.last_rate_limited: bool = False

    @staticmethod
    def _unity_headers(host_hdr: str, rver: str, auth_token: str = "") -> Dict[str, str]:
        hdrs = {
            "Host": host_hdr,
            "Accept": "*/*",
            "Accept-Encoding": "deflate, gzip",
            "Content-Type": "application/x-www-form-urlencoded",
            "ReleaseVersion": rver,
            "User-Agent": f"UnityPlayer/{Config.UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())),
            "X-Unity-Version": Config.UNITY_VERSION,
        }
        if auth_token:
            hdrs["Authorization"] = f"Bearer {auth_token}"
        return hdrs

    def _httpx_client(self, timeout: float = 10.0) -> httpx.Client:
        kwargs: Dict[str, Any] = {"verify": False, "follow_redirects": True, "trust_env": False, "timeout": timeout}
        if self.proxy_url:
            kwargs["proxy"] = self.proxy_url
        return httpx.Client(**kwargs)

    def switch_proxy(self, new_proxy: Optional[str]) -> None:
        self.proxy_url = new_proxy
        if new_proxy:
            self.session.proxies.update({"http": new_proxy, "https": new_proxy})
        else:
            self.session.proxies.clear()

    def register_account(
        self,
        password: str,
        gop_url: str,
        app_version: str,
        release_version: str = Config.RELEASE_VER,
        game_version: str = Config.GAME_VERSION,
        lang: str = "bn",
        region: str = "BD",
        retries: Optional[int] = None,
    ) -> Optional[int]:
        urls = [Config.URL_GUEST_REGISTER]
        if gop_url and "connect.garena.com" in str(gop_url):
            alt = f"{str(gop_url).rstrip('/')}/api/v2/oauth/guest:register"
            if alt not in urls:
                urls.append(alt)

        body = {
            "password": password,
            "app_id": Config.APP_ID,
            "client_type": 2,
            "source": 2,
        }
        data_str = json.dumps(body, separators=(",", ":"))
        sig = hmac.new(Config.API_SECRET_KEY.encode(), data_str.encode(), hashlib.sha256).hexdigest()

        if retries is None:
            p_cnt = get_proxy_count()
            retries = min(5, p_cnt + 2) if p_cnt > 0 else 2

        bad_proxies = set()
        self.last_rate_limited = False
        self.last_error = ""

        for attempt in range(retries):
            if not self.proxy_url:
                with _DIRECT_SEM:
                    allowed, rem = _acquire_direct_register_slot()
                    if not allowed:
                        self.last_rate_limited = True
                        self.last_error = f"Rate-limited (429): wait {rem}s or configure proxies"
                        return None
                    res_uid, retry_after = self._send_register_once(
                        urls[attempt % len(urls)], data_str, sig, lang, region, game_version, app_version, release_version
                    )
            else:
                res_uid, retry_after = self._send_register_once(
                    urls[attempt % len(urls)], data_str, sig, lang, region, game_version, app_version, release_version
                )

            if isinstance(res_uid, int):
                if not self.proxy_url:
                    _report_direct_register_ok()
                return res_uid

            err_low = self.last_error.lower()
            is_rate = ("429" in err_low or "1006" in err_low or "too_many_requests" in err_low)
            is_proxy_fail = any(w in err_low for w in ("proxy", "timed out", "connection", "ssl", "407", "502", "503"))

            if self.proxy_url and (is_rate or is_proxy_fail):
                _mark_proxy_bad(self.proxy_url, cooldown_sec=120.0 if is_rate else 75.0)
                bad_proxies.add(self.proxy_url)
                nxt = _pick_egress_proxy(exclude=bad_proxies)
                if nxt and nxt not in bad_proxies:
                    self.switch_proxy(nxt)
                    continue
                if is_proxy_fail:
                    self.switch_proxy(None)
                    continue

            if is_rate:
                self.last_rate_limited = True
                if not self.proxy_url:
                    rem = _report_direct_register_429(retry_after)
                    self.last_error = f"Rate-limited (429): wait {rem}s or configure proxies"
                return None

            if attempt + 1 < retries:
                time.sleep(0.6 * (attempt + 1))

        return None

    def _send_register_once(
        self, url: str, data_str: str, sig: str, lang: str, region: str,
        game_version: str, app_version: str, release_version: str
    ) -> Tuple[Optional[int], Optional[str]]:
        headers = {
            "Host": "100067.connect.garena.com",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "Connection": "Keep-Alive",
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": _make_msdk_ua(lang=lang, region=region, game_version=Config.GAME_VERSION),
            "Authorization": f"Signature {sig}",
        }
        try:
            resp = self.session.post(url, headers=headers, data=data_str, verify=False, timeout=(6, 9))
            if resp.status_code == 200:
                rj = resp.json()
                uid = (rj.get("data") or {}).get("uid") or rj.get("uid")
                if uid:
                    return int(uid), None
                err_c = rj.get("error") or rj.get("code") or ""
                self.last_error = f"guest:register missing uid ({err_c}): {str(rj)[:120]}"
                return None, None
            ra = resp.headers.get("Retry-After")
            self.last_error = f"guest:register HTTP {resp.status_code}: {resp.text[:120]}"
            return None, ra
        except Exception as exc:
            self.last_error = f"guest:register exc: {str(exc)[:120]}"
            return None, None

    def grant_token(
        self,
        uid: int,
        password: str,
        gop_url: str,
        app_version: str,
        release_version: str = Config.RELEASE_VER,
        game_version: str = Config.GAME_VERSION,
        lang: str = "bn",
        region: str = "BD",
        retries: int = 3,
    ) -> Optional[Dict[str, Any]]:
        url = Config.URL_TOKEN_GRANT
        body = {
            "uid": int(uid) if str(uid).isdigit() else str(uid),
            "password": password,
            "client_id": Config.APP_ID,
            "client_secret": Config.CLIENT_SECRET,
            "client_type": 2,
            "response_type": "token",
        }
        bad_proxies = set()
        for attempt in range(retries):
            headers = {
                "Host": "100067.connect.garena.com",
                "Accept": "application/json",
                "Accept-Encoding": "gzip",
                "Connection": "Keep-Alive",
                "Content-Type": "application/json; charset=utf-8",
                "User-Agent": _make_msdk_ua(lang=lang, region=region, game_version=Config.GAME_VERSION),
            }
            ra_hdr = None
            try:
                resp = self.session.post(url, headers=headers, json=body, verify=False, timeout=10)
                if resp.status_code == 200:
                    rj = resp.json()
                    data = rj.get("data") or rj
                    if data.get("open_id") and data.get("access_token"):
                        self.last_error = ""
                        return data
                    self.last_error = f"token:grant bad body: {str(rj)[:120]}"
                elif resp.status_code == 429:
                    ra_hdr = resp.headers.get("Retry-After")
                    self.last_error = f"token:grant HTTP 429: {resp.text[:120]}"
                    time.sleep(3.0 * (attempt + 1))
                else:
                    ra_hdr = resp.headers.get("Retry-After")
                    self.last_error = f"token:grant HTTP {resp.status_code}: {resp.text[:120]}"
            except Exception as exc:
                self.last_error = f"token:grant err: {str(exc)[:120]}"

            err_low = self.last_error.lower()
            is_rate = ("429" in err_low or "1006" in err_low or "too_many_requests" in err_low)
            is_proxy_fail = any(w in err_low for w in ("proxy", "timed out", "connection", "ssl", "407", "502", "503"))
            if self.proxy_url and (is_rate or is_proxy_fail):
                _mark_proxy_bad(self.proxy_url, cooldown_sec=120.0 if is_rate else 75.0)
                bad_proxies.add(self.proxy_url)
                nxt = _pick_egress_proxy(exclude=bad_proxies)
                if nxt and nxt not in bad_proxies:
                    self.switch_proxy(nxt)
                    continue
                if is_proxy_fail:
                    self.switch_proxy(None)
                    continue
            if is_rate:
                self.last_rate_limited = True
                if not self.proxy_url:
                    rem = _report_direct_register_429(ra_hdr)
                    self.last_error = f"Rate-limited (429): wait {rem}s or configure proxies"
                return None
            if attempt + 1 < retries:
                time.sleep(0.3 * (attempt + 1))
        return None

    def major_register(
        self, release_v: str, access_token: str, open_id: str, name: str,
        game_version: str, login_url: str, lang: str = "en", retries: int = 3
    ) -> Optional[str]:
        base = login_url.rstrip("/")
        url = f"{base}/MajorRegister"
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0] or "loginbp.ppmainecoonghj.com"
        field14 = bytes(ord(c) ^ KEYSTREAM[i % 32] for i, c in enumerate(open_id))
        fields = {
            1: name,
            2: access_token,
            3: open_id,
            5: 102000007,
            6: 4,
            7: 1,
            13: 1,
            14: field14,
            15: lang,
            16: 2,
            20: game_version,
            21: 1,
            22: FIELD_22,
        }
        proto = create_proto(fields)
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        for rver in _rel_candidates(release_v, host_hdr):
            hdrs = self._unity_headers(host_hdr, rver)
            for _ in range(2):
                try:
                    with self._httpx_client(timeout=10.0) as hx:
                        resp = hx.post(url, headers=hdrs, content=payload)
                    if resp.status_code == 200:
                        _HTTP_REL_OVERRIDE[host_hdr] = rver
                        self.last_error = ""
                        return name
                    body_low = resp.text.lower()
                    self.last_error = f"MajorRegister HTTP {resp.status_code}: {resp.text[:100]}"
                    if "dirty" in body_low or "exist" in body_low or "invalid" in body_low:
                        return None
                    if resp.status_code in (401, 500):
                        break
                except Exception as exc:
                    self.last_error = f"MajorRegister err: {str(exc)[:100]}"
                time.sleep(0.2)
        return None

    def major_login(self, payload: bytes, login_url: str, release_version: str, retries: int = 3) -> Optional[Dict[str, Any]]:
        base = login_url.rstrip("/")
        url = f"{base}/MajorLogin"
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0] or "loginbp.ppmainecoonghj.com"
        for _ in range(retries):
            for rver in _rel_candidates(release_version, host_hdr):
                hdrs = self._unity_headers(host_hdr, rver)
                try:
                    with self._httpx_client(timeout=8.0) as hx:
                        resp = hx.post(url, headers=hdrs, content=payload)
                    if resp.status_code in (401, 500):
                        self.last_error = f"MajorLogin HTTP {resp.status_code}: {resp.text[:100]}"
                        continue
                    if resp.status_code != 200 or len(resp.content) < 40:
                        self.last_error = f"MajorLogin HTTP {resp.status_code}: {resp.text[:100]}"
                        break
                    if b"Protection Bypass" in resp.content or b"account banned" in resp.content.lower():
                        self.last_error = "MajorLogin blocked/banned response"
                        return None
                    best = None
                    best_score = -1
                    best_off = 0
                    for offset in [0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20, 12, 4]:
                        if offset >= len(resp.content):
                            continue
                        cb = resp.content[offset:]
                        cand = decode_protobuf_dict(cb)
                        if not cand:
                            continue
                        keys = set(cand.keys())
                        has_jwt = ("8" in keys) or (8 in keys)
                        has_url = ("10" in keys) or (10 in keys)
                        score = len(cand) + (100 if has_jwt else 0) + (50 if has_url else 0)
                        if score > best_score:
                            best = cand
                            best_score = score
                            best_off = offset
                        if has_jwt and has_url:
                            break
                    if best and (("8" in best) or (8 in best)):
                        _HTTP_REL_OVERRIDE[host_hdr] = rver
                        best["__RAW_HEX__"] = resp.content.hex()
                        best["__OFFSET__"] = best_off
                        self.last_error = ""
                        return best
                    self.last_error = "MajorLogin protobuf missing JWT"
                except Exception as exc:
                    self.last_error = f"MajorLogin err: {str(exc)[:100]}"
                    time.sleep(0.05)
        return None

    def choose_region(self, region: str, jwt_token: str, login_url: str, release_version: str, retries: int = 3) -> bool:
        region_code = region.upper()
        base = login_url.rstrip("/")
        url = f"{base}/ChooseRegion"
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0] or "loginbp.ppmainecoonghj.com"
        proto = create_proto({1: region_code})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        for rver in _rel_candidates(release_version, host_hdr):
            hdrs = self._unity_headers(host_hdr, rver, jwt_token)
            try:
                with self._httpx_client(timeout=6.0) as hx:
                    r = hx.post(url, headers=hdrs, content=payload)
                if r.status_code == 200:
                    _HTTP_REL_OVERRIDE[host_hdr] = rver
                    return True
                if r.status_code not in (401, 500):
                    return False
            except Exception:
                return False
        return False

    def choose_newbie_choice(self, access_token: str, jwt_token: str, login_url: str, release_version: str) -> bool:
        proto = create_proto({1: 1, 2: 1, 3: 1})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        auth_token = jwt_token or access_token
        base = login_url.rstrip("/")
        url = f"{base}/ChooseNewbieChoice"
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0] or "loginbp.ppmainecoonghj.com"
        for rver in _rel_candidates(release_version, host_hdr):
            hdrs = self._unity_headers(host_hdr, rver, auth_token)
            try:
                with self._httpx_client(timeout=6.0) as hx:
                    r = hx.post(url, headers=hdrs, content=payload)
                if r.status_code == 200:
                    _HTTP_REL_OVERRIDE[host_hdr] = rver
                    return True
                if r.status_code not in (401, 500):
                    return False
            except Exception:
                return False
        return False

    def update_bio(self, bio_text: str, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> bool:
        clean_bio = str(bio_text or "").strip()[:60]
        if not clean_bio or not jwt_token or not server_url:
            return False
        base = server_url.rstrip("/")
        url = f"{base}/UpdateSocialBasicInfo"
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0]
        proto = create_proto({2: 1, 8: 1, 9: clean_bio})
        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        for rver in _rel_candidates(release_version, host_hdr):
            hdrs = self._unity_headers(host_hdr, rver, jwt_token)
            try:
                with self._httpx_client(timeout=6.0) as hx:
                    r = hx.post(url, headers=hdrs, content=payload)
                if r.status_code == 200:
                    _HTTP_REL_OVERRIDE[host_hdr] = rver
                    return True
                if r.status_code not in (401, 500):
                    return False
            except Exception:
                return False
        return False

    def join_clan_detailed(self, clan_id: Any, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> Tuple[bool, str]:
        cid_str = str(clan_id or "").strip()
        if not cid_str.isdigit() or not jwt_token or not server_url:
            return False, "invalid params"
        base = server_url.rstrip("/")
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0]
        cid_int = int(cid_str)
        if reqClan_pb2 is not None:
            try:
                msg = reqClan_pb2.MyMessage()
                msg.field_1 = cid_int
                proto = msg.SerializeToString()
            except Exception:
                proto = create_proto({1: cid_int})
        else:
            proto = create_proto({1: cid_int})

        cipher = AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV)
        payload = cipher.encrypt(pad(proto, AES.block_size))
        hdrs = self._unity_headers(host_hdr, _rel_candidates(release_version, host_hdr)[0], jwt_token)
        last_status = "no response"
        for endpoint in ("/RequestJoinClan", "/ApplyJoinClan"):
            for _ in range(2):
                try:
                    with self._httpx_client(timeout=7.0) as hx:
                        r = hx.post(f"{base}{endpoint}", headers=hdrs, content=payload)
                    if r.status_code == 200:
                        raw_txt = r.content.decode("latin1", errors="ignore").lower()
                        if any(err_k in raw_txt for err_k in ("err_", "full", "level", "cooldown", "reject", "limit")):
                            last_status = f"200 ({endpoint}): {raw_txt[:80]}"
                            continue
                        return True, f"HTTP 200 ({endpoint})"
                    last_status = f"HTTP {r.status_code} ({endpoint}) {r.text[:60]}"
                except Exception as exc:
                    last_status = str(exc)[:60]
                    time.sleep(0.25)
        return False, last_status

    def join_clan(self, clan_id: Any, jwt_token: str, server_url: str, release_version: str = Config.RELEASE_VER) -> bool:
        ok, _ = self.join_clan_detailed(clan_id, jwt_token, server_url, release_version)
        return ok

    def get_login_data(self, payload: bytes, jwt_token: str, server_url: str, release_version: str, retries: int = 3) -> Optional[Dict[str, Any]]:
        base = server_url.rstrip("/")
        url = f"{base}/GetLoginData"
        host_hdr = base.replace("https://", "").replace("http://", "").split("/")[0]
        for rver in _rel_candidates(release_version, host_hdr):
            hdrs = self._unity_headers(host_hdr, rver, jwt_token)
            try:
                with self._httpx_client(timeout=10.0) as hx:
                    resp = hx.post(url, headers=hdrs, content=payload)
                if resp.status_code in (401, 500):
                    continue
                if resp.status_code != 200 or len(resp.content) < 20:
                    return None
                for off in [0, 64, 48, 32, 16, 8, 4]:
                    if off >= len(resp.content):
                        continue
                    cand = decode_protobuf_dict(resp.content[off:])
                    if cand and any((k in cand or int(k) in cand) for k in ("6", "7", "14", "4", "1")):
                        _HTTP_REL_OVERRIDE[host_hdr] = rver
                        return cand
                return None
            except Exception:
                return None
        return None



def _save_account_record(data: Dict[str, Any], output_filename: Optional[str] = None) -> None:
    if db is not None and hasattr(db, "upsert_generated_account"):
        try:
            db.upsert_generated_account(data)
        except Exception:
            pass
    with _FILE_LOCK:
        content = storage.kv_get("accounts")
        existing = content if isinstance(content, list) else []
        for acc in existing:
            if str(acc.get("uid")) == str(data.get("uid")):
                return
        existing.append(data)
        if len(existing) > 2000:
            existing = existing[-2000:]
        storage.kv_set("accounts", existing)


class AccountGenerator:
    last_rate_limited: bool = False
    last_error: str = ""

    @classmethod
    def create_one(
        cls,
        region: str = "BD",
        prefix: str = "ɴʙʀʏx",
        session: Optional[requests.Session] = None,
        custom_password: Optional[str] = None,
        output_filename: Optional[str] = None,
        active_mode: bool = True,
        bio: Optional[str] = None,
        clan_id: Optional[str] = None,
        error_out: Optional[List[str]] = None,
        proxy_url: Optional[str] = None,
        owner_username: str = "",
        group_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        chosen_proxy = proxy_url if proxy_url is not None else _pick_egress_proxy()
        own_session = session is None
        sess = session or _build_session(proxy_url=chosen_proxy)
        api = GarenaClient(sess, proxy_url=chosen_proxy)

        def _gd(rj, k):
            if not rj:
                return None
            v = rj.get(str(k))
            if isinstance(v, dict) and "data" in v:
                return v["data"]
            if k in rj and not isinstance(rj[k], dict):
                return rj[k]
            if isinstance(v, dict):
                return v.get("data")
            return None

        try:
            reg_upper = str(region or "BD").upper()
            release_v, game_version, login_url, gop_url, app_version = fetch_version_config(reg_upper, api.session)
            lang = Config.REGION_LANG.get(reg_upper, "en")
            clean_prefix = normalize_name_prefix(prefix)
            clean_bio = str(bio or "").strip()[:60] or None

            for _attempt in range(2):
                try:
                    password = custom_password or generate_password()

                    uid = api.register_account(
                        password, gop_url, app_version,
                        release_version=release_v, game_version=game_version, lang=lang, region=reg_upper
                    )
                    if api.last_rate_limited:
                        cls.last_rate_limited = True
                    if not uid:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        if api.last_rate_limited:
                            return None
                        continue

                    tok = api.grant_token(
                        uid, password, gop_url, app_version,
                        release_version=release_v, game_version=game_version, lang=lang, region=reg_upper
                    )
                    if not tok:
                        if api.last_rate_limited:
                            cls.last_rate_limited = True
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        if api.last_rate_limited:
                            return None
                        continue

                    open_id = tok["open_id"]
                    access_token = tok["access_token"]
                    platform = tok.get("platform", 4)
                    client_ip = random.choice(REGIONAL_IPS.get(reg_upper, REGIONAL_IPS["BD"]))
                    device_id = f"Google|{uuid.uuid4()}"
                    dev_tuple = random.choice(DEVICES)
                    dev_prof = {
                        "model": dev_tuple[0],
                        "system_software": dev_tuple[1],
                        "gpu_renderer": dev_tuple[2],
                        "gpu_version": dev_tuple[3],
                    }
                    _save_device_entries([str(uid), str(open_id)], device_id, client_ip, dev_tuple=dev_tuple)

                    nick = generate_random_name(clean_prefix)
                    mreg_ok = False
                    # Fallback: if Garena rejects the styled prefix characters,
                    # retry with a plain-ASCII version (e.g. ɴʙʀʏx -> NBRYX).
                    _smallcaps = {"ᴀ": "A", "ʙ": "B", "ᴄ": "C", "ᴅ": "D", "ᴇ": "E", "ꜰ": "F",
                                  "ɢ": "G", "ʜ": "H", "ɪ": "I", "ᴊ": "J", "ᴋ": "K", "ʟ": "L",
                                  "ᴍ": "M", "ɴ": "N", "ᴏ": "O", "ᴘ": "P", "ʀ": "R", "ꜱ": "S",
                                  "ᴛ": "T", "ᴜ": "U", "ᴠ": "V", "ᴡ": "W", "ʏ": "Y", "ᴢ": "Z"}
                    _ascii_prefix = "".join(
                        _smallcaps.get(c, c) for c in unicodedata.normalize("NFKD", clean_prefix)
                        if _smallcaps.get(c, c).isascii() and _smallcaps.get(c, c).isalnum()
                    ).upper() or "NBRYX"
                    for _nick_try in range(4):
                        _use_prefix = clean_prefix if _nick_try < 2 else _ascii_prefix
                        nick = generate_random_name(_use_prefix)
                        _accepted = api.major_register(release_v, access_token, open_id, nick, Config.GAME_VERSION, login_url, lang)
                        if _accepted:
                            nick = _accepted
                            mreg_ok = True
                            break
                        time.sleep(0.25)
                    if not mreg_ok:
                        if api.last_error:
                            cls.last_error = api.last_error
                            if error_out is not None:
                                error_out.append(api.last_error)
                        continue

                    res_json = None
                    login_payload = b""
                    for _login_att in range(3):
                        mp, lp = build_login_and_data_payloads(
                            access_token, open_id, platform, Config.GAME_VERSION, lang, reg_upper, client_ip, device_id=device_id, device_profile=dev_prof, client_version_code=Config.GAME_VERSION_CODE
                        )
                        res_json = api.major_login(mp, login_url, release_v)
                        if res_json and (("8" in res_json) or (8 in res_json)):
                            login_payload = lp
                            break
                        time.sleep(0.25)

                    if not res_json:
                        cls.last_error = api.last_error or "MajorLogin failed"
                        if error_out is not None and api.last_error:
                            error_out.append(api.last_error)
                        continue

                    jwt_token = _gd(res_json, 8)
                    server_url_raw = _gd(res_json, 10)
                    account_id = _gd(res_json, 1)

                    if not jwt_token:
                        cls.last_error = "Missing JWT token in MajorLoginRes"
                        if error_out is not None:
                            error_out.append(cls.last_error)
                        continue

                    if not server_url_raw:
                        api.choose_region(reg_upper, jwt_token, login_url, release_v)
                        for _login_att2 in range(3):
                            mp2, lp2 = build_login_and_data_payloads(
                                access_token, open_id, platform, Config.GAME_VERSION, lang, reg_upper, client_ip, device_id=device_id, device_profile=dev_prof, client_version_code=Config.GAME_VERSION_CODE
                            )
                            res_json2 = api.major_login(mp2, login_url, release_v)
                            if res_json2 and (("10" in res_json2) or (10 in res_json2)):
                                res_json = res_json2
                                login_payload = lp2
                                break
                            time.sleep(0.25)

                        jwt_token = _gd(res_json, 8) or jwt_token
                        server_url_raw = _gd(res_json, 10)
                        account_id = _gd(res_json, 1) or account_id

                    if not server_url_raw:
                        cls.last_error = "Missing server_url after ChooseRegion"
                        if error_out is not None:
                            error_out.append(cls.last_error)
                        continue
                    if reg_upper == "IND" and ("client.ind.freefiremobile.com" in str(server_url_raw) or "ppmainecoonghj.com" in str(server_url_raw)):
                        server_url_raw = "https://clientbp.freefireind.in"

                    server_time = _gd(res_json, 21)
                    aes_ak = _gd(res_json, 22)
                    iv_i = _gd(res_json, 23)
                    if "__RAW_HEX__" in res_json and "__OFFSET__" in res_json:
                        try:
                            _raw = bytes.fromhex(res_json["__RAW_HEX__"])[int(res_json["__OFFSET__"]):]
                            _off = 0
                            _rf = {}
                            while _off < len(_raw):
                                _tag, _off = decode_varint(_raw, _off)
                                if _tag is None:
                                    break
                                _fn, _wt = _tag >> 3, _tag & 7
                                if _wt == 0:
                                    _, _off = decode_varint(_raw, _off)
                                elif _wt == 2:
                                    _ln, _off = decode_varint(_raw, _off)
                                    if _ln is None or _off + _ln > len(_raw):
                                        break
                                    _rf[_fn] = _raw[_off:_off + _ln]
                                    _off += _ln
                                elif _wt == 1:
                                    _off += 8
                                elif _wt == 5:
                                    _off += 4
                                else:
                                    break
                            if isinstance(_rf.get(22), (bytes, bytearray)) and len(_rf[22]) == 16:
                                aes_ak = _rf[22]
                            if isinstance(_rf.get(23), (bytes, bytearray)) and len(_rf[23]) == 16:
                                iv_i = _rf[23]
                        except Exception:
                            pass
                    ak_hex = (aes_ak.hex() if isinstance(aes_ak, (bytes, bytearray)) else (str(aes_ak).encode("latin1").hex() if isinstance(aes_ak, str) and len(aes_ak) == 16 else (str(aes_ak) if aes_ak else "")))
                    iv_hex = (iv_i.hex() if isinstance(iv_i, (bytes, bytearray)) else (str(iv_i).encode("latin1").hex() if isinstance(iv_i, str) and len(iv_i) == 16 else (str(iv_i) if iv_i else "")))
                    st_val = int(server_time) if (server_time and str(server_time).isdigit()) else int(time.time())

                    level = 1
                    exp = 0
                    func_addrs = "" if reg_upper == "IND" else "202.81.106.94:39699"
                    info_addrs = "" if reg_upper == "IND" else "202.81.106.13:39801"
                    bio_ok = False
                    clan_joined = False
                    clan_join_msg = ""

                    if active_mode:
                        try:
                            ld_data = api.get_login_data(login_payload, jwt_token, server_url_raw, release_v, retries=3)
                            if ld_data:
                                def _gf(f, d=None):
                                    v = ld_data.get(str(f), {}).get("data")
                                    return v if v is not None else d
                                level = int(_gf(6, 2) or 2)
                                exp = int(_gf(7, 48) or 48)
                                nick = _gf(4, nick) or nick
                                func_addrs = _gf(14, func_addrs) or func_addrs
                                info_addrs = _gf(32, info_addrs) or info_addrs
                                acc_id_ld = _gf(1)
                                if acc_id_ld:
                                    account_id = acc_id_ld
                            else:
                                level = 2
                                exp = 48
                        except Exception:
                            level = 2
                            exp = 48

                        try:
                            api.choose_newbie_choice(access_token, jwt_token, login_url, release_v)
                        except Exception:
                            pass

                        if clean_bio:
                            try:
                                bio_ok = api.update_bio(clean_bio, jwt_token, server_url_raw, release_v)
                            except Exception:
                                bio_ok = False

                        if clan_id and str(clan_id).strip().isdigit():
                            for _jc in range(3):
                                try:
                                    clan_joined, clan_join_msg = api.join_clan_detailed(clan_id, jwt_token, server_url_raw, release_v)
                                    if clan_joined:
                                        break
                                except Exception as je:
                                    clan_joined = False
                                    clan_join_msg = str(je)[:60]
                                time.sleep(0.35)

                        record = {
                            "uid": str(uid),
                            "password": password,
                            "account_id": str(account_id or ""),
                            "name": nick,
                            "region": reg_upper,
                            "date_created": now_str(),
                            "jwt_token": jwt_token,
                            "server_url": server_url_raw,
                            "functional_addrs": func_addrs,
                            "informational_addrs": info_addrs,
                            "access_token": access_token,
                            "server_time": st_val,
                            "release_version": release_v,
                            "client_version": Config.GAME_VERSION,
                            "client_version_code": Config.GAME_VERSION_CODE,
                            "open_id": open_id,
                            "platform": str(platform),
                            "aes_ak": ak_hex,
                            "iv_i": iv_hex,
                            "activation": True,
                            "activated": True,
                            "status": "ACTIVE",
                            "password_source": "custom" if custom_password else "generated",
                            "level": level,
                            "exp": exp,
                            "bio": clean_bio,
                            "bio_status": bio_ok,
                            "clan_joined": clan_joined,
                            "clan_join_msg": clan_join_msg,
                            "owner_username": owner_username,
                            "clan_id": str(clan_id or ""),
                            "group_id": str(group_id or ""),
                        }
                    else:
                        record = {
                            "uid": str(uid),
                            "password": password,
                            "account_id": str(account_id or ""),
                            "name": nick,
                            "region": reg_upper,
                            "date_created": now_str(),
                            "jwt_token": jwt_token,
                            "server_url": server_url_raw,
                            "functional_addrs": "202.81.106.94:39699",
                            "informational_addrs": "202.81.106.13:39801",
                            "access_token": access_token,
                            "server_time": st_val,
                            "release_version": release_v,
                            "client_version": Config.GAME_VERSION,
                            "client_version_code": Config.GAME_VERSION_CODE,
                            "open_id": open_id,
                            "platform": str(platform),
                            "aes_ak": ak_hex,
                            "iv_i": iv_hex,
                            "activation": False,
                            "activated": False,
                            "status": "NON-ACTIVE",
                            "password_source": "custom" if custom_password else "generated",
                            "level": 1,
                            "exp": 0,
                            "bio": clean_bio,
                            "bio_status": False,
                            "clan_joined": False,
                            "clan_join_msg": "",
                            "owner_username": owner_username,
                            "clan_id": str(clan_id or ""),
                            "group_id": str(group_id or ""),
                        }

                    _save_account_record(record, output_filename)
                    cls.last_error = ""
                    return record

                except Exception as exc:
                    cls.last_error = str(exc)[:120]
                    if error_out is not None:
                        error_out.append(cls.last_error)
                    time.sleep(0.3)

            return None
        finally:
            if own_session:
                try:
                    sess.close()
                except Exception:
                    pass

    @classmethod
    def generate_pool_one(cls, region: str = "BD", prefix: str = "ɴʙʀʏx") -> Optional[Dict[str, Any]]:
        """Generate a single guest account for the ready pool (no clan join).

        Returns the account dict, or None when rate-limited / on failure.
        Direct-IP pacing and the 429 circuit breaker inside create_one apply.
        """
        if get_proxy_count() == 0 and get_cooldown_remaining() > 0:
            return None
        p_url = _pick_egress_proxy()
        sess = _build_session(proxy_url=p_url)
        errs: List[str] = []
        try:
            acc = cls.create_one(
                region=region, prefix=normalize_name_prefix(prefix), session=sess,
                active_mode=True, clan_id=None, error_out=errs, proxy_url=p_url,
                owner_username="__pool__",
            )
            return acc or None
        except Exception:
            return None
        finally:
            try:
                sess.close()
            except Exception:
                pass

    @classmethod
    def generate_batch(
        cls,
        count: int = 4,
        region: str = "BD",
        prefix: str = "ɴʙʀʏx",
        active_mode: bool = True,
        callback=None,
        bio: Optional[str] = None,
        clan_id: Optional[str] = None,
        owner_username: str = "",
        group_id: str = "",
        workers: int = GEN_MAX_WORKERS,
    ) -> List[Dict[str, Any]]:
        cls.last_rate_limited = False
        cls.last_error = ""
        results: List[Dict[str, Any]] = []
        errs: List[str] = []
        cb_lock = threading.Lock()
        done_lock = threading.Lock()
        done_counter = [0]
        rate_limited_flag = [False]
        clean_prefix = normalize_name_prefix(prefix)
        target_count = max(1, int(count or 4))
        proxy_cnt = get_proxy_count()

        def _emit(msg: str):
            if callback:
                with cb_lock:
                    callback(msg)

        if proxy_cnt == 0:
            rem, msg_cd = get_cooldown_info()
            if rem > 0:
                cls.last_rate_limited = True
                cls.last_error = msg_cd
                _emit(f"[RATE-LIMIT] {msg_cd}")
                return []

        try:
            fetch_version_config(region)
        except Exception:
            pass

        mode_label = "Active" if active_mode else "Non-Active"
        egress_desc = f"{proxy_cnt} proxies" if proxy_cnt > 0 else "Sequential Direct-IP"
        _emit(f"Initializing {mode_label} Generator ({target_count} bots, {egress_desc}, Region: {region})...")

        def _worker(slot_num: int) -> Optional[Dict[str, Any]]:
            if rate_limited_flag[0] and proxy_cnt == 0:
                return None

            p_url = _pick_egress_proxy()
            sess = _build_session(proxy_url=p_url)
            local_errs: List[str] = []
            try:
                _emit(f"Generating bot #{slot_num} ({clean_prefix}*****)...")
                acc = cls.create_one(
                    region=region, prefix=clean_prefix, session=sess, active_mode=active_mode,
                    bio=bio, clan_id=clan_id, error_out=local_errs, proxy_url=p_url,
                    owner_username=owner_username, group_id=group_id,
                )
                if acc:
                    with done_lock:
                        done_counter[0] += 1
                        cur_done = done_counter[0]
                    j_tag = " | Clan Join Sent" if acc.get("clan_joined") else (f" | Clan Warn: {acc.get('clan_join_msg')}" if acc.get("clan_join_msg") else "")
                    _emit(f"[CREATED_OK] {cur_done}/{target_count} Created: {acc.get('name')} | UID: {acc.get('uid')}{j_tag}")
                    return acc

                reason = local_errs[-1] if local_errs else (cls.last_error or "unknown error")
                if "429" in reason or cls.last_rate_limited:
                    if proxy_cnt == 0:
                        rate_limited_flag[0] = True
                        cls.last_rate_limited = True
                        errs.append(reason)
                        return None

                _emit(f"[WARN] Retrying bot #{slot_num} ({reason})...")
                p_url2 = _pick_egress_proxy(exclude={p_url} if p_url else None)
                sess2 = _build_session(proxy_url=p_url2)
                try:
                    retry_acc = cls.create_one(
                        region=region, prefix=clean_prefix, session=sess2, active_mode=active_mode,
                        bio=bio, clan_id=clan_id, error_out=local_errs, proxy_url=p_url2,
                        owner_username=owner_username, group_id=group_id,
                    )
                finally:
                    try:
                        sess2.close()
                    except Exception:
                        pass
                if retry_acc:
                    with done_lock:
                        done_counter[0] += 1
                        cur_done = done_counter[0]
                    j_tag = " | Clan Join Sent" if retry_acc.get("clan_joined") else ""
                    _emit(f"[CREATED_OK] {cur_done}/{target_count} Created: {retry_acc.get('name')} | UID: {retry_acc.get('uid')}{j_tag}")
                    return retry_acc
                if local_errs:
                    errs.append(local_errs[-1])
                if "429" in (local_errs[-1] if local_errs else "") and proxy_cnt == 0:
                    rate_limited_flag[0] = True
                    cls.last_rate_limited = True
                return None
            finally:
                try:
                    sess.close()
                except Exception:
                    pass

        if proxy_cnt == 0:
            for idx in range(1, target_count + 1):
                if rate_limited_flag[0]:
                    break
                try:
                    acc = _worker(idx)
                    if acc:
                        results.append(acc)
                except Exception as exc:
                    errs.append(str(exc)[:120])

            # Non-429 top-up pass even on direct IP so transient login errors don't leave a 3-bot squad
            missing = target_count - len(results)
            if missing > 0 and not rate_limited_flag[0] and not cls.last_rate_limited:
                _emit(f"[RETRY] Topping up {missing} missing bot(s)...")
                for i in range(missing):
                    if rate_limited_flag[0] or cls.last_rate_limited:
                        break
                    try:
                        acc = _worker(len(results) + 1)
                        if acc and len(results) < target_count:
                            results.append(acc)
                    except Exception:
                        pass
        else:
            pool = get_shared_generator_pool()
            futures = [pool.submit(_worker, idx) for idx in range(1, target_count + 1)]
            for fut in as_completed(futures):
                try:
                    acc = fut.result()
                    if acc:
                        results.append(acc)
                except Exception as exc:
                    errs.append(str(exc)[:120])

            missing = target_count - len(results)
            if missing > 0:
                _emit(f"[RETRY] Topping up {missing} remaining bot(s)...")
                time.sleep(0.5)
                topup_futs = [pool.submit(_worker, len(results) + i + 1) for i in range(missing)]
                for fut in as_completed(topup_futs):
                    try:
                        acc = fut.result()
                        if acc and len(results) < target_count:
                            results.append(acc)
                    except Exception:
                        pass

        if not results and errs:
            cls.last_error = errs[-1]
            _emit(f"[DIAG] Upstream reason: {errs[-1]}")
        _emit(f"Generated {len(results)}/{target_count} GLORIX accounts successfully.")
        return results