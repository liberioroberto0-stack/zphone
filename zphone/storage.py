from __future__ import annotations

import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from .models import (
    CallRecord,
    ChatMessage,
    Contact,
    ConversationSummary,
    ENC_ZRTP,
    SipAccount,
    extract_display_fallback,
    normalize_sip_uri,
)

if sys.platform == "win32":
    DEFAULT_DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "ZPhone"
else:
    DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / "zphone"


class Storage:
    """SQLite persistence layer for accounts, contacts, call history, SIP messages, and settings."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            DEFAULT_DATA_DIR.mkdir(parents=True, exist_ok=True)
            db_path = DEFAULT_DATA_DIR / "zphone.db"
        else:
            db_path = Path(db_path)
            db_path.parent.mkdir(parents=True, exist_ok=True)

        self.db_path = db_path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self.conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;
                PRAGMA busy_timeout=5000;
                PRAGMA foreign_keys=ON;

            CREATE TABLE IF NOT EXISTS accounts (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name         TEXT NOT NULL DEFAULT '',
                username             TEXT NOT NULL,
                auth_user            TEXT NOT NULL DEFAULT '',
                password             TEXT NOT NULL DEFAULT '',
                domain               TEXT NOT NULL,
                port                 INTEGER NOT NULL DEFAULT 5060,
                transport            INTEGER NOT NULL DEFAULT 2,
                outbound_proxy       TEXT NOT NULL DEFAULT '',
                stun_server          TEXT NOT NULL DEFAULT '',
                ice_enabled          INTEGER NOT NULL DEFAULT 1,
                encryption           INTEGER NOT NULL DEFAULT 2,
                mandatory_encryption INTEGER NOT NULL DEFAULT 0,
                enabled              INTEGER NOT NULL DEFAULT 1,
                is_default           INTEGER NOT NULL DEFAULT 0,
                expires              INTEGER NOT NULL DEFAULT 3600
            );

            CREATE TABLE IF NOT EXISTS contacts (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                name         TEXT NOT NULL,
                sip_uri      TEXT NOT NULL,
                phone        TEXT NOT NULL DEFAULT '',
                organization TEXT NOT NULL DEFAULT '',
                notes        TEXT NOT NULL DEFAULT '',
                favorite     INTEGER NOT NULL DEFAULT 0,
                created_at   INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_contacts_uri ON contacts(sip_uri);

            CREATE TABLE IF NOT EXISTS call_history (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id     INTEGER NOT NULL DEFAULT 0,
                direction      TEXT NOT NULL,
                remote_uri     TEXT NOT NULL,
                remote_name    TEXT NOT NULL DEFAULT '',
                started_at     INTEGER NOT NULL,
                duration_sec   INTEGER NOT NULL DEFAULT 0,
                status         TEXT NOT NULL DEFAULT 'answered',
                has_video      INTEGER NOT NULL DEFAULT 0,
                encryption     TEXT NOT NULL DEFAULT 'None',
                zrtp_verified  INTEGER NOT NULL DEFAULT 0,
                recording_path TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_calls_started ON call_history(started_at DESC);

            CREATE TABLE IF NOT EXISTS messages (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id    INTEGER NOT NULL DEFAULT 0,
                peer_uri      TEXT NOT NULL,
                peer_name     TEXT NOT NULL DEFAULT '',
                direction     TEXT NOT NULL,
                body          TEXT NOT NULL,
                timestamp     INTEGER NOT NULL,
                status        TEXT NOT NULL DEFAULT 'received',
                is_read       INTEGER NOT NULL DEFAULT 0,
                engine_msg_id INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_messages_peer_ts ON messages(peer_uri, timestamp);
            CREATE INDEX IF NOT EXISTS idx_messages_account_peer
                ON messages(account_id, LOWER(peer_uri), timestamp);

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
            )
            self.conn.commit()

    # =========================================================================
    # Settings
    # =========================================================================
    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, str(value)),
            )
            self.conn.commit()

    def get_all_settings(self) -> Dict[str, str]:
        with self._lock:
            rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
            return {r["key"]: r["value"] for r in rows}

    # =========================================================================
    # Accounts (multi-account)
    # =========================================================================
    def list_accounts(self) -> List[SipAccount]:
        with self._lock:
            rows = self.conn.execute("SELECT * FROM accounts ORDER BY is_default DESC, id ASC").fetchall()
            return [self._row_to_account(r) for r in rows]

    def get_account(self, account_id: int) -> Optional[SipAccount]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
            return self._row_to_account(row) if row else None

    def get_default_account(self) -> Optional[SipAccount]:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM accounts WHERE enabled = 1 ORDER BY is_default DESC, id ASC LIMIT 1"
            ).fetchone()
            return self._row_to_account(row) if row else None

    def save_account(self, acc: SipAccount) -> SipAccount:
        with self._lock:
            cur = self.conn.cursor()
            if acc.is_default:
                cur.execute("UPDATE accounts SET is_default = 0")

            if acc.id > 0:
                cur.execute(
                    """
                    UPDATE accounts SET
                        display_name=?, username=?, auth_user=?, password=?, domain=?,
                        port=?, transport=?, outbound_proxy=?, stun_server=?, ice_enabled=?,
                        encryption=?, mandatory_encryption=?, enabled=?, is_default=?, expires=?
                    WHERE id=?
                    """,
                    (
                        acc.display_name, acc.username, acc.auth_user, acc.password, acc.domain,
                        acc.port, acc.transport, acc.outbound_proxy, acc.stun_server,
                        1 if acc.ice_enabled else 0, acc.encryption,
                        1 if acc.mandatory_encryption else 0, 1 if acc.enabled else 0,
                        1 if acc.is_default else 0, acc.expires, acc.id,
                    ),
                )
            else:
                # First account automatically becomes default
                cnt = cur.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
                if cnt == 0:
                    acc.is_default = True
                cur.execute(
                    """
                    INSERT INTO accounts(
                        display_name, username, auth_user, password, domain,
                        port, transport, outbound_proxy, stun_server, ice_enabled,
                        encryption, mandatory_encryption, enabled, is_default, expires
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        acc.display_name, acc.username, acc.auth_user, acc.password, acc.domain,
                        acc.port, acc.transport, acc.outbound_proxy, acc.stun_server,
                        1 if acc.ice_enabled else 0, acc.encryption,
                        1 if acc.mandatory_encryption else 0, 1 if acc.enabled else 0,
                        1 if acc.is_default else 0, acc.expires,
                    ),
                )
                acc.id = int(cur.lastrowid)
            self.conn.commit()
            return acc

    def delete_account(self, account_id: int) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
            # Ensure at least one default remains
            row = self.conn.execute("SELECT id FROM accounts WHERE is_default = 1").fetchone()
            if not row:
                first = self.conn.execute("SELECT id FROM accounts ORDER BY id ASC LIMIT 1").fetchone()
                if first:
                    self.conn.execute("UPDATE accounts SET is_default = 1 WHERE id = ?", (first["id"],))
            self.conn.commit()

    def set_default_account(self, account_id: int) -> None:
        with self._lock:
            self.conn.execute("UPDATE accounts SET is_default = 0")
            self.conn.execute("UPDATE accounts SET is_default = 1 WHERE id = ?", (account_id,))
            self.conn.commit()

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> SipAccount:
        return SipAccount(
            id=row["id"],
            display_name=row["display_name"],
            username=row["username"],
            auth_user=row["auth_user"],
            password=row["password"],
            domain=row["domain"],
            port=row["port"],
            transport=row["transport"],
            outbound_proxy=row["outbound_proxy"],
            stun_server=row["stun_server"],
            ice_enabled=bool(row["ice_enabled"]),
            encryption=row["encryption"],
            mandatory_encryption=bool(row["mandatory_encryption"]),
            enabled=bool(row["enabled"]),
            is_default=bool(row["is_default"]),
            expires=row["expires"],
        )

    # =========================================================================
    # Contacts
    # =========================================================================
    def list_contacts(self, query: str = "", favorites_only: bool = False) -> List[Contact]:
        with self._lock:
            sql = "SELECT * FROM contacts WHERE 1=1"
            params: list = []
            if favorites_only:
                sql += " AND favorite = 1"
            if query.strip():
                q = f"%{query.strip()}%"
                sql += " AND (name LIKE ? OR sip_uri LIKE ? OR phone LIKE ? OR organization LIKE ?)"
                params.extend([q, q, q, q])
            sql += " ORDER BY favorite DESC, LOWER(name) ASC"
            rows = self.conn.execute(sql, params).fetchall()
            return [self._row_to_contact(r) for r in rows]

    def find_contact_by_uri(self, uri: str) -> Optional[Contact]:
        norm = normalize_sip_uri(uri)
        if not norm:
            return None
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM contacts WHERE LOWER(sip_uri) = LOWER(?) LIMIT 1",
                (norm,),
            ).fetchone()
            if row:
                return self._row_to_contact(row)
            # Fallback match by username portion
            user = extract_display_fallback(norm)
            if user:
                row = self.conn.execute(
                    "SELECT * FROM contacts WHERE LOWER(sip_uri) LIKE LOWER(?) OR phone = ? LIMIT 1",
                    (f"sip:{user}@%", user),
                ).fetchone()
                if row:
                    return self._row_to_contact(row)
            return None

    def resolve_name(self, uri: str, fallback: str = "") -> str:
        c = self.find_contact_by_uri(uri)
        if c and c.name:
            return c.name
        if fallback:
            return fallback
        return extract_display_fallback(uri)

    def save_contact(self, contact: Contact) -> Contact:
        contact.sip_uri = normalize_sip_uri(contact.sip_uri)
        with self._lock:
            cur = self.conn.cursor()
            if contact.id > 0:
                cur.execute(
                    """
                    UPDATE contacts SET name=?, sip_uri=?, phone=?, organization=?, notes=?, favorite=?
                    WHERE id=?
                    """,
                    (
                        contact.name.strip(),
                        contact.sip_uri,
                        contact.phone.strip(),
                        contact.organization.strip(),
                        contact.notes.strip(),
                        1 if contact.favorite else 0,
                        contact.id,
                    ),
                )
            else:
                if not contact.created_at:
                    contact.created_at = int(time.time())
                cur.execute(
                    """
                    INSERT INTO contacts(name, sip_uri, phone, organization, notes, favorite, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        contact.name.strip(),
                        contact.sip_uri,
                        contact.phone.strip(),
                        contact.organization.strip(),
                        contact.notes.strip(),
                        1 if contact.favorite else 0,
                        contact.created_at,
                    ),
                )
                contact.id = int(cur.lastrowid)
            self.conn.commit()
            return contact

    def delete_contact(self, contact_id: int) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
            self.conn.commit()

    @staticmethod
    def _row_to_contact(row: sqlite3.Row) -> Contact:
        return Contact(
            id=row["id"],
            name=row["name"],
            sip_uri=row["sip_uri"],
            phone=row["phone"],
            organization=row["organization"],
            notes=row["notes"],
            favorite=bool(row["favorite"]),
            created_at=row["created_at"],
        )

    # =========================================================================
    # Call History
    # =========================================================================
    def add_call_record(self, rec: CallRecord) -> CallRecord:
        rec.remote_uri = normalize_sip_uri(rec.remote_uri)
        with self._lock:
            if not rec.remote_name:
                rec.remote_name = self.resolve_name(rec.remote_uri)
            cur = self.conn.cursor()
            cur.execute(
                """
                INSERT INTO call_history(
                    account_id, direction, remote_uri, remote_name, started_at,
                    duration_sec, status, has_video, encryption, zrtp_verified, recording_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec.account_id,
                    rec.direction,
                    rec.remote_uri,
                    rec.remote_name,
                    rec.started_at,
                    rec.duration_sec,
                    rec.status,
                    1 if rec.has_video else 0,
                    rec.encryption,
                    1 if rec.zrtp_verified else 0,
                    rec.recording_path,
                ),
            )
            rec.id = int(cur.lastrowid)
            self.conn.commit()
            return rec

    def list_call_history(
        self,
        filter_mode: str = "all",
        query: str = "",
        limit: int = 200,
    ) -> List[CallRecord]:
        with self._lock:
            sql = "SELECT * FROM call_history WHERE 1=1"
            params: list = []
            if filter_mode == "missed":
                sql += " AND status = 'missed'"
            elif filter_mode == "incoming":
                sql += " AND direction = 'incoming'"
            elif filter_mode == "outgoing":
                sql += " AND direction = 'outgoing'"
            elif filter_mode == "video":
                sql += " AND has_video = 1"
            if query.strip():
                q = f"%{query.strip()}%"
                sql += " AND (remote_name LIKE ? OR remote_uri LIKE ?)"
                params.extend([q, q])
            sql += " ORDER BY started_at DESC LIMIT ?"
            params.append(limit)
            rows = self.conn.execute(sql, params).fetchall()
            return [
                CallRecord(
                    id=r["id"],
                    account_id=r["account_id"],
                    direction=r["direction"],
                    remote_uri=r["remote_uri"],
                    remote_name=self.resolve_name(r["remote_uri"], r["remote_name"]),
                    started_at=r["started_at"],
                    duration_sec=r["duration_sec"],
                    status=r["status"],
                    has_video=bool(r["has_video"]),
                    encryption=r["encryption"],
                    zrtp_verified=bool(r["zrtp_verified"]),
                    recording_path=r["recording_path"],
                )
                for r in rows
            ]

    def delete_call_record(self, record_id: int) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM call_history WHERE id = ?", (record_id,))
            self.conn.commit()

    def clear_call_history(self) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM call_history")
            self.conn.commit()

    # =========================================================================
    # SIP MESSAGE Chat History
    # =========================================================================
    def add_message(self, msg: ChatMessage) -> ChatMessage:
        msg.peer_uri = normalize_sip_uri(msg.peer_uri)
        with self._lock:
            if not msg.peer_name:
                msg.peer_name = self.resolve_name(msg.peer_uri)
            cur = self.conn.cursor()
            cur.execute(
                """
                INSERT INTO messages(
                    account_id, peer_uri, peer_name, direction, body,
                    timestamp, status, is_read, engine_msg_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg.account_id,
                    msg.peer_uri,
                    msg.peer_name,
                    msg.direction,
                    msg.body,
                    msg.timestamp,
                    msg.status,
                    1 if msg.is_read else 0,
                    msg.engine_msg_id,
                ),
            )
            msg.id = int(cur.lastrowid)
            self.conn.commit()
            return msg

    def update_message_status_by_engine_id(self, engine_msg_id: int, status: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE messages SET status = ? WHERE engine_msg_id = ?",
                (status, engine_msg_id),
            )
            self.conn.commit()

    def list_conversations(self, query: str = "") -> List[ConversationSummary]:
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT m.peer_uri,
                       m.peer_name,
                       m.body AS last_body,
                       m.timestamp AS last_timestamp,
                       m.account_id,
                       (SELECT COUNT(*) FROM messages u
                        WHERE u.account_id = m.account_id AND LOWER(u.peer_uri) = LOWER(m.peer_uri)
                          AND u.direction = 'in' AND u.is_read = 0) AS unread_count
                FROM messages m
                INNER JOIN (
                    SELECT MAX(id) AS max_id
                    FROM messages
                    GROUP BY account_id, LOWER(peer_uri)
                ) latest ON m.id = latest.max_id
                ORDER BY m.timestamp DESC
                """
            ).fetchall()

            result: List[ConversationSummary] = []
            q = query.strip().lower()
            for r in rows:
                name = self.resolve_name(r["peer_uri"], r["peer_name"])
                if q and q not in name.lower() and q not in r["peer_uri"].lower() and q not in r["last_body"].lower():
                    continue
                result.append(
                    ConversationSummary(
                        peer_uri=r["peer_uri"],
                        peer_name=name,
                        last_body=r["last_body"],
                        last_timestamp=r["last_timestamp"],
                        unread_count=r["unread_count"],
                        account_id=r["account_id"],
                    )
                )
            return result

    def get_messages(self, peer_uri: str, limit: int = 300, *, account_id: int = 0) -> List[ChatMessage]:
        norm = normalize_sip_uri(peer_uri)
        with self._lock:
            rows = self.conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM messages WHERE account_id = ? AND LOWER(peer_uri) = LOWER(?)
                    ORDER BY timestamp DESC, id DESC LIMIT ?
                ) ORDER BY timestamp ASC, id ASC
                """,
                (account_id, norm, limit),
            ).fetchall()
            return [
                ChatMessage(
                    id=r["id"],
                    account_id=r["account_id"],
                    peer_uri=r["peer_uri"],
                    peer_name=self.resolve_name(r["peer_uri"], r["peer_name"]),
                    direction=r["direction"],
                    body=r["body"],
                    timestamp=r["timestamp"],
                    status=r["status"],
                    is_read=bool(r["is_read"]),
                    engine_msg_id=r["engine_msg_id"],
                )
                for r in rows
            ]

    def mark_conversation_read(self, peer_uri: str, *, account_id: int = 0) -> None:
        norm = normalize_sip_uri(peer_uri)
        with self._lock:
            self.conn.execute(
                "UPDATE messages SET is_read = 1 WHERE account_id = ? AND LOWER(peer_uri) = LOWER(?) AND direction = 'in'",
                (account_id, norm),
            )
            self.conn.commit()

    def total_unread_messages(self) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) AS cnt FROM messages WHERE direction = 'in' AND is_read = 0"
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def delete_conversation(self, peer_uri: str, *, account_id: int = 0) -> None:
        norm = normalize_sip_uri(peer_uri)
        with self._lock:
            self.conn.execute(
                "DELETE FROM messages WHERE account_id = ? AND LOWER(peer_uri) = LOWER(?)",
                (account_id, norm),
            )
            self.conn.commit()
