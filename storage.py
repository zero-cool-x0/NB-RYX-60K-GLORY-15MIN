"""Persistent key-value storage for GLORIX.

Why this exists: Railway's container filesystem is ephemeral — every redeploy
wipes JSON files, so users/settings/payments vanished and old users had to
sign up again. When DATABASE_URL is set (Railway PostgreSQL), all app data
lives in a Postgres table and survives every redeploy. Without DATABASE_URL
it falls back to the original JSON files (local dev unchanged).

On first database boot, any existing JSON files are imported automatically.
"""

import json
import os
import threading

_BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", "").strip() or _BASE
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

_LOCK = threading.RLock()
_pool = None
_pool_failed = False

# key -> candidate file paths (read order); first path is the write target.
def _paths(key):
    if key.startswith("team:"):
        gid = key[5:]
        return [os.path.join(DATA_DIR, "teams", f"group_{gid}.json")]
    if key in ("accounts", "devices", "pool_accounts"):
        return [os.path.join(DATA_DIR, "data", f"{key}.json"),
                os.path.join(DATA_DIR, f"{key}.json")]
    return [os.path.join(DATA_DIR, f"{key}.json")]

_TEXT_PATHS = {
    "proxies": [os.path.join(DATA_DIR, "data", "proxies.txt"),
                os.path.join(DATA_DIR, "proxies.txt")],
    "session_secret": [os.path.join(DATA_DIR, ".session_secret")],
}

_KNOWN_KEYS = ["settings", "payments", "glory", "users", "coupons", "notices",
               "accounts", "devices", "pool_accounts", "token_cache",
               "clan_history", "revoked_sessions"]


def _get_pool():
    global _pool, _pool_failed
    if not DATABASE_URL or _pool_failed:
        return None
    if _pool is not None:
        return _pool
    with _LOCK:
        if _pool is not None:
            return _pool
        try:
            import psycopg2.pool
            try:
                pool = psycopg2.pool.ThreadedConnectionPool(1, 5, DATABASE_URL)
            except Exception:
                sep = "&" if "?" in DATABASE_URL else "?"
                pool = psycopg2.pool.ThreadedConnectionPool(
                    1, 5, DATABASE_URL + sep + "sslmode=require")
            conn = pool.getconn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "CREATE TABLE IF NOT EXISTS glorix_kv "
                        "(key TEXT PRIMARY KEY, value JSONB NOT NULL)")
                conn.commit()
            finally:
                pool.putconn(conn)
            _pool = pool
            print("[STORAGE] PostgreSQL connected — data survives redeploys")
            _migrate_files()
            return _pool
        except Exception as e:
            _pool_failed = True
            print(f"[STORAGE] PostgreSQL unavailable ({e}); falling back to JSON files")
            return None


def mode() -> str:
    return "postgres" if _get_pool() is not None else "json-files"


def _read_file_json(key):
    for p in _paths(key):
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None
    return None


def _write_file_json(key, value):
    p = _paths(key)[0]
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2)
    os.replace(tmp, p)


def _migrate_files():
    """Import existing JSON files into Postgres once (only missing keys)."""
    try:
        for key in _KNOWN_KEYS:
            if _db_get(key, None) is None:
                val = _read_file_json(key)
                if val is not None:
                    _db_set(key, val)
        teams_dir = os.path.join(DATA_DIR, "teams")
        if os.path.isdir(teams_dir):
            for fn in os.listdir(teams_dir):
                if fn.startswith("group_") and fn.endswith(".json"):
                    gid = fn[len("group_"):-len(".json")]
                    key = f"team:{gid}"
                    if _db_get(key, None) is None:
                        val = _read_file_json(key)
                        if val is not None:
                            _db_set(key, val)
        for tkey, paths in _TEXT_PATHS.items():
            if _db_get(tkey, None) is None:
                for p in paths:
                    if os.path.exists(p):
                        try:
                            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                                _db_set(tkey, f.read())
                        except Exception:
                            pass
                        break
    except Exception as e:
        print(f"[STORAGE] file migration skipped: {e}")


def _db_get(key, default):
    pool = _get_pool()
    if pool is None:
        return default
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM glorix_kv WHERE key = %s", (key,))
            row = cur.fetchone()
        conn.commit()
        return row[0] if row else default
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"[STORAGE] db get failed for {key}: {e}")
        return default
    finally:
        pool.putconn(conn)


def _db_set(key, value):
    pool = _get_pool()
    if pool is None:
        return False
    from psycopg2.extras import Json
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO glorix_kv (key, value) VALUES (%s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                (key, Json(value)))
        conn.commit()
        return True
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"[STORAGE] db set failed for {key}: {e}")
        return False
    finally:
        pool.putconn(conn)


def kv_get(key, default=None):
    if _get_pool() is not None:
        val = _db_get(key, None)
        if val is not None:
            return val
        # Not in DB yet: check legacy file once and import it.
        val = _read_file_json(key)
        if val is not None:
            _db_set(key, val)
            return val
        return default
    val = _read_file_json(key)
    return val if val is not None else default


def kv_set(key, value):
    if _get_pool() is not None and _db_set(key, value):
        return
    try:
        _write_file_json(key, value)
    except Exception:
        pass


def kv_delete(key):
    pool = _get_pool()
    if pool is not None:
        conn = pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM glorix_kv WHERE key = %s", (key,))
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        finally:
            pool.putconn(conn)
    for p in _paths(key):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass


def kv_keys(prefix):
    keys = set()
    pool = _get_pool()
    if pool is not None:
        conn = pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT key FROM glorix_kv WHERE key LIKE %s", (prefix + "%",))
                keys.update(r[0] for r in cur.fetchall())
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        finally:
            pool.putconn(conn)
    if prefix == "team:":
        teams_dir = os.path.join(DATA_DIR, "teams")
        if os.path.isdir(teams_dir):
            for fn in os.listdir(teams_dir):
                if fn.startswith("group_") and fn.endswith(".json"):
                    keys.add("team:" + fn[len("group_"):-len(".json")])
    return sorted(keys)


def kv_get_text(key, default=""):
    if _get_pool() is not None:
        val = _db_get(key, None)
        if isinstance(val, str):
            return val
        for p in _TEXT_PATHS.get(key, []):
            if os.path.exists(p):
                try:
                    with open(p, "r", encoding="utf-8", errors="ignore") as f:
                        txt = f.read()
                    _db_set(key, txt)
                    return txt
                except Exception:
                    pass
        return default
    for p in _TEXT_PATHS.get(key, []):
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8", errors="ignore") as f:
                    return f.read()
            except Exception:
                pass
    return default


def kv_set_text(key, text):
    if _get_pool() is not None and _db_set(key, text):
        return
    paths = _TEXT_PATHS.get(key) or [os.path.join(DATA_DIR, f"{key}.txt")]
    p = paths[0]
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, p)
    except Exception:
        pass
