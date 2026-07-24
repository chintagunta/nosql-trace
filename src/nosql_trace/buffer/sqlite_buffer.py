import glob
import os
import sqlite3
import threading

from nosql_trace.models import LogEvent
from nosql_trace.serialization import dumps_event, loads_event

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA busy_timeout=5000;

CREATE TABLE IF NOT EXISTS pending_logs (
    seq        INTEGER PRIMARY KEY AUTOINCREMENT,
    id         TEXT NOT NULL UNIQUE,
    payload    BLOB NOT NULL,
    created_at REAL NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_pending_seq ON pending_logs(seq);

CREATE TABLE IF NOT EXISTS dead_letter (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    id           TEXT NOT NULL,
    payload      BLOB NOT NULL,
    created_at   REAL NOT NULL,
    attempts     INTEGER NOT NULL DEFAULT 0,
    error_reason TEXT
);
"""


class SQLiteBuffer:
    def __init__(self, path_pattern: str, *, max_buffer_bytes: int, on_drop=None):
        self._path = path_pattern.format(pid=os.getpid())
        self._max_buffer_bytes = max_buffer_bytes
        self._on_drop = on_drop
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()
        self._push_count = 0
        self._recover_stale_files(path_pattern)

    def _recover_stale_files(self, path_pattern: str) -> None:
        directory = os.path.dirname(path_pattern.format(pid="*")) or "."
        pattern = os.path.join(directory, os.path.basename(path_pattern.format(pid="*")))
        for stale_path in glob.glob(pattern):
            if os.path.abspath(stale_path) == os.path.abspath(self._path):
                continue
            try:
                stale_conn = sqlite3.connect(stale_path)
                stale_conn.executescript(_SCHEMA)
                rows = stale_conn.execute(
                    "SELECT id, payload, created_at, attempts FROM pending_logs ORDER BY seq"
                ).fetchall()
                with self._lock:
                    for row_id, payload, created_at, attempts in rows:
                        try:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO pending_logs (id, payload, created_at, attempts) "
                                "VALUES (?, ?, ?, ?)",
                                (row_id, payload, created_at, attempts),
                            )
                        except sqlite3.Error:
                            continue
                    self._conn.commit()
                stale_conn.close()
                os.remove(stale_path)
                for ext in ("-wal", "-shm"):
                    try:
                        os.remove(stale_path + ext)
                    except OSError:
                        pass
            except sqlite3.Error:
                continue

    def push(self, event: LogEvent) -> None:
        import time

        payload = dumps_event(event)
        with self._lock:
            self._conn.execute(
                "INSERT INTO pending_logs (id, payload, created_at) VALUES (?, ?, ?)",
                (event.id, payload, time.time()),
            )
            self._conn.commit()
            self._push_count += 1
            if self._push_count % 100 == 0:
                self.enforce_cap()

    def pop_batch(self, limit: int) -> list[tuple[int, LogEvent]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq, payload FROM pending_logs ORDER BY seq LIMIT ?", (limit,)
            ).fetchall()
        return [(seq, loads_event(payload)) for seq, payload in rows]

    def ack(self, seqs: list[int]) -> None:
        if not seqs:
            return
        placeholders = ",".join("?" * len(seqs))
        with self._lock:
            self._conn.execute(
                f"DELETE FROM pending_logs WHERE seq IN ({placeholders})", seqs
            )
            self._conn.commit()

    def requeue(self, seqs: list[int], *, error_reason: str | None = None, max_retries: int = 8) -> None:
        if not seqs:
            return
        placeholders = ",".join("?" * len(seqs))
        with self._lock:
            self._conn.execute(
                f"UPDATE pending_logs SET attempts = attempts + 1 WHERE seq IN ({placeholders})",
                seqs,
            )
            self._conn.commit()
            rows = self._conn.execute(
                f"SELECT seq, id, payload, created_at, attempts FROM pending_logs "
                f"WHERE seq IN ({placeholders}) AND attempts >= ?",
                (*seqs, max_retries),
            ).fetchall()
            for seq, row_id, payload, created_at, attempts in rows:
                self._conn.execute(
                    "INSERT INTO dead_letter (id, payload, created_at, attempts, error_reason) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (row_id, payload, created_at, attempts, error_reason),
                )
                self._conn.execute("DELETE FROM pending_logs WHERE seq = ?", (seq,))
            self._conn.commit()

    def move_to_dead_letter(self, seqs: list[int], *, error_reason: str) -> None:
        if not seqs:
            return
        placeholders = ",".join("?" * len(seqs))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT seq, id, payload, created_at, attempts FROM pending_logs WHERE seq IN ({placeholders})",
                seqs,
            ).fetchall()
            for seq, row_id, payload, created_at, attempts in rows:
                self._conn.execute(
                    "INSERT INTO dead_letter (id, payload, created_at, attempts, error_reason) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (row_id, payload, created_at, attempts, error_reason),
                )
            self._conn.execute(
                f"DELETE FROM pending_logs WHERE seq IN ({placeholders})", seqs
            )
            self._conn.commit()

    def size(self) -> int:
        with self._lock:
            (count,) = self._conn.execute("SELECT COUNT(*) FROM pending_logs").fetchone()
        return count

    def oldest_pending_age_s(self) -> float | None:
        import time

        with self._lock:
            row = self._conn.execute("SELECT MIN(created_at) FROM pending_logs").fetchone()
        oldest = row[0] if row else None
        if oldest is None:
            return None
        return time.time() - oldest

    def dead_letter_snapshot(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, created_at, attempts, error_reason FROM dead_letter ORDER BY seq"
            ).fetchall()
        return [
            {"id": row_id, "created_at": created_at, "attempts": attempts, "error_reason": error_reason}
            for row_id, created_at, attempts, error_reason in rows
        ]

    def dead_letter_count(self) -> int:
        with self._lock:
            (count,) = self._conn.execute("SELECT COUNT(*) FROM dead_letter").fetchone()
        return count

    def requeue_dead_letters(self, ids: list[str] | None = None, *, only_errors: bool = False) -> int:
        """Moves matching dead_letter rows back into pending_logs with
        attempts reset to 0 (INSERT OR IGNORE on id for dedup), for
        replay()/replay_errors() (FR-008/FR-009). only_errors=True limits
        to rows classified as permanent (error_reason prefixed
        'permanent:' by FlushWorker) rather than transient-retries-exhausted
        ones (prefixed 'transient:') -- reusing DeliveryError.transient, the
        library's existing error classification, per spec Assumptions."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq, id, payload, created_at, error_reason FROM dead_letter ORDER BY seq"
            ).fetchall()
            requeued = 0
            for seq, row_id, payload, created_at, error_reason in rows:
                if ids is not None and row_id not in ids:
                    continue
                if only_errors and (error_reason or "").startswith("transient:"):
                    continue
                self._conn.execute(
                    "INSERT OR IGNORE INTO pending_logs (id, payload, created_at, attempts) "
                    "VALUES (?, ?, ?, 0)",
                    (row_id, payload, created_at),
                )
                self._conn.execute("DELETE FROM dead_letter WHERE seq = ?", (seq,))
                requeued += 1
            self._conn.commit()
        return requeued

    def enforce_cap(self) -> None:
        try:
            file_size = os.path.getsize(self._path)
        except OSError:
            return
        if file_size <= self._max_buffer_bytes:
            return
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq FROM pending_logs ORDER BY seq LIMIT 1000"
            ).fetchall()
        if not rows:
            return
        seqs = [r[0] for r in rows]
        events = self.pop_batch(len(seqs))
        self.ack(seqs)
        if self._on_drop:
            for _, event in events:
                self._on_drop(event, "buffer_cap_exceeded")

    def close(self) -> None:
        with self._lock:
            self._conn.close()
