package org.zphone.android.data

import android.annotation.SuppressLint
import android.content.Context
import android.provider.Settings
import android.util.Base64
import org.zphone.android.BuildConfig
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec

/**
 * Offline ECDSA P-256 (SHA256withECDSA) activation manager bound to Android Device ID.
 * Used when BuildConfig.CALL_LIMIT_SEC > 0 (special trial/demo builds).
 */
object LicenseManager {
    private const val SETTING_LICENSE_KEY = "license_activation_key"
    private const val KEY_PREFIX = "ZPH1-"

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

    fun isUnlocked(context: Context, db: ZPhoneDb): Boolean {
        if (!hasCallTimeLimit()) return true
        val savedKey = db.getSetting(SETTING_LICENSE_KEY, "")
        if (savedKey.isBlank()) return false
        return verifyKeyForDevice(getRawDeviceId(context), savedKey)
    }

    fun activate(context: Context, db: ZPhoneDb, rawLicenseKey: String): Boolean {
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

    fun verifyKeyForDevice(rawDeviceId: String, rawLicenseKey: String): Boolean {
        val pubB64 = BuildConfig.LICENSE_PUBLIC_KEY_B64
        if (pubB64.isBlank()) return false

        val cleaned = rawLicenseKey.trim().filterNot { it.isWhitespace() }
        if (!cleaned.startsWith(KEY_PREFIX)) return false

        val sigB64 = cleaned.removePrefix(KEY_PREFIX)
        if (sigB64.length < 40) return false

        return try {
            val sigDer = Base64.decode(
                sigB64,
                Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP
            )
            val pubBytes = Base64.decode(pubB64, Base64.DEFAULT)
            val pubKey = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(pubBytes))
            val payload = "ZPHONE-UNLOCK:${rawDeviceId.uppercase()}".toByteArray(Charsets.UTF_8)

            val verifier = Signature.getInstance("SHA256withECDSA")
            verifier.initVerify(pubKey)
            verifier.update(payload)
            verifier.verify(sigDer)
        } catch (_: Exception) {
            false
        }
    }
}
