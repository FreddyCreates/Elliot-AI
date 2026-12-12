"""Durable single-operator SQLite store. No SQL from models or user content."""
from __future__ import annotations
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def utc():
    return datetime.now(timezone.utc).isoformat()


def db_path():
    return Path(os.getenv("ELLIOT_DB", "data/elliot.sqlite3"))


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=12, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=12000")
    try:
        yield conn
    finally:
        conn.close()


def init():
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS threads (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
          id TEXT PRIMARY KEY, thread_id TEXT NOT NULL REFERENCES threads(id),
          role TEXT NOT NULL CHECK (role IN ('user','assistant')),
          content TEXT NOT NULL, created TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages(thread_id,created);
        CREATE TABLE IF NOT EXISTS memories (
          id TEXT PRIMARY KEY, label TEXT NOT NULL, content TEXT NOT NULL,
          created TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS agents (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
          summary TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'available'
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id TEXT PRIMARY KEY, objective TEXT NOT NULL, state TEXT NOT NULL,
          steps_json TEXT NOT NULL, results_json TEXT NOT NULL,
          created TEXT NOT NULL, updated TEXT NOT NULL, receipt TEXT
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES tasks(id),
          kind TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL
        );
        """)
        db.executemany(
            "INSERT OR IGNORE INTO agents (id,name,role,summary) VALUES (?,?,?,?)",
            [
                ("elliot", "Elliot", "Orchestrator", "Plans bounded work and produces evidence."),
                ("scout", "Scout", "Discovery", "Finds and checks third-party capabilities."),
                ("architect", "Architect", "Engineering", "Structures software problems into reviewable work."),
                ("auditor", "Auditor", "Verifier", "Checks outputs, limitations and receipts."),
            ],
        )


def uid(prefix):
    return prefix + "_" + uuid.uuid4().hex[:20]


def rows(sql, args=()):
    with connect() as db:
        return [dict(x) for x in db.execute(sql, args).fetchall()]


def insert_thread(title):
    tid, stamp = uid("thr"), utc()
    with connect() as db:
        db.execute("INSERT INTO threads VALUES(?,?,?,?)", (tid, title[:100], stamp, stamp))
    return tid


def add_message(thread_id, role, content):
    stamp = utc()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM threads WHERE id=?", (thread_id,)).fetchone():
            db.execute("ROLLBACK")
            raise KeyError("Thread not found")
        mid = uid("msg")
        db.execute("INSERT INTO messages VALUES(?,?,?,?,?)", (mid, thread_id, role, content, stamp))
        db.execute("UPDATE threads SET updated=? WHERE id=?", (stamp, thread_id))
        db.execute("COMMIT")
    return mid


def log(task_id, kind, payload):
    with connect() as db:
        db.execute("INSERT INTO events(task_id,kind,payload,created) VALUES (?,?,?,?)", (task_id,kind,json.dumps(payload,sort_keys=True),utc()))
