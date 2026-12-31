"""Local SQLite persistence for OFFAI chat history (with 1-day auto-purge) and key-point memory."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ChatStorage:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tokens_per_sec REAL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL DEFAULT 'key_point',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conv
                    ON messages(conversation_id, id);
                """
            )

    def purge_old_conversations(self, max_age_hours: int = 24) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max_age_hours)).isoformat(
            timespec="seconds"
        )
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversations WHERE updated_at < ?", (cutoff,)
            )
            return cur.rowcount

    def list_conversations(self, query: str = "") -> list[dict]:
        q = query.strip().lower()
        with self._lock, self._connect() as conn:
            if q:
                rows = conn.execute(
                    """
                    SELECT c.id, c.title, c.created_at, c.updated_at,
                           COUNT(m.id) AS message_count
                    FROM conversations c
                    LEFT JOIN messages m ON m.conversation_id = c.id
                    WHERE LOWER(c.title) LIKE ?
                    GROUP BY c.id
                    ORDER BY c.updated_at DESC
                    """,
                    (f"%{q}%",),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT c.id, c.title, c.created_at, c.updated_at,
                           COUNT(m.id) AS message_count
                    FROM conversations c
                    LEFT JOIN messages m ON m.conversation_id = c.id
                    GROUP BY c.id
                    ORDER BY c.updated_at DESC
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def create_conversation(self, title: str = "New Chat") -> dict:
        conv_id = uuid.uuid4().hex[:12]
        now = _utc_now()
        clean_title = (title or "New Chat").strip()[:80]
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (conv_id, clean_title, now, now),
            )
        return {
            "id": conv_id,
            "title": clean_title,
            "created_at": now,
            "updated_at": now,
            "messages": [],
        }

    def get_conversation(self, conv_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            conv = conn.execute(
                "SELECT id, title, created_at, updated_at FROM conversations WHERE id = ?",
                (conv_id,),
            ).fetchone()
            if not conv:
                return None
            msgs = conn.execute(
                """
                SELECT id, role, content, tokens_per_sec, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (conv_id,),
            ).fetchall()
            result = dict(conv)
            result["messages"] = [dict(m) for m in msgs]
            return result

    def rename_conversation(self, conv_id: str, title: str) -> bool:
        clean_title = title.strip()[:80]
        if not clean_title:
            return False
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                (clean_title, _utc_now(), conv_id),
            )
            return cur.rowcount > 0

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            return cur.rowcount > 0

    def add_message(
        self,
        conv_id: str,
        role: str,
        content: str,
        tokens_per_sec: float = 0.0,
    ) -> dict:
        now = _utc_now()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (conversation_id, role, content, tokens_per_sec, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (conv_id, role, content, tokens_per_sec, now),
            )
            if role == "user":
                row = conn.execute(
                    "SELECT title FROM conversations WHERE id = ?", (conv_id,)
                ).fetchone()
                if row and row["title"] == "New Chat":
                    snippet = " ".join(content.strip().split())[:48]
                    if len(content.strip()) > 48:
                        snippet += "..."
                    conn.execute(
                        "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                        (snippet or "New Chat", now, conv_id),
                    )
                else:
                    conn.execute(
                        "UPDATE conversations SET updated_at = ? WHERE id = ?",
                        (now, conv_id),
                    )
            else:
                conn.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (now, conv_id),
                )
            return {
                "id": cur.lastrowid,
                "conversation_id": conv_id,
                "role": role,
                "content": content,
                "tokens_per_sec": tokens_per_sec,
                "created_at": now,
            }

    # Key-point Memory CRUD
    def list_memories(self, limit: int = 30) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, content, category, created_at FROM memories ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_memory(self, content: str, category: str = "key_point") -> dict | None:
        clean = " ".join(content.strip().split())[:220]
        if len(clean) < 4:
            return None
        now = _utc_now()
        with self._lock, self._connect() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO memories (content, category, created_at) VALUES (?, ?, ?)",
                    (clean, category, now),
                )
                return {
                    "id": cur.lastrowid,
                    "content": clean,
                    "category": category,
                    "created_at": now,
                }
            except sqlite3.IntegrityError:
                return None

    def delete_memory(self, mem_id: int) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id = ?", (mem_id,))
            return cur.rowcount > 0

    def clear_memories(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM memories")
            return cur.rowcount
