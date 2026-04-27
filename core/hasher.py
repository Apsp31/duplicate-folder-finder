"""
File hashing with a persistent SQLite cache.
Cache key: (resolved_path, mtime, size) -> xxhash hex digest.
Each thread gets its own SQLite connection via threading.local.
"""
import sqlite3
import threading
from pathlib import Path

import xxhash

APP_DIR = Path.home() / ".duplicate-finder"
CACHE_DB = APP_DIR / "hash_cache.db"


class FileHasher:
    def __init__(self, cache_path: Path = CACHE_DB):
        self.cache_path = cache_path
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()

        # Initialise schema on the calling thread's connection.
        conn = self._conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS file_hashes (
                path  TEXT    NOT NULL,
                mtime REAL    NOT NULL,
                size  INTEGER NOT NULL,
                hash  TEXT    NOT NULL,
                PRIMARY KEY (path, mtime, size)
            )
        """)
        conn.commit()

    def _conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn"):
            c = sqlite3.connect(str(self.cache_path), check_same_thread=False)
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = c
        return self._local.conn

    def hash_file(self, path: Path) -> str | None:
        """Return xxh64 hex digest for *path*, reading from cache when valid."""
        try:
            stat = path.stat()
            mtime, size = stat.st_mtime, stat.st_size
            key = str(path.resolve())

            conn = self._conn()
            row = conn.execute(
                "SELECT hash FROM file_hashes WHERE path=? AND mtime=? AND size=?",
                (key, mtime, size),
            ).fetchone()
            if row:
                return row[0]

            h = xxhash.xxh64()
            with open(path, "rb") as fh:
                while chunk := fh.read(1 << 20):  # 1 MiB chunks
                    h.update(chunk)
            digest = h.hexdigest()

            try:
                conn.execute(
                    "INSERT OR REPLACE INTO file_hashes VALUES (?,?,?,?)",
                    (key, mtime, size, digest),
                )
                conn.commit()
            except sqlite3.OperationalError:
                pass  # Concurrent write race — cache miss is safe to ignore.

            return digest
        except (OSError, PermissionError):
            return None

    def prune_stale(self) -> int:
        """Remove cache rows for files that no longer exist. Returns count removed."""
        conn = self._conn()
        rows = conn.execute("SELECT DISTINCT path FROM file_hashes").fetchall()
        stale = [r[0] for r in rows if not Path(r[0]).exists()]
        if stale:
            conn.executemany("DELETE FROM file_hashes WHERE path=?", [(p,) for p in stale])
            conn.commit()
        return len(stale)
