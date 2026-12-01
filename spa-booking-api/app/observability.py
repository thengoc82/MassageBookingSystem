"""Content-free Flask timing events compatible with the chatbot trace ledger."""

import logging
import os
import sqlite3
import time
from pathlib import Path
from uuid import UUID

from flask import g, request

logger = logging.getLogger(__name__)


def _uuid_header(name):
    value = request.headers.get(name)
    try:
        return str(UUID(value)) if value else None
    except ValueError:
        return None


def install(app):
    @app.before_request
    def start_trace():
        g.trace_started = time.perf_counter()
        g.trace_request_id = _uuid_header('X-Request-ID')
        g.trace_operation_id = _uuid_header('X-Operation-ID')

    @app.after_request
    def finish_trace(response):
        request_id = getattr(g, 'trace_request_id', None)
        if not request_id:
            return response
        response.headers['X-Request-ID'] = request_id
        operation_id = getattr(g, 'trace_operation_id', None)
        route = request.url_rule.rule if request.url_rule else 'unmatched'
        duration_ms = (time.perf_counter() - g.trace_started) * 1000
        path = os.getenv('CHATBOT_TELEMETRY_DB_PATH', '/tmp/chatbot-telemetry.sqlite3')
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(path, timeout=5) as db:
                db.execute('PRAGMA journal_mode=WAL')
                db.execute('''CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, at REAL NOT NULL, request_id TEXT NOT NULL,
                    operation_id TEXT, service TEXT NOT NULL, kind TEXT NOT NULL,
                    name TEXT NOT NULL, outcome TEXT NOT NULL, duration_ms REAL
                )''')
                db.execute('''INSERT INTO events
                    (at, request_id, operation_id, service, kind, name, outcome, duration_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                    (time.time(), request_id, operation_id, 'flask', 'route',
                     f'{request.method} {route}',
                     'ok' if response.status_code < 400 else 'error', duration_ms))
        except (OSError, sqlite3.Error):
            logger.exception('Could not persist Flask telemetry')
        return response
