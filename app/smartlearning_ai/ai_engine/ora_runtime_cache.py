import os
import json
import hashlib
import sqlite3
import time
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "ora_runtime_cache.sqlite3"
TTL = 7 * 24 * 3600
MAX_ROWS = 5000

def connect():
    fd = os.open(str(DB), os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    os.chmod(DB, 0o600)
    conn = sqlite3.connect(str(DB), timeout=10)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ora_cache (
            cache_key TEXT PRIMARY KEY,
            result_json TEXT NOT NULL,
            created_at INTEGER NOT NULL
        )
    """)
    return conn

def fingerprint(key):
    raw = json.dumps(key, default=str, ensure_ascii=False,
                     sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

def load(key):
    if key is None:
        return None
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT result_json FROM ora_cache "
                "WHERE cache_key=? AND created_at>=?",
                (fingerprint(key), int(time.time()) - TTL)
            ).fetchone()
        return tuple(json.loads(row[0])) if row else None
    except (sqlite3.Error, OSError, ValueError):
        return None

def save(key, result):
    if key is None:
        return
    try:
        with connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO ora_cache VALUES (?, ?, ?)",
                (fingerprint(key),
                 json.dumps(result, ensure_ascii=False),
                 int(time.time()))
            )
            conn.execute(
                "DELETE FROM ora_cache WHERE created_at < ?",
                (int(time.time()) - TTL,)
            )
            conn.execute(
                "DELETE FROM ora_cache WHERE cache_key IN "
                "(SELECT cache_key FROM ora_cache "
                "ORDER BY created_at DESC LIMIT -1 OFFSET ?)",
                (MAX_ROWS,)
            )
    except (sqlite3.Error, OSError, ValueError):
        pass
