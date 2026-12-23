package org.zphone.android.data

import android.annotation.SuppressLint
import android.content.Context
import android.provider.Settings
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import org.zphone.android.BuildConfig
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Offline ECDSA P-256 (SHA256withECDSA) activation manager bound to Android Device ID,
 * supporting both perpetual (ZPH1-) and time-limited (ZPH2-YYYYMMDD-) keys,
 * with optional GitHub SHA-256 revocation list sync.
 */
object LicenseManager {
    private const val SETTING_LICENSE_KEY = "license_activation_key"
    private const val SETTING_REVOKED_HASHES = "license_revoked_hashes"
    private const val KEY_PREFIX = "ZPH1-"
    private const val KEY_PREFIX_V2 = "ZPH2-"
    private const val REVOCATION_URL =
        "https://raw.githubusercontent.com/liberioroberto0-stack/zphone/main/revoked_devices.json"

    @SuppressLint("HardwareIds")
    fun getRawDeviceId(context: Context): String {
        val raw = Settings.Secure.getString(context.contentResolver, Settings.Secure.ANDROID_ID)
            ?: "UNKNOWN00000000"
        return raw.trim().uppercase().filter { it.isLetterOrDigit() }
    }

    fun getFormattedDeviceId(context: Context): String {
        val raw = getRawDeviceId(context)
        return raw.chunked(4).joinToString("-")
    }

    fun hasCallTimeLimit(): Boolean = BuildConfig.CALL_LIMIT_SEC > 0

    fun getCallLimitSeconds(): Int = BuildConfig.CALL_LIMIT_SEC

    fun getDeviceIdSha256(context: Context): String {
        val raw = getRawDeviceId(context)
        val digest = MessageDigest.getInstance("SHA-256").digest(raw.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) }
    }

    fun isRevoked(context: Context, db: ZPhoneDb): Boolean {
        return try {
            val rawJson = db.getSetting(SETTING_REVOKED_HASHES, "[]")
            val arr = JSONArray(rawJson.ifBlank { "[]" })
            val myHash = getDeviceIdSha256(context)
            for (i in 0 until arr.length()) {
                if (arr.optString(i, "").trim().lowercase() == myHash) {
                    return true
                }
            }
            false
        } catch (_: Exception) {
            false
        }
    }

    fun refreshRevocationList(context: Context, db: ZPhoneDb): Boolean {
        return try {
            val conn = (URL(REVOCATION_URL).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 6000
                setRequestProperty("User-Agent", "ZPhone-Android-LicenseCheck")
            }
            if (conn.responseCode != 200) {
                conn.disconnect()
                return false
            }
            val body = conn.inputStream.bufferedReader().use { it.readText() }
            conn.disconnect()
            val json = JSONObject(body)
            val arr = json.optJSONArray("revoked_sha256") ?: return false
            val cleaned = JSONArray()
            for (i in 0 until arr.length()) {
                val h = arr.optString(i, "").trim().lowercase()
                if (h.length == 64) cleaned.put(h)
            }
            db.setSetting(SETTING_REVOKED_HASHES, cleaned.toString())
            true
        } catch (_: Exception) {
            false
        }
    }

    fun isUnlocked(context: Context, db: ZPhoneDb): Boolean {
        if (!hasCallTimeLimit()) return true
        if (isRevoked(context, db)) return false
        val savedKey = db.getSetting(SETTING_LICENSE_KEY, "")
        if (savedKey.isBlank()) return false
        return verifyKeyForDevice(getRawDeviceId(context), savedKey)
    }

    fun activate(context: Context, db: ZPhoneDb, rawLicenseKey: String): Boolean {
        if (isRevoked(context, db)) return false
        val cleaned = rawLicenseKey.trim().filterNot { it.isWhitespace() }
        if (!verifyKeyForDevice(getRawDeviceId(context), cleaned)) {
            return false
        }
        db.setSetting(SETTING_LICENSE_KEY, cleaned)
        return true
    }

    fun clearActivation(db: ZPhoneDb) {
        db.setSetting(SETTING_LICENSE_KEY, "")
    }

    fun formatKeyExpiry(rawLicenseKey: String): String {
        val cleaned = rawLicenseKey.trim().filterNot { it.isWhitespace() }
        if (!cleaned.startsWith(KEY_PREFIX_V2)) return ""
        val parts = cleaned.split("-", limit = 3)
        if (parts.size != 3 || parts[1].length != 8 || !parts[1].all { it.isDigit() }) return ""
        val y = parts[1].substring(0, 4)
        val m = parts[1].substring(4, 6)
        val d = parts[1].substring(6, 8)
        return "$d.$m.$y"
    }

    fun getExpiryLabel(db: ZPhoneDb): String {
        return formatKeyExpiry(db.getSetting(SETTING_LICENSE_KEY, ""))
    }

    fun isKeyExpiredForDevice(rawDeviceId: String, rawLicenseKey: String): Boolean {
        val cleaned = rawLicenseKey.trim().filterNot { it.isWhitespace() }
        if (!cleaned.startsWith(KEY_PREFIX_V2)) return false
        val parts = cleaned.split("-", limit = 3)
        if (parts.size != 3 || parts[1].length != 8 || !parts[1].all { it.isDigit() }) return false
        val todayStr = SimpleDateFormat("yyyyMMdd", Locale.US).format(Date())
        if (todayStr <= parts[1]) return false
        return verifyKeyForDevice(rawDeviceId, cleaned, checkExpiry = false)
    }

    fun isExpired(context: Context, db: ZPhoneDb): Boolean {
        if (!hasCallTimeLimit()) return false
        val savedKey = db.getSetting(SETTING_LICENSE_KEY, "")
        if (savedKey.isBlank()) return false
        return isKeyExpiredForDevice(getRawDeviceId(context), savedKey)
    }

    fun verifyKeyForDevice(rawDeviceId: String, rawLicenseKey: String, checkExpiry: Boolean = true): Boolean {
        val pubB64 = BuildConfig.LICENSE_PUBLIC_KEY_B64
        if (pubB64.isBlank()) return false

        val cleaned = rawLicenseKey.trim().filterNot { it.isWhitespace() }
        val sigB64: String
        val payloadStr: String
        if (cleaned.startsWith(KEY_PREFIX)) {
            sigB64 = cleaned.removePrefix(KEY_PREFIX)
            payloadStr = "ZPHONE-UNLOCK:${rawDeviceId.uppercase()}"
        } else if (cleaned.startsWith(KEY_PREFIX_V2)) {
            val parts = cleaned.split("-", limit = 3)
            if (parts.size != 3 || parts[1].length != 8 || !parts[1].all { it.isDigit() }) return false
            val expStr = parts[1]
            sigB64 = parts[2]
            if (checkExpiry) {
                val todayStr = SimpleDateFormat("yyyyMMdd", Locale.US).format(Date())
                if (todayStr > expStr) return false
            }
            payloadStr = "ZPHONE-UNLOCK:${rawDeviceId.uppercase()}:$expStr"
        } else {
            return false
        }

        if (sigB64.length < 40) return false

        return try {
            val sigDer = Base64.decode(
                sigB64,
                Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP
            )
            val pubBytes = Base64.decode(pubB64, Base64.DEFAULT)
            val pubKey = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(pubBytes))
            val payload = payloadStr.toByteArray(Charsets.UTF_8)

            val verifier = Signature.getInstance("SHA256withECDSA")
            verifier.initVerify(pubKey)
            verifier.update(payload)
            verifier.verify(sigDer)
        } catch (_: Exception) {
            false
        }
    }
}
