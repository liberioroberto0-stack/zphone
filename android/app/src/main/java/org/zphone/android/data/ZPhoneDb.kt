package org.zphone.android.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

class ZPhoneDb(context: Context) : SQLiteOpenHelper(context, "zphone.db", null, 2) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                display_name TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL,
                auth_user TEXT NOT NULL DEFAULT '',
                password TEXT NOT NULL DEFAULT '',
                domain TEXT NOT NULL,
                port INTEGER NOT NULL DEFAULT 0,
                transport INTEGER NOT NULL DEFAULT 2,
                outbound_proxy TEXT NOT NULL DEFAULT '',
                stun_server TEXT NOT NULL DEFAULT '',
                ice_enabled INTEGER NOT NULL DEFAULT 1,
                encryption INTEGER NOT NULL DEFAULT 2,
                mandatory_encryption INTEGER NOT NULL DEFAULT 0,
                enabled INTEGER NOT NULL DEFAULT 1,
                is_default INTEGER NOT NULL DEFAULT 0,
                expires INTEGER NOT NULL DEFAULT 3600
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                sip_uri TEXT NOT NULL,
                phone TEXT NOT NULL DEFAULT '',
                favorite INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE call_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                direction TEXT NOT NULL,
                remote_uri TEXT NOT NULL,
                remote_name TEXT NOT NULL DEFAULT '',
                started_at INTEGER NOT NULL,
                duration_sec INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'answered',
                has_video INTEGER NOT NULL DEFAULT 0,
                encryption TEXT NOT NULL DEFAULT 'None',
                zrtp_verified INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent()
        )
        db.execSQL(
            """
            CREATE TABLE messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id INTEGER NOT NULL DEFAULT 0,
                peer_uri TEXT NOT NULL,
                peer_name TEXT NOT NULL DEFAULT '',
                direction TEXT NOT NULL,
                body TEXT NOT NULL,
                timestamp INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'received',
                is_read INTEGER NOT NULL DEFAULT 0
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX idx_messages_account_peer ON messages(account_id, LOWER(peer_uri), timestamp)")
        db.execSQL(
            """
            CREATE TABLE settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """.trimIndent()
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            db.execSQL("ALTER TABLE messages ADD COLUMN account_id INTEGER NOT NULL DEFAULT 0")
            db.execSQL("CREATE INDEX idx_messages_account_peer ON messages(account_id, LOWER(peer_uri), timestamp)")
        }
    }

    // Settings
    fun getSetting(key: String, defaultValue: String = ""): String {
        readableDatabase.rawQuery("SELECT value FROM settings WHERE key = ?", arrayOf(key)).use { c ->
            return if (c.moveToFirst()) c.getString(0) else defaultValue
        }
    }

    fun setSetting(key: String, value: String) {
        val cv = ContentValues().apply {
            put("key", key)
            put("value", value)
        }
        writableDatabase.insertWithOnConflict("settings", null, cv, SQLiteDatabase.CONFLICT_REPLACE)
    }

    // Accounts
    fun listAccounts(): List<SipAccount> {
        val out = mutableListOf<SipAccount>()
        readableDatabase.rawQuery("SELECT * FROM accounts ORDER BY is_default DESC, id ASC", null).use { c ->
            while (c.moveToNext()) {
                out.add(
                    SipAccount(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        displayName = c.getString(c.getColumnIndexOrThrow("display_name")),
                        username = c.getString(c.getColumnIndexOrThrow("username")),
                        authUser = c.getString(c.getColumnIndexOrThrow("auth_user")),
                        password = c.getString(c.getColumnIndexOrThrow("password")),
                        domain = c.getString(c.getColumnIndexOrThrow("domain")),
                        port = c.getInt(c.getColumnIndexOrThrow("port")),
                        transport = c.getInt(c.getColumnIndexOrThrow("transport")),
                        outboundProxy = c.getString(c.getColumnIndexOrThrow("outbound_proxy")),
                        stunServer = c.getString(c.getColumnIndexOrThrow("stun_server")),
                        iceEnabled = c.getInt(c.getColumnIndexOrThrow("ice_enabled")) != 0,
                        encryption = c.getInt(c.getColumnIndexOrThrow("encryption")),
                        mandatoryEncryption = c.getInt(c.getColumnIndexOrThrow("mandatory_encryption")) != 0,
                        enabled = c.getInt(c.getColumnIndexOrThrow("enabled")) != 0,
                        isDefault = c.getInt(c.getColumnIndexOrThrow("is_default")) != 0,
                        expires = c.getInt(c.getColumnIndexOrThrow("expires"))
                    )
                )
            }
        }
        return out
    }

    fun saveAccount(acc: SipAccount): SipAccount {
        val db = writableDatabase
        val existing = listAccounts()
        val makeDefault = acc.isDefault || existing.isEmpty()
        if (makeDefault) {
            db.execSQL("UPDATE accounts SET is_default = 0")
        }
        val cv = ContentValues().apply {
            put("display_name", acc.displayName)
            put("username", acc.username)
            put("auth_user", acc.authUser)
            put("password", acc.password)
            put("domain", acc.domain)
            put("port", acc.port)
            put("transport", acc.transport)
            put("outbound_proxy", acc.outboundProxy)
            put("stun_server", acc.stunServer)
            put("ice_enabled", if (acc.iceEnabled) 1 else 0)
            put("encryption", acc.encryption)
            put("mandatory_encryption", if (acc.mandatoryEncryption) 1 else 0)
            put("enabled", if (acc.enabled) 1 else 0)
            put("is_default", if (makeDefault) 1 else 0)
            put("expires", acc.expires)
        }
        return if (acc.id > 0L) {
            db.update("accounts", cv, "id = ?", arrayOf(acc.id.toString()))
            acc.copy(isDefault = makeDefault)
        } else {
            val id = db.insert("accounts", null, cv)
            acc.copy(id = id, isDefault = makeDefault)
        }
    }

    fun deleteAccount(id: Long) {
        writableDatabase.delete("accounts", "id = ?", arrayOf(id.toString()))
    }

    // Contacts
    fun listContacts(query: String = ""): List<Contact> {
        val out = mutableListOf<Contact>()
        val sql = if (query.isBlank()) {
            "SELECT * FROM contacts ORDER BY favorite DESC, LOWER(name) ASC"
        } else {
            "SELECT * FROM contacts WHERE name LIKE ? OR sip_uri LIKE ? OR phone LIKE ? ORDER BY favorite DESC, LOWER(name) ASC"
        }
        val args = if (query.isBlank()) null else arrayOf("%$query%", "%$query%", "%$query%")
        readableDatabase.rawQuery(sql, args).use { c ->
            while (c.moveToNext()) {
                out.add(
                    Contact(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        name = c.getString(c.getColumnIndexOrThrow("name")),
                        sipUri = c.getString(c.getColumnIndexOrThrow("sip_uri")),
                        phone = c.getString(c.getColumnIndexOrThrow("phone")),
                        favorite = c.getInt(c.getColumnIndexOrThrow("favorite")) != 0
                    )
                )
            }
        }
        return out
    }

    fun resolveName(uri: String, fallback: String = ""): String {
        val norm = normalizeSipUri(uri)
        readableDatabase.rawQuery(
            "SELECT name FROM contacts WHERE LOWER(sip_uri) = LOWER(?) LIMIT 1",
            arrayOf(norm)
        ).use { c ->
            if (c.moveToFirst()) return c.getString(0)
        }
        return fallback.ifBlank { extractDisplayFallback(norm) }
    }

    fun saveContact(contact: Contact): Contact {
        val cv = ContentValues().apply {
            put("name", contact.name.trim())
            put("sip_uri", normalizeSipUri(contact.sipUri))
            put("phone", contact.phone.trim())
            put("favorite", if (contact.favorite) 1 else 0)
        }
        return if (contact.id > 0L) {
            writableDatabase.update("contacts", cv, "id = ?", arrayOf(contact.id.toString()))
            contact
        } else {
            val id = writableDatabase.insert("contacts", null, cv)
            contact.copy(id = id)
        }
    }

    fun deleteContact(id: Long) {
        writableDatabase.delete("contacts", "id = ?", arrayOf(id.toString()))
    }

    // Call history
    fun addCallRecord(rec: CallRecord) {
        val cv = ContentValues().apply {
            put("direction", rec.direction)
            put("remote_uri", normalizeSipUri(rec.remoteUri))
            put("remote_name", rec.remoteName.ifBlank { resolveName(rec.remoteUri) })
            put("started_at", rec.startedAt)
            put("duration_sec", rec.durationSec)
            put("status", rec.status)
            put("has_video", if (rec.hasVideo) 1 else 0)
            put("encryption", rec.encryption)
            put("zrtp_verified", if (rec.zrtpVerified) 1 else 0)
        }
        writableDatabase.insert("call_history", null, cv)
    }

    fun listCallHistory(limit: Int = 150): List<CallRecord> {
        val out = mutableListOf<CallRecord>()
        readableDatabase.rawQuery(
            "SELECT * FROM call_history ORDER BY started_at DESC LIMIT ?",
            arrayOf(limit.toString())
        ).use { c ->
            while (c.moveToNext()) {
                val uri = c.getString(c.getColumnIndexOrThrow("remote_uri"))
                out.add(
                    CallRecord(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        direction = c.getString(c.getColumnIndexOrThrow("direction")),
                        remoteUri = uri,
                        remoteName = resolveName(uri, c.getString(c.getColumnIndexOrThrow("remote_name"))),
                        startedAt = c.getLong(c.getColumnIndexOrThrow("started_at")),
                        durationSec = c.getInt(c.getColumnIndexOrThrow("duration_sec")),
                        status = c.getString(c.getColumnIndexOrThrow("status")),
                        hasVideo = c.getInt(c.getColumnIndexOrThrow("has_video")) != 0,
                        encryption = c.getString(c.getColumnIndexOrThrow("encryption")),
                        zrtpVerified = c.getInt(c.getColumnIndexOrThrow("zrtp_verified")) != 0
                    )
                )
            }
        }
        return out
    }

    fun clearCallHistory() {
        writableDatabase.delete("call_history", null, null)
    }

    // SIP MESSAGE
    fun addMessage(msg: ChatMsg): ChatMsg {
        val norm = normalizeSipUri(msg.peerUri)
        val cv = ContentValues().apply {
            put("account_id", msg.accountId)
            put("peer_uri", norm)
            put("peer_name", msg.peerName.ifBlank { resolveName(norm) })
            put("direction", msg.direction)
            put("body", msg.body)
            put("timestamp", msg.timestamp)
            put("status", msg.status)
            put("is_read", if (msg.isRead) 1 else 0)
        }
        val id = writableDatabase.insert("messages", null, cv)
        return msg.copy(id = id, peerUri = norm)
    }

    fun listConversations(): List<ConversationItem> {
        val out = mutableListOf<ConversationItem>()
        val sql = """
            SELECT m.peer_uri, m.peer_name, m.body, m.timestamp, m.account_id,
                   (SELECT COUNT(*) FROM messages u
                    WHERE u.account_id = m.account_id AND LOWER(u.peer_uri) = LOWER(m.peer_uri)
                    AND u.direction = 'in' AND u.is_read = 0) AS unread
            FROM messages m
            INNER JOIN (SELECT MAX(id) AS max_id FROM messages GROUP BY account_id, LOWER(peer_uri)) latest
              ON m.id = latest.max_id
            ORDER BY m.timestamp DESC
        """.trimIndent()
        readableDatabase.rawQuery(sql, null).use { c ->
            while (c.moveToNext()) {
                val uri = c.getString(0)
                out.add(
                    ConversationItem(
                        peerUri = uri,
                        peerName = resolveName(uri, c.getString(1)),
                        lastBody = c.getString(2),
                        lastTimestamp = c.getLong(3),
                        accountId = c.getLong(4),
                        unreadCount = c.getInt(5)
                    )
                )
            }
        }
        return out
    }

    fun getMessages(peerUri: String, accountId: Long): List<ChatMsg> {
        val norm = normalizeSipUri(peerUri)
        val out = mutableListOf<ChatMsg>()
        readableDatabase.rawQuery(
            "SELECT * FROM messages WHERE account_id = ? AND LOWER(peer_uri) = LOWER(?) ORDER BY timestamp ASC, id ASC",
            arrayOf(accountId.toString(), norm)
        ).use { c ->
            while (c.moveToNext()) {
                out.add(
                    ChatMsg(
                        id = c.getLong(c.getColumnIndexOrThrow("id")),
                        peerUri = c.getString(c.getColumnIndexOrThrow("peer_uri")),
                        peerName = c.getString(c.getColumnIndexOrThrow("peer_name")),
                        direction = c.getString(c.getColumnIndexOrThrow("direction")),
                        body = c.getString(c.getColumnIndexOrThrow("body")),
                        timestamp = c.getLong(c.getColumnIndexOrThrow("timestamp")),
                        status = c.getString(c.getColumnIndexOrThrow("status")),
                        isRead = c.getInt(c.getColumnIndexOrThrow("is_read")) != 0,
                        accountId = c.getLong(c.getColumnIndexOrThrow("account_id"))
                    )
                )
            }
        }
        return out
    }

    fun markConversationRead(peerUri: String, accountId: Long) {
        val norm = normalizeSipUri(peerUri)
        val cv = ContentValues().apply { put("is_read", 1) }
        writableDatabase.update(
            "messages", cv, "account_id = ? AND LOWER(peer_uri) = LOWER(?) AND direction = 'in'",
            arrayOf(accountId.toString(), norm)
        )
    }

    fun totalUnread(): Int {
        readableDatabase.rawQuery(
            "SELECT COUNT(*) FROM messages WHERE direction = 'in' AND is_read = 0",
            null
        ).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }
}
