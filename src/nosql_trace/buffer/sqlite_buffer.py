import glob
import logging
import os
import sqlite3
import threading
import time

from nosql_trace.models import LogEvent
from nosql_trace.serialization import dumps_event, loads_event

_logger = logging.getLogger("nosql_trace")

_STALE_UNPARSEABLE_AGE_S = 3600.0


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, just owned by another user
    except OSError:
        return False
    return True


def _extract_pid_str(path_pattern: str, stale_path: str) -> str | None:
    prefix, _, suffix = os.path.basename(path_pattern).partition("{pid}")
    basename = os.path.basename(stale_path)
    if not basename.startswith(prefix):
        return None
    if suffix and not basename.endswith(suffix):
        return None
    return basename[len(prefix): len(basename) - len(suffix)] if suffix else basename[len(prefix):]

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
    def __init__(
        self,
        path_pattern: str,
        *,
        max_buffer_bytes: int,
        on_drop=None,
        durable_push: bool = False,
        commit_batch_size: int = 200,
    ):
        self._path = path_pattern.format(pid=os.getpid())
        self._max_buffer_bytes = max_buffer_bytes
        self._on_drop = on_drop
        self._durable_push = durable_push
        self._commit_batch_size = commit_batch_size
        self._staged: list[tuple[str, bytes, float]] = []
        self._staged_lock = threading.Lock()
        self.notify_size_threshold_cb = None
        self.size_threshold: int | None = None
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
            pid_str = _extract_pid_str(path_pattern, stale_path)
            if pid_str is not None and pid_str.isdigit():
                if _pid_alive(int(pid_str)):
                    continue  # sibling still running; not ours to touch
            else:
                try:
                    age = time.time() - os.path.getmtime(stale_path)
                except OSError:
                    continue
                if age <= _STALE_UNPARSEABLE_AGE_S:
                    continue  # unparseable pid: only claim once clearly abandoned
            try:
                stale_conn = sqlite3.connect(stale_path)
                stale_conn.executescript(_SCHEMA)
                pending_rows = stale_conn.execute(
                    "SELECT id, payload, created_at, attempts FROM pending_logs ORDER BY seq"
                ).fetchall()
                dead_letter_rows = stale_conn.execute(
                    "SELECT id, payload, created_at, attempts, error_reason FROM dead_letter ORDER BY seq"
                ).fetchall()
                with self._lock:
                    for row_id, payload, created_at, attempts in pending_rows:
                        try:
                            self._conn.execute(
                                "INSERT OR IGNORE INTO pending_logs (id, payload, created_at, attempts) "
                                "VALUES (?, ?, ?, ?)",
                                (row_id, payload, created_at, attempts),
                            )
                        except sqlite3.Error:
                            continue
                    for row_id, payload, created_at, attempts, error_reason in dead_letter_rows:
                        try:
                            self._conn.execute(
                                "INSERT INTO dead_letter (id, payload, created_at, attempts, error_reason) "
                                "VALUES (?, ?, ?, ?, ?)",
                                (row_id, payload, created_at, attempts, error_reason),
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
        payload = getattr(event, "_cached_payload", None)
        if payload is None:
            payload = dumps_event(event)
        should_notify = False
        if self._durable_push:
            with self._lock:
                self._conn.execute(
                    "INSERT INTO pending_logs (id, payload, created_at) VALUES (?, ?, ?)",
                    (event.id, payload, time.time()),
                )
                self._conn.commit()
                self._push_count += 1
                if self._push_count % 100 == 0:
                    self._enforce_cap_locked()
                if self.size_threshold is not None:
                    should_notify = self._pending_count_locked() >= self.size_threshold
        else:
            # Uses a dedicated lock guarding only the in-memory deque, never
            # the sqlite connection lock, so push() can never block behind a
            # worker-thread commit in progress -- the crux of the p99 <100us
            # budget (FR-011, research R6).
            with self._staged_lock:
                self._staged.append((event.id, payload, time.time()))
                staged_len = len(self._staged)
            should_notify = staged_len >= self._commit_batch_size or (
                self.size_threshold is not None and staged_len >= self.size_threshold
            )
        if should_notify and self.notify_size_threshold_cb is not None:
            self.notify_size_threshold_cb()

    def _pending_count_locked(self) -> int:
        """Assumes self._lock is already held."""
        (count,) = self._conn.execute("SELECT COUNT(*) FROM pending_logs").fetchone()
        with self._staged_lock:
            return count + len(self._staged)

    def _take_staged_batch(self) -> list[tuple[str, bytes, float]]:
        with self._staged_lock:
            if not self._staged:
                return []
            batch = self._staged
            self._staged = []
            return batch

    def _commit_staged_locked(self, batch: list[tuple[str, bytes, float]]) -> None:
        """Assumes self._lock is already held."""
        if not batch:
            return
        self._conn.executemany(
            "INSERT INTO pending_logs (id, payload, created_at) VALUES (?, ?, ?)",
            batch,
        )
        self._conn.commit()
        self._push_count += len(batch)
        self._enforce_cap_locked()

    def drain_staged(self) -> None:
        """Commits any memory-only staged events into pending_logs in one
        batched transaction (FR-011, research R6). Safe to call whether or
        not there is anything staged."""
        batch = self._take_staged_batch()
        if not batch:
            return
        with self._lock:
            self._commit_staged_locked(batch)

    def pop_batch(self, limit: int) -> list[tuple[int, LogEvent]]:
        batch = self._take_staged_batch()
        with self._lock:
            self._commit_staged_locked(batch)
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
            return self._pending_count_locked()

    def oldest_pending_age_s(self) -> float | None:
        with self._lock:
            row = self._conn.execute("SELECT MIN(created_at) FROM pending_logs").fetchone()
            db_oldest = row[0] if row else None
            with self._staged_lock:
                staged_oldest = self._staged[0][2] if self._staged else None
        candidates = [t for t in (db_oldest, staged_oldest) if t is not None]
        if not candidates:
            return None
        return time.time() - min(candidates)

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
        with self._lock:
            self._enforce_cap_locked()

    def _enforce_cap_locked(self) -> None:
        """Assumes self._lock is already held by the caller; uses raw SQL
        (no calls to public locking methods) to avoid re-acquiring the
        non-reentrant lock (FR-001, research R1)."""
        try:
            file_size = os.path.getsize(self._path)
        except OSError:
            return
        if file_size <= self._max_buffer_bytes:
            return
        rows = self._conn.execute(
            "SELECT seq, id, payload FROM pending_logs ORDER BY seq LIMIT 1000"
        ).fetchall()
        if not rows:
            return
        seqs = [r[0] for r in rows]
        placeholders = ",".join("?" * len(seqs))
        self._conn.execute(f"DELETE FROM pending_logs WHERE seq IN ({placeholders})", seqs)
        self._conn.commit()
        _logger.warning("nosql_trace: buffer cap exceeded, dropping %d event(s)", len(rows))
        if self._on_drop:
            for _, row_id, payload in rows:
                self._on_drop(loads_event(payload), "buffer_cap_exceeded")

    def file_size_bytes(self) -> int:
        try:
            return os.path.getsize(self._path)
        except OSError:
            return 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()
