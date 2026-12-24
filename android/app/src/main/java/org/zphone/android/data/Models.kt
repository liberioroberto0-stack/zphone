package org.zphone.android.data

data class SipAccount(
    val id: Long = 0L,
    val displayName: String = "",
    val username: String = "",
    val authUser: String = "",
    val password: String = "",
    val domain: String = "",
    val port: Int = 0, // 0 = DNS SRV (fallback 5060/5061)
    val transport: Int = 2, // 0=UDP, 1=TCP, 2=TLS
    val outboundProxy: String = "",
    val stunServer: String = "",
    val iceEnabled: Boolean = true,
    val encryption: Int = 2, // 0=None, 1=SRTP, 2=ZRTP, 3=DTLS
    val mandatoryEncryption: Boolean = false,
    val enabled: Boolean = true,
    val isDefault: Boolean = false,
    val expires: Int = 3600,
    val regState: String = "none",
    val regMessage: String = ""
) {
    val aor: String
        get() = if (username.isNotBlank() && domain.isNotBlank()) "sip:$username@$domain" else username.ifBlank { domain }

    val transportLabel: String
        get() = when (transport) {
            0 -> "UDP"
            1 -> "TCP"
            else -> "TLS"
        }
}

data class Contact(
    val id: Long = 0L,
    val name: String,
    val sipUri: String,
    val phone: String = "",
    val favorite: Boolean = false
)

data class CallRecord(
    val id: Long = 0L,
    val direction: String, // "incoming" | "outgoing"
    val remoteUri: String,
    val remoteName: String,
    val startedAt: Long,
    val durationSec: Int = 0,
    val status: String = "answered", // "answered" | "missed" | "declined" | "failed"
    val hasVideo: Boolean = false,
    val encryption: String = "None",
    val zrtpVerified: Boolean = false
)

data class ChatMsg(
    val id: Long = 0L,
    val peerUri: String,
    val peerName: String,
    val direction: String, // "in" | "out"
    val body: String,
    val timestamp: Long,
    val status: String = "received",
    val isRead: Boolean = false,
    val accountId: Long = 0L
)

data class ConversationItem(
    val peerUri: String,
    val peerName: String,
    val lastBody: String,
    val lastTimestamp: Long,
    val unreadCount: Int,
    val accountId: Long
)

data class ConversationAddress(val peerUri: String, val accountId: Long)

data class CodecItem(
    val mime: String,
    val clockRate: Int,
    val channels: Int,
    val enabled: Boolean,
    val isVideo: Boolean
) {
    val key: String
        get() = "${if (isVideo) "video" else "audio"}:${mime.lowercase()}:$clockRate:$channels"
}

data class ActiveCallUi(
    val callId: String,
    val remoteUri: String,
    val remoteName: String,
    val direction: String,
    val state: String,
    val hasVideo: Boolean = false,
    val remoteVideo: Boolean = false,
    val isPaused: Boolean = false,
    val isMuted: Boolean = false,
    val isSpeaker: Boolean = false,
    val cameraEnabled: Boolean = true,
    val encryptionMode: String = "None",
    val encrypted: Boolean = false,
    val sasToken: String = "",
    val sasVerified: Boolean = false,
    val durationSec: Int = 0
)

data class CallStatsUi(
    val audioCodec: String = "—",
    val audioFmtp: String = "",
    val videoCodec: String = "—",
    val durationSec: Int = 0,
    val rttMs: Float = 0f,
    val rxLossPct: Float = 0f,
    val txLossPct: Float = 0f,
    val jitterMs: Float = 0f,
    val jitterBufMs: Float = 0f,
    val audioDownKbps: Float = 0f,
    val audioUpKbps: Float = 0f,
    val videoDownKbps: Float = 0f,
    val videoUpKbps: Float = 0f,
    val iceState: String = "—",
    val encryption: String = "None",
    val zrtpCipher: String = "",
    val zrtpKeyAgreement: String = "",
    val zrtpPostQuantum: Boolean = false
)

fun normalizeSipUri(raw: String, defaultDomain: String = ""): String {
    var s = raw.trim()
    if (s.isEmpty()) return ""
    val lt = s.indexOf('<')
    val gt = s.indexOf('>')
    if (lt >= 0 && gt > lt) {
        s = s.substring(lt + 1, gt).trim()
    }
    s = s.substringBefore(';').trim()
    s = when {
        s.startsWith("sips:", ignoreCase = true) -> "sip:" + s.substring(5)
        s.startsWith("sip:", ignoreCase = true) -> "sip:" + s.substring(4)
        s.contains("@") -> "sip:$s"
        isIpOrHostPort(s) -> "sip:$s"
        defaultDomain.isNotBlank() -> "sip:$s@$defaultDomain"
        else -> "sip:$s"
    }
    return s
}

fun normalizeSipTarget(raw: String, defaultDomain: String = ""): String {
    val value = raw.trim().substringAfter('<').substringBefore('>').trim()
    return if (value.startsWith("sip:", true) || value.startsWith("sips:", true)) {
        value.substringBefore(':').lowercase() + ":" + value.substringAfter(':')
    } else {
        normalizeSipUri(value, defaultDomain)
    }
}

private val IP_OR_HOST_PORT_REGEX = Regex("""^(\d{1,3}\.){3}\d{1,3}(:\d+)?$""")

fun isIpOrHostPort(raw: String): Boolean {
    return IP_OR_HOST_PORT_REGEX.matches(raw.trim())
}

fun extractDisplayFallback(uri: String): String {
    val clean = uri.removePrefix("sip:").removePrefix("sips:").substringBefore(';')
    return if (clean.contains("@")) clean.substringBefore("@") else clean.ifBlank { "Unknown" }
}

fun formatDuration(sec: Int): String {
    val s = sec.coerceAtLeast(0)
    val h = s / 3600
    val m = (s % 3600) / 60
    val r = s % 60
    return if (h > 0) "%02d:%02d:%02d".format(h, m, r) else "%02d:%02d".format(m, r)
}
