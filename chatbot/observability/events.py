"""Small, durable, content-free trace ledger shared by chatbot workers.

Only fixed event names, IDs and durations are stored. Request bodies, prompts,
phone numbers and authorization headers must never be passed to this module.
"""

import os
import logging
import math
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from typing import Iterator
from uuid import UUID

from chatbot.observability.tracing import get_operation_id, get_trace_id

_lock = threading.Lock()
logger = logging.getLogger(__name__)
_schema = """CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, at REAL NOT NULL, request_id TEXT NOT NULL,
    operation_id TEXT, service TEXT NOT NULL, kind TEXT NOT NULL,
    name TEXT NOT NULL, outcome TEXT NOT NULL, duration_ms REAL
)"""


def database_path() -> str:
    return os.getenv("CHATBOT_TELEMETRY_DB_PATH", "/tmp/chatbot-telemetry.sqlite3")


def record(kind: str, name: str, outcome: str, duration_ms: float | None = None,
           operation_id: str | None = None, request_id: str | None = None,
           service: str = "chatbot") -> None:
    rid = request_id or get_trace_id()
    if not rid:
        return
    try:
        rid = str(UUID(rid))
        operation_id = operation_id or get_operation_id() or None
        operation_id = str(UUID(operation_id)) if operation_id else None
    except ValueError:
        return
    path = database_path()
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with _lock, sqlite3.connect(path, timeout=5) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(_schema)
            db.execute(
                "INSERT INTO events (at, request_id, operation_id, service, kind, name, outcome, duration_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), rid, operation_id, service, kind, name, outcome, duration_ms),
            )
    except (OSError, sqlite3.Error):
        logger.exception("Could not persist chatbot telemetry")


@contextmanager
def span(kind: str, name: str, operation_id: str | None = None) -> Iterator[None]:
    start = perf_counter()
    try:
        yield
    except BaseException:
        record(kind, name, "error", (perf_counter() - start) * 1000, operation_id)
        raise
    else:
        record(kind, name, "ok", (perf_counter() - start) * 1000, operation_id)


def summary(path: str | None = None) -> dict:
    """Compute stable denominators from the persisted event stream."""
    db_path = path or database_path()
    if not Path(db_path).exists():
        return {"requests": 0, "errors": 0, "p50_ms": None, "p95_ms": None,
                "error_rate": None, "confirmed_attempts": 0, "committed": 0,
                "confirmed_attempt_success_rate": None, "uncertain": 0,
                "uncertain_write_rate": None}
    with sqlite3.connect(db_path) as db:
        rows = db.execute("SELECT kind, outcome, duration_ms, operation_id FROM events").fetchall()
    requests = [r for r in rows if r[0] == "request"]
    durations = sorted(r[2] for r in requests if r[2] is not None)
    writes = [r for r in rows if r[0] == "write" and r[3]]
    percentile = lambda p: durations[max(0, math.ceil(len(durations) * p) - 1)] if durations else None
    results = [r for r in rows if r[0] == "result"]
    errors = sum(r[1] != "ok" for r in results) if results else sum(r[1] != "ok" for r in requests)
    attempted_ids = {r[3] for r in writes if r[1] == "in_progress"}
    committed_ids = {r[3] for r in writes if r[1] == "committed"}
    uncertain_ids = {r[3] for r in writes if r[1] == "uncertain"}
    attempts = len(attempted_ids)
    committed = len(attempted_ids & committed_ids)
    uncertain = len(attempted_ids & uncertain_ids)
    return {"requests": len(requests), "errors": errors,
            "p50_ms": percentile(.5), "p95_ms": percentile(.95),
            "error_rate": errors / len(results or requests) if results or requests else None,
            "confirmed_attempts": attempts, "committed": committed,
            "confirmed_attempt_success_rate": committed / attempts if attempts else None,
            "uncertain": uncertain,
            "uncertain_write_rate": uncertain / attempts if attempts else None}


def trace(request_id: str, path: str | None = None) -> list[dict]:
    """Read the content-free event sequence for one request UUID."""
    request_id = str(UUID(request_id))
    db_path = path or database_path()
    if not Path(db_path).exists():
        return []
    with sqlite3.connect(db_path) as db:
        rows = db.execute(
            "SELECT at, operation_id, service, kind, name, outcome, duration_ms "
            "FROM events WHERE request_id = ? ORDER BY id", (request_id,),
        ).fetchall()
    keys = ("at", "operation_id", "service", "kind", "name", "outcome", "duration_ms")
    return [dict(zip(keys, row)) for row in rows]


def operation_trace(operation_id: str, path: str | None = None) -> list[dict]:
    """Follow a keyed write across its original and reconciliation requests."""
    operation_id = str(UUID(operation_id))
    db_path = path or database_path()
    if not Path(db_path).exists():
        return []
    with sqlite3.connect(db_path) as db:
        rows = db.execute(
            "SELECT at, request_id, service, kind, name, outcome, duration_ms "
            "FROM events WHERE operation_id = ? ORDER BY id", (operation_id,),
        ).fetchall()
    keys = ("at", "request_id", "service", "kind", "name", "outcome", "duration_ms")
    return [dict(zip(keys, row)) for row in rows]


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Inspect durable content-free chat traces")
    parser.add_argument("--trace", help="Request UUID to inspect")
    parser.add_argument("--operation", help="Operation UUID to follow across requests")
    parser.add_argument("--database", help="Override CHATBOT_TELEMETRY_DB_PATH")
    args = parser.parse_args()
    if args.trace and args.operation:
        parser.error("Choose --trace or --operation")
    result = (trace(args.trace, args.database) if args.trace else
              operation_trace(args.operation, args.database) if args.operation else
              summary(args.database))
    print(json.dumps(result, indent=2))
