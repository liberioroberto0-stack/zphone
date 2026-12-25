package org.zphone.android.sip

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceCallback
import android.media.AudioDeviceInfo
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.system.Os
import android.view.TextureView
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONObject
import org.linphone.core.Account
import org.linphone.core.Address
import org.linphone.core.AudioDevice
import org.linphone.core.Call
import org.linphone.core.CallParams
import org.linphone.core.ChatMessage
import org.linphone.core.ChatRoom
import org.linphone.core.Core
import org.linphone.core.CoreListenerStub
import org.linphone.core.Factory
import org.linphone.core.MediaDirection
import org.linphone.core.MediaEncryption
import org.linphone.core.Reason
import org.linphone.core.RegistrationState
import org.linphone.core.TransportType
import org.zphone.android.BuildConfig
import org.zphone.android.data.ActiveCallUi
import org.zphone.android.data.CallRecord
import org.zphone.android.data.CallStatsUi
import org.zphone.android.data.ChatMsg
import org.zphone.android.data.CodecItem
import org.zphone.android.data.Contact
import org.zphone.android.data.ConversationAddress
import org.zphone.android.data.ConversationItem
import org.zphone.android.data.I18n
import org.zphone.android.data.LicenseManager
import org.zphone.android.data.SipAccount
import org.zphone.android.data.ZPhoneDb
import org.zphone.android.data.extractDisplayFallback
import org.zphone.android.data.normalizeSipUri
import org.zphone.android.data.normalizeSipTarget
import java.io.File
import java.net.Inet4Address
import java.net.NetworkInterface

class SipCoreManager(private val appContext: Context) {

    val db = ZPhoneDb(appContext)
    init {
        I18n.load(db)
    }
    private var core: Core? = null
    private val accountMap = mutableMapOf<Long, Account>()
    private val regStatusMap = mutableMapOf<Long, Pair<String, String>>()
    private val callLoggedSet = mutableSetOf<String>()
    private val callConnectedAt = mutableMapOf<String, Long>()

    private val _accounts = MutableStateFlow<List<SipAccount>>(emptyList())
    val accounts: StateFlow<List<SipAccount>> = _accounts.asStateFlow()

    private val _activeCall = MutableStateFlow<ActiveCallUi?>(null)
    val activeCall: StateFlow<ActiveCallUi?> = _activeCall.asStateFlow()

    private val _incomingCall = MutableStateFlow<ActiveCallUi?>(null)
    val incomingCall: StateFlow<ActiveCallUi?> = _incomingCall.asStateFlow()

    private val _conversations = MutableStateFlow<List<ConversationItem>>(emptyList())
    val conversations: StateFlow<List<ConversationItem>> = _conversations.asStateFlow()

    private val _history = MutableStateFlow<List<CallRecord>>(emptyList())
    val history: StateFlow<List<CallRecord>> = _history.asStateFlow()

    private val _contacts = MutableStateFlow<List<Contact>>(emptyList())
    val contacts: StateFlow<List<Contact>> = _contacts.asStateFlow()

    private val _unreadCount = MutableStateFlow(0)
    val unreadCount: StateFlow<Int> = _unreadCount.asStateFlow()

    private val _localDirectUri = MutableStateFlow("sip:0.0.0.0:5060")
    val localDirectUri: StateFlow<String> = _localDirectUri.asStateFlow()

    private val _lastCallStatus = MutableStateFlow("")
    val lastCallStatus: StateFlow<String> = _lastCallStatus.asStateFlow()

    private val _remainingCallLimitSec = MutableStateFlow<Int?>(null)
    val remainingCallLimitSec: StateFlow<Int?> = _remainingCallLimitSec.asStateFlow()

    private val _licenseUnlocked = MutableStateFlow(LicenseManager.isUnlocked(appContext, db))
    val licenseUnlocked: StateFlow<Boolean> = _licenseUnlocked.asStateFlow()

    private val mainHandler = Handler(Looper.getMainLooper())
    private var limitTimerRunnable: Runnable? = null
    private var limitedCallId: String? = null
    private var rtcpAdaptiveRunnable: Runnable? = null
    private val liveRtcpFile: File by lazy { File(appContext.filesDir, "zphone_live_rtcp.txt") }
    private var lastLiveRtcpPair: Pair<Int, Int> = -1 to -1

    private fun writeLiveRtcp(loss: Int, dredDur10: Int, force: Boolean = false) {
        val pair = loss to dredDur10
        if (!force && pair == lastLiveRtcpPair) return
        lastLiveRtcpPair = pair
        try {
            val tmp = File(appContext.filesDir, "zphone_live_rtcp.tmp")
            tmp.writeText("$loss $dredDur10\n")
            if (!tmp.renameTo(liveRtcpFile)) {
                liveRtcpFile.writeText("$loss $dredDur10\n")
                tmp.delete()
            }
        } catch (_: Exception) {
        }
    }

    private fun startRtcpAdaptiveLoop(call: Call) {
        stopRtcpAdaptiveLoop()
        if (!getOpusAutoLoss() && !getOpusDynamicDred()) return
        val tick = object : Runnable {
            override fun run() {
                val cur = core?.currentCall ?: core?.calls?.firstOrNull()
                if (cur == null || (cur.state != Call.State.StreamsRunning && cur.state != Call.State.Connected)) {
                    stopRtcpAdaptiveLoop()
                    return
                }
                val txLoss = try {
                    cur.audioStats?.senderLossRate ?: -1f
                } catch (_: Exception) {
                    -1f
                }
                if (txLoss >= 0f) {
                    val targetLoss = if (getOpusAutoLoss()) {
                        (txLoss.toInt() + if (txLoss > 0.5f) 3 else 0).coerceIn(0, 100)
                    } else {
                        -1
                    }
                    val targetDur10 = if (BuildConfig.OPUS_DRED_SUPPORTED && getOpusDred() && getOpusDynamicDred()) {
                        when {
                            txLoss < 1f -> 10
                            txLoss < 5f -> 20
                            txLoss < 15f -> 40
                            txLoss < 30f -> 60
                            else -> 100
                        }
                    } else {
                        -1
                    }
                    writeLiveRtcp(targetLoss, targetDur10)
                }
                mainHandler.postDelayed(this, 2000L)
            }
        }
        rtcpAdaptiveRunnable = tick
        mainHandler.postDelayed(tick, 1500L)
    }

    private fun stopRtcpAdaptiveLoop() {
        rtcpAdaptiveRunnable?.let { mainHandler.removeCallbacks(it) }
        rtcpAdaptiveRunnable = null
        writeLiveRtcp(-1, -1, force = true)
    }

    private val audioManager: AudioManager by lazy {
        appContext.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    }
    private val powerManager: PowerManager by lazy {
        appContext.getSystemService(Context.POWER_SERVICE) as PowerManager
    }
    private val connectivityManager: ConnectivityManager by lazy {
        appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    }
    private var audioFocusRequest: AudioFocusRequest? = null
    private var audioFocusForComm: Boolean = false
    private var speakerRequested: Boolean = false
    private var partialWakeLock: PowerManager.WakeLock? = null
    private var proximityWakeLock: PowerManager.WakeLock? = null
    private var networkCallbackRegistered: Boolean = false
    private var audioDeviceCallbackRegistered: Boolean = false

    private val audioDeviceCallback = object : AudioDeviceCallback() {
        override fun onAudioDevicesAdded(addedDevices: Array<out AudioDeviceInfo>?) {
            reRouteActiveCallOnDeviceChange()
        }

        override fun onAudioDevicesRemoved(removedDevices: Array<out AudioDeviceInfo>?) {
            reRouteActiveCallOnDeviceChange()
        }
    }

    private val networkCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            mainHandler.post {
                refreshLocalDirectUri()
                refreshRegisters()
                notifyServiceStatus()
            }
        }

        override fun onLost(network: Network) {
            mainHandler.post {
                refreshLocalDirectUri()
                notifyServiceStatus()
            }
        }
    }

    private fun reRouteActiveCallOnDeviceChange() {
        mainHandler.post {
            val c = core ?: return@post
            val call = c.currentCall ?: c.calls.firstOrNull() ?: return@post
            if (call.state == Call.State.StreamsRunning || call.state == Call.State.Connected) {
                routeAudioForCall(call, speakerRequested)
                _activeCall.value = buildCallUi(call, call.state)
            }
        }
    }

    private fun updateCallWakeLocks(active: Boolean, useProximity: Boolean) {
        try {
            if (active) {
                if (partialWakeLock == null) {
                    partialWakeLock = powerManager.newWakeLock(
                        PowerManager.PARTIAL_WAKE_LOCK,
                        "ZPhone:ActiveCallWakeLock"
                    ).apply { setReferenceCounted(false) }
                }
                if (partialWakeLock?.isHeld == false) {
                    partialWakeLock?.acquire(4 * 60 * 60 * 1000L)
                }
            } else {
                if (partialWakeLock?.isHeld == true) {
                    partialWakeLock?.release()
                }
            }
        } catch (_: Exception) {
        }

        try {
            if (active && useProximity) {
                if (proximityWakeLock == null &&
                    powerManager.isWakeLockLevelSupported(PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK)
                ) {
                    proximityWakeLock = powerManager.newWakeLock(
                        PowerManager.PROXIMITY_SCREEN_OFF_WAKE_LOCK,
                        "ZPhone:ProximityWakeLock"
                    ).apply { setReferenceCounted(false) }
                }
                if (proximityWakeLock?.isHeld == false) {
                    proximityWakeLock?.acquire(4 * 60 * 60 * 1000L)
                }
            } else {
                if (proximityWakeLock?.isHeld == true) {
                    proximityWakeLock?.release(PowerManager.RELEASE_FLAG_WAIT_FOR_NO_PROXIMITY)
                }
            }
        } catch (_: Exception) {
        }
    }

    private fun acquireCallAudioFocus(forCommunication: Boolean) {
        try {
            if (audioFocusRequest != null && audioFocusForComm != forCommunication) {
                audioFocusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
                audioFocusRequest = null
            }
            if (audioFocusRequest == null) {
                val attrs = AudioAttributes.Builder()
                    .setUsage(
                        if (forCommunication) AudioAttributes.USAGE_VOICE_COMMUNICATION
                        else AudioAttributes.USAGE_NOTIFICATION_RINGTONE
                    )
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build()
                val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
                    .setAudioAttributes(attrs)
                    .setAcceptsDelayedFocusGain(false)
                    .setWillPauseWhenDucked(true)
                    .setOnAudioFocusChangeListener { }
                    .build()
                audioManager.requestAudioFocus(req)
                audioFocusRequest = req
                audioFocusForComm = forCommunication
            }
            if (forCommunication && audioManager.mode != AudioManager.MODE_IN_COMMUNICATION) {
                audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
            }
        } catch (_: Exception) {
        }
    }

    private fun releaseCallAudioFocus() {
        speakerRequested = false
        audioFocusForComm = false
        updateCallWakeLocks(active = false, useProximity = false)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                audioManager.clearCommunicationDevice()
            } else {
                @Suppress("DEPRECATION")
                audioManager.stopBluetoothSco()
                @Suppress("DEPRECATION")
                audioManager.isBluetoothScoOn = false
                @Suppress("DEPRECATION")
                audioManager.isSpeakerphoneOn = false
            }
            audioManager.mode = AudioManager.MODE_NORMAL
            audioFocusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
            audioFocusRequest = null
        } catch (_: Exception) {
        }
    }

    private fun routeAudioForCall(call: Call, toSpeaker: Boolean) {
        val c = core ?: return
        speakerRequested = toSpeaker
        acquireCallAudioFocus(forCommunication = true)
        val isVideo = try {
            val params = call.currentParams
            params.isVideoEnabled && params.videoDirection != MediaDirection.Inactive
        } catch (_: Exception) {
            false
        }
        updateCallWakeLocks(active = true, useProximity = !toSpeaker && !isVideo)

        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val avail = audioManager.availableCommunicationDevices
                val targetSysDev: AudioDeviceInfo? = if (toSpeaker) {
                    avail.firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                } else {
                    val preferredOrder = listOf(
                        AudioDeviceInfo.TYPE_BLE_HEADSET,
                        AudioDeviceInfo.TYPE_BLUETOOTH_SCO,
                        AudioDeviceInfo.TYPE_USB_HEADSET,
                        AudioDeviceInfo.TYPE_WIRED_HEADSET,
                        AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
                        AudioDeviceInfo.TYPE_HEARING_AID,
                        AudioDeviceInfo.TYPE_BUILTIN_EARPIECE
                    )
                    preferredOrder.firstNotNullOfOrNull { t -> avail.firstOrNull { it.type == t } }
                }
                if (targetSysDev != null) {
                    audioManager.setCommunicationDevice(targetSysDev)
                }
            } else {
                @Suppress("DEPRECATION")
                if (toSpeaker) {
                    audioManager.stopBluetoothSco()
                    audioManager.isBluetoothScoOn = false
                    audioManager.isSpeakerphoneOn = true
                } else {
                    audioManager.isSpeakerphoneOn = false
                    val hasBt = c.extendedAudioDevices.any { it.type == AudioDevice.Type.Bluetooth }
                    if (hasBt) {
                        audioManager.startBluetoothSco()
                        audioManager.isBluetoothScoOn = true
                    }
                }
            }
        } catch (_: Exception) {
        }

        try {
            c.reloadSoundDevices()
            val devs = c.extendedAudioDevices
            val playDevs = devs.filter { it.hasCapability(AudioDevice.Capabilities.CapabilityPlay) }
            val recDevs = devs.filter { it.hasCapability(AudioDevice.Capabilities.CapabilityRecord) }

            val outDev = if (toSpeaker) {
                playDevs.firstOrNull { it.type == AudioDevice.Type.Speaker }
            } else {
                playDevs.firstOrNull { it.type == AudioDevice.Type.Bluetooth }
                    ?: playDevs.firstOrNull { it.type == AudioDevice.Type.HearingAid }
                    ?: playDevs.firstOrNull { it.type == AudioDevice.Type.Headset }
                    ?: playDevs.firstOrNull { it.type == AudioDevice.Type.Headphones }
                    ?: playDevs.firstOrNull { it.type == AudioDevice.Type.Earpiece }
            }
            val inDev = if (toSpeaker) {
                recDevs.firstOrNull { it.type == AudioDevice.Type.Microphone }
            } else {
                recDevs.firstOrNull { it.type == AudioDevice.Type.Bluetooth }
                    ?: recDevs.firstOrNull { it.type == AudioDevice.Type.Headset }
                    ?: recDevs.firstOrNull { it.type == AudioDevice.Type.Microphone }
            }

            if (outDev != null) {
                call.outputAudioDevice = outDev
            }
            if (inDev != null) {
                call.inputAudioDevice = inDev
            }
        } catch (_: Exception) {
        }
    }

    fun getDeviceIdFormatted(): String = LicenseManager.getFormattedDeviceId(appContext)

    fun refreshLicenseStatus() {
        _licenseUnlocked.value = LicenseManager.isUnlocked(appContext, db)
    }

    fun hasActiveConnectedCall(): Boolean {
        val calls = core?.calls ?: return false
        return calls.any {
            it.state == Call.State.Connected ||
                it.state == Call.State.StreamsRunning ||
                it.state == Call.State.OutgoingInit ||
                it.state == Call.State.OutgoingProgress ||
                it.state == Call.State.OutgoingRinging ||
                it.state == Call.State.Paused
        }
    }

    fun getCurrentCallDurationSec(): Int {
        val c = core ?: return 0
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return 0
        val cid = call.callLog.callId ?: call.hashCode().toString()
        val connAt = callConnectedAt[cid]
        val wall = if (connAt != null) ((System.currentTimeMillis() / 1000L) - connAt).toInt().coerceAtLeast(0) else 0
        return maxOf(call.duration, wall)
    }

    fun refreshRevocationListAsync() {
        if (db.getSetting("update_check_enabled", "1") != "1") return
        Thread {
            if (LicenseManager.refreshRevocationList(appContext, db)) {
                val unlocked = LicenseManager.isUnlocked(appContext, db)
                _licenseUnlocked.value = unlocked
            }
        }.start()
    }

    fun activateLicense(key: String): Boolean {
        val ok = LicenseManager.activate(appContext, db, key)
        _licenseUnlocked.value = LicenseManager.isUnlocked(appContext, db)
        if (ok) {
            stopCallLimitTimer()
        }
        return ok
    }

    private fun isCallUsingOpus(call: Call): Boolean {
        val mime = try {
            call.currentParams.usedAudioPayloadType?.mimeType
        } catch (_: Exception) {
            null
        }
        return mime.equals("opus", ignoreCase = true)
    }

    private fun startCallLimitTimerIfNeeded(call: Call, cid: String) {
        refreshLicenseStatus()
        if (!LicenseManager.hasCallTimeLimit() || _licenseUnlocked.value) return
        if (!isCallUsingOpus(call) || !getOpusDred()) return
        if (limitedCallId == cid && limitTimerRunnable != null) return

        stopCallLimitTimer()
        limitedCallId = cid
        val limitSec = LicenseManager.getCallLimitSeconds()
        val deadlineMs = System.currentTimeMillis() + limitSec * 1000L
        _remainingCallLimitSec.value = limitSec

        val tick = object : Runnable {
            override fun run() {
                if (_licenseUnlocked.value) {
                    stopCallLimitTimer()
                    return
                }
                val remSec = ((deadlineMs - System.currentTimeMillis() + 999L) / 1000L).toInt()
                if (remSec <= 0) {
                    stopCallLimitTimer()
                    _lastCallStatus.value = I18n.tr("Лимит Opus DRED ($limitSec сек) — активируйте ZPhone в Настройках")
                    try {
                        call.terminate()
                    } catch (_: Exception) {
                        core?.currentCall?.terminate()
                    }
                } else {
                    _remainingCallLimitSec.value = remSec
                    mainHandler.postDelayed(this, 500L)
                }
            }
        }
        limitTimerRunnable = tick
        mainHandler.postDelayed(tick, 500L)
    }

    private fun stopCallLimitTimer() {
        limitTimerRunnable?.let { mainHandler.removeCallbacks(it) }
        limitTimerRunnable = null
        limitedCallId = null
        _remainingCallLimitSec.value = null
    }

    var onIncomingCallAlert: ((ActiveCallUi) -> Unit)? = null
    var onStopRingingAlert: (() -> Unit)? = null
    var onCallEndedAlert: (() -> Unit)? = null
    var onMessageAlert: ((ChatMsg) -> Unit)? = null
    var onStatusChanged: ((String) -> Unit)? = null
    var onCallActiveChanged: ((Boolean) -> Unit)? = null

    private val listener = object : CoreListenerStub() {
        override fun onAccountRegistrationStateChanged(
            core: Core,
            account: Account,
            state: RegistrationState,
            message: String
        ) {
            val accId = accountMap.entries.firstOrNull { it.value == account }?.key
            if (accId != null) {
                val st = when (state) {
                    RegistrationState.Ok -> "ok"
                    RegistrationState.Progress -> "progress"
                    RegistrationState.Failed -> "failed"
                    RegistrationState.Cleared -> "cleared"
                    else -> "none"
                }
                regStatusMap[accId] = st to message
                refreshAccountsFlow()
                notifyServiceStatus()
            }
        }

        override fun onCallStateChanged(
            core: Core,
            call: Call,
            state: Call.State,
            message: String
        ) {
            val cid = call.callLog.callId ?: call.hashCode().toString()
            if (state == Call.State.OutgoingInit || state == Call.State.OutgoingProgress) {
                onCallActiveChanged?.invoke(true)
                acquireCallAudioFocus(forCommunication = true)
                routeAudioForCall(call, speakerRequested)
            }

            if (state == Call.State.Connected || state == Call.State.StreamsRunning || state == Call.State.UpdatedByRemote) {
                onCallActiveChanged?.invoke(true)
                if (!callConnectedAt.containsKey(cid) && (state == Call.State.Connected || state == Call.State.StreamsRunning)) {
                    callConnectedAt[cid] = System.currentTimeMillis() / 1000L
                }
                if (state == Call.State.Connected || state == Call.State.StreamsRunning) {
                    routeAudioForCall(call, speakerRequested)
                }
                if (state == Call.State.StreamsRunning && isCallUsingOpus(call)) {
                    startRtcpAdaptiveLoop(call)
                }
                if (isCallUsingOpus(call) && getOpusDred()) {
                    startCallLimitTimerIfNeeded(call, cid)
                } else if (state == Call.State.StreamsRunning && limitedCallId == cid) {
                    stopCallLimitTimer()
                }
            }

            val ui = buildCallUi(call, state)
            if (state == Call.State.IncomingReceived || state == Call.State.PushIncomingReceived) {
                try {
                    core.stopRinging()
                } catch (_: Exception) {
                }
                if (!hasActiveConnectedCall()) {
                    acquireCallAudioFocus(forCommunication = false)
                }
                _incomingCall.value = ui
                onIncomingCallAlert?.invoke(ui)
            } else if (state == Call.State.IncomingEarlyMedia) {
                try {
                    core.stopRinging()
                } catch (_: Exception) {
                }
            } else if (_incomingCall.value?.callId == cid) {
                _incomingCall.value = null
                onStopRingingAlert?.invoke()
            }

            if (state == Call.State.End || state == Call.State.Error || state == Call.State.Released) {
                if (state == Call.State.Error && message.isNotBlank()) {
                    _lastCallStatus.value = I18n.tr("Ошибка вызова: $message")
                }
                if (callLoggedSet.add(cid)) {
                    val connAt = callConnectedAt.remove(cid)
                    val dur = if (connAt != null) {
                        maxOf(call.duration, ((System.currentTimeMillis() / 1000L) - connAt).toInt())
                    } else 0
                    val status = when {
                        connAt != null -> "answered"
                        state == Call.State.Error -> "failed"
                        call.dir == Call.Dir.Incoming -> if (message.contains("declin", true)) "declined" else "missed"
                        else -> "missed"
                    }
                    db.addCallRecord(
                        CallRecord(
                            direction = if (call.dir == Call.Dir.Incoming) "incoming" else "outgoing",
                            remoteUri = ui.remoteUri,
                            remoteName = ui.remoteName,
                            startedAt = System.currentTimeMillis() / 1000L,
                            durationSec = dur,
                            status = status,
                            hasVideo = ui.hasVideo || ui.remoteVideo,
                            encryption = ui.encryptionMode,
                            zrtpVerified = ui.sasVerified
                        )
                    )
                    refreshHistoryFlow()
                }
                if (core.callsNb == 0) {
                    core.isMicEnabled = true
                    stopCallLimitTimer()
                    stopRtcpAdaptiveLoop()
                    releaseCallAudioFocus()
                    onCallActiveChanged?.invoke(false)
                    _activeCall.value = null
                    _incomingCall.value = null
                    onCallEndedAlert?.invoke()
                } else {
                    if (limitedCallId == cid) {
                        stopCallLimitTimer()
                    }
                    val next = core.currentCall ?: core.calls.firstOrNull()
                    _activeCall.value = next?.let { buildCallUi(it, it.state) }
                }
            } else if (state != Call.State.IncomingReceived && state != Call.State.PushIncomingReceived && state != Call.State.IncomingEarlyMedia) {
                _activeCall.value = ui
            } else if (_activeCall.value == null) {
                _activeCall.value = ui
            }
            notifyServiceStatus()
        }

        override fun onCallEncryptionChanged(
            core: Core,
            call: Call,
            mediaEncryptionEnabled: Boolean,
            authenticationToken: String?
        ) {
            _activeCall.value = buildCallUi(call, call.state)
        }

        override fun onMessageReceived(
            core: Core,
            chatRoom: ChatRoom,
            message: ChatMessage
        ) {
            if (message.isOutgoing) return
            val text = message.utf8Text ?: return
            val fromUri = normalizeSipUri(message.fromAddress.asStringUriOnly())
            val fromDisp = message.fromAddress.displayName ?: message.fromAddress.username ?: ""
            val saved = db.addMessage(
                ChatMsg(
                    peerUri = fromUri,
                    peerName = db.resolveName(fromUri, fromDisp),
                    direction = "in",
                    body = text,
                    timestamp = if (message.time > 0) message.time else System.currentTimeMillis() / 1000L,
                    status = "received",
                    isRead = false,
                    accountId = accountIdForAddress(message.toAddress)
                )
            )
            refreshMessagesFlow()
            onMessageAlert?.invoke(saved)
        }
    }

    @Synchronized
    fun ensureStarted() {
        if (core != null) {
            refreshLocalDirectUri()
            return
        }
        // Set live RTCP file path ONCE before starting liblinphone audio threads (zero setenv race)
        try {
            Os.setenv("ZPHONE_LIVE_RTCP_FILE", liveRtcpFile.absolutePath, true)
        } catch (_: Exception) {
        }
        writeLiveRtcp(-1, -1, force = true)
        val factory = Factory.instance()
        val rcFile = File(appContext.filesDir, "linphonerc").absolutePath
        val c = factory.createCore(rcFile, null, appContext)
        c.setUserAgent("ZPhone-Android", BuildConfig.VERSION_NAME)
        c.isDnsSrvEnabled = true
        c.isEchoCancellationEnabled = true
        c.isAutoIterateEnabled = true
        // Completely disable liblinphone's own ringing (both native and built-in file)
        // so ONLY ZPhoneService's loudspeaker system ringtone plays on incoming calls.
        c.isNativeRingingEnabled = false
        c.ring = null
        c.setRingDuringIncomingEarlyMedia(false)
        try {
            c.config.setString("sound", "local_ring", "")
        } catch (_: Exception) {
        }

        // ZRTP secrets cache & default ZRTP encryption
        c.zrtpSecretsFile = File(appContext.filesDir, "zrtp_secrets.db").absolutePath
        val (enc, mand) = mediaPolicy(null)
        c.setMediaEncryption(enc)
        c.isMediaEncryptionMandatory = mand

        // Video capture & display enabled; accept incoming video, don't force on audio calls
        c.isVideoCaptureEnabled = true
        c.isVideoDisplayEnabled = true
        c.usePreviewWindow(true)
        c.uploadBandwidth = 512
        c.downloadBandwidth = 1024
        c.preferredFramerate = 15.0f
        try {
            c.config.setInt("rtp", "rtcp_fb_implicit_rtcp_fb", 1)
        } catch (_: Exception) {
        }
        val vpol = factory.createVideoActivationPolicy()
        vpol.automaticallyAccept = true
        vpol.automaticallyInitiate = false
        c.videoActivationPolicy = vpol

        // Prioritize H264 & VP8 ahead of software AV1; disable AV1 by default (user can re-enable in Codecs)
        try {
            val vpts = c.videoPayloadTypes.toList()
            val h264 = vpts.filter { it.mimeType.equals("H264", ignoreCase = true) }
            h264.forEach { pt ->
                val rf = pt.recvFmtp ?: ""
                if (!rf.contains("packetization-mode=", ignoreCase = true)) {
                    pt.recvFmtp = "profile-level-id=42801F;packetization-mode=1"
                }
            }
            val vp8 = vpts.filter { it.mimeType.equals("VP8", ignoreCase = true) }
            val others = vpts.filter {
                !it.mimeType.equals("H264", ignoreCase = true) && !it.mimeType.equals("VP8", ignoreCase = true)
            }
            others.filter { it.mimeType.equals("AV1", ignoreCase = true) }.forEach { it.enable(false) }
            val reordered = (h264 + vp8 + others).toTypedArray()
            if (reordered.isNotEmpty()) {
                c.setVideoPayloadTypes(reordered)
            }
        } catch (_: Exception) {
        }

        applyLocalSipPort(c, getLocalSipPort())

        c.addListener(listener)
        c.start()
        core = c

        if (!audioDeviceCallbackRegistered) {
            try {
                audioManager.registerAudioDeviceCallback(audioDeviceCallback, mainHandler)
                audioDeviceCallbackRegistered = true
            } catch (_: Exception) {
            }
        }
        if (!networkCallbackRegistered) {
            try {
                connectivityManager.registerDefaultNetworkCallback(networkCallback)
                networkCallbackRegistered = true
            } catch (_: Exception) {
            }
        }

        syncAllAccounts()
        applySavedCodecs()
        applySavedPtime()
        applySavedOpusParams()
        refreshAllFlows()
        refreshLocalDirectUri()
        notifyServiceStatus()
        refreshRevocationListAsync()
    }

    fun getLocalSipPort(): Int = db.getSetting("local_sip_port", "5060").toIntOrNull() ?: 5060

    fun setLocalSipPort(port: Int) {
        val safe = port.coerceIn(0, 65535)
        db.setSetting("local_sip_port", safe.toString())
        core?.let { applyLocalSipPort(it, safe) }
        refreshLocalDirectUri()
        notifyServiceStatus()
    }

    private fun applyLocalSipPort(c: Core, port: Int) {
        val tr = c.transports
        val p = if (port == 0) -1 else port
        tr.udpPort = p
        tr.tcpPort = p
        tr.tlsPort = -1
        c.setTransports(tr)
    }

    fun refreshLocalDirectUri(): String {
        val ip = getLocalIpv4()
        val usedPort = core?.transportsUsed?.udpPort?.takeIf { it > 0 } ?: getLocalSipPort()
        val uri = "sip:$ip:$usedPort"
        _localDirectUri.value = uri
        return uri
    }

    private fun getLocalIpv4(): String {
        return try {
            val ifaces = NetworkInterface.getNetworkInterfaces()?.toList().orEmpty()
            var fallback = "127.0.0.1"
            for (ni in ifaces) {
                if (!ni.isUp || ni.isLoopback) continue
                for (addr in ni.inetAddresses.toList()) {
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val host = addr.hostAddress ?: continue
                        if (ni.name.startsWith("wlan") || ni.name.startsWith("eth") || ni.name.startsWith("wg") || ni.name.startsWith("tun")) {
                            return host
                        }
                        fallback = host
                    }
                }
            }
            fallback
        } catch (_: Exception) {
            "127.0.0.1"
        }
    }

    fun syncAllAccounts() {
        val c = core ?: return
        c.clearAccounts()
        c.clearAllAuthInfo()
        accountMap.clear()

        val list = db.listAccounts()
        for (acc in list) {
            if (!acc.enabled || acc.username.isBlank() || acc.domain.isBlank()) continue
            val auth = Factory.instance().createAuthInfo(
                acc.username,
                acc.authUser.ifBlank { acc.username },
                acc.password,
                null,
                null,
                acc.domain
            )
            c.addAuthInfo(auth)

            val identity = Factory.instance().createAddress("sip:${acc.username}@${acc.domain}") ?: continue
            if (acc.displayName.isNotBlank()) identity.setDisplayName(acc.displayName)

            val server = Factory.instance().createAddress("sip:${acc.domain}") ?: continue
            if (acc.port > 0) server.setPort(acc.port)
            server.setTransport(
                when (acc.transport) {
                    0 -> TransportType.Udp
                    1 -> TransportType.Tcp
                    else -> TransportType.Tls
                }
            )

            val params = c.createAccountParams()
            params.setIdentityAddress(identity)
            params.setServerAddress(server)
            params.isRegisterEnabled = true
            params.expires = acc.expires.coerceAtLeast(60)

            if (acc.outboundProxy.isNotBlank()) {
                val rawProxy = acc.outboundProxy.trim()
                val proxyUri = if (rawProxy.startsWith("sip:", true) || rawProxy.startsWith("sips:", true)) {
                    rawProxy
                } else {
                    "sip:$rawProxy"
                }
                val route = Factory.instance().createAddress(proxyUri)
                if (route != null) {
                    if (!proxyUri.contains("transport=", ignoreCase = true)) {
                        route.setTransport(
                            when (acc.transport) {
                                0 -> TransportType.Udp
                                1 -> TransportType.Tcp
                                else -> TransportType.Tls
                            }
                        )
                    }
                    params.setRoutesAddresses(arrayOf(route))
                    params.isOutboundProxyEnabled = true
                }
            } else {
                // Route outgoing calls through the registered SIP server & transport (TLS/TCP/UDP)
                params.isOutboundProxyEnabled = true
            }

            if (acc.stunServer.isNotBlank() || acc.iceEnabled) {
                val nat = c.createNatPolicy()
                if (acc.stunServer.isNotBlank()) {
                    nat.stunServer = acc.stunServer
                    nat.isStunEnabled = true
                }
                nat.isIceEnabled = acc.iceEnabled
                params.natPolicy = nat
            }

            val lpAcc = c.createAccount(params)
            c.addAccount(lpAcc)
            if (acc.isDefault || c.defaultAccount == null) {
                c.defaultAccount = lpAcc
            }
            accountMap[acc.id] = lpAcc
        }
        refreshAccountsFlow()
    }

    fun saveAccount(acc: SipAccount) {
        db.saveAccount(acc)
        syncAllAccounts()
    }

    fun setAccountEnabled(id: Long, enabled: Boolean) {
        val acc = db.listAccounts().firstOrNull { it.id == id } ?: return
        if (!enabled) {
            regStatusMap[id] = "cleared" to "Отключён"
        }
        db.saveAccount(acc.copy(enabled = enabled))
        syncAllAccounts()
    }

    fun deleteAccount(id: Long) {
        db.deleteAccount(id)
        regStatusMap.remove(id)
        syncAllAccounts()
    }

    fun refreshRegisters() {
        core?.refreshRegisters()
    }

    private fun isDirectIpInput(raw: String): Boolean {
        val stripped = raw.trim()
            .substringAfter('<').substringBefore('>').trim()
            .replace(Regex("^sips?:", RegexOption.IGNORE_CASE), "")
            .substringBefore(';')
        val hostPart = if (stripped.contains("@")) stripped.substringAfter("@") else stripped
        return org.zphone.android.data.isIpOrHostPort(hostPart)
    }

    private fun accountIdForAddress(address: Address?): Long {
        if (address == null) return 0L
        return accountMap.entries.singleOrNull {
            it.value.params.identityAddress?.weakEqual(address) == true
        }?.key ?: 0L
    }

    fun conversationAddress(target: String, accountId: Long? = null): ConversationAddress {
        val account = when {
            accountId != null -> db.listAccounts().firstOrNull { it.id == accountId }
            isDirectIpInput(target) -> null
            else -> db.listAccounts().firstOrNull { it.enabled }
        }
        return ConversationAddress(normalizeSipTarget(target, account?.domain.orEmpty()), account?.id ?: 0L)
    }

    private fun mediaPolicy(account: SipAccount?): Pair<MediaEncryption, Boolean> {
        val defaultMode = db.getSetting("default_encryption", "2").toIntOrNull() ?: 2
        val mandatory = db.getSetting("mandatory_encryption", "0") == "1" || account?.mandatoryEncryption == true
        val chosenMode = account?.encryption ?: defaultMode
        val mode = if (mandatory && chosenMode == 0) defaultMode.takeIf { it != 0 } ?: 2 else chosenMode
        return intToMediaEncryption(mode) to mandatory
    }

    private fun createPolicyParams(
        c: Core,
        encryption: MediaEncryption,
        mandatory: Boolean,
        call: Call? = null
    ): CallParams? {
        // The Java binding exposes the core flag. New call params snapshot it at construction.
        val previous = c.isMediaEncryptionMandatory
        return try {
            c.isMediaEncryptionMandatory = mandatory
            c.createCallParams(call)?.apply { mediaEncryption = encryption }
        } finally {
            c.isMediaEncryptionMandatory = previous
        }
    }

    // Calls (supports both SIP server and Direct IP calls without any account!)
    fun makeCall(rawTarget: String, withVideo: Boolean, accountId: Long? = null): Boolean {
        val c = core ?: return false
        c.isMicEnabled = true
        _lastCallStatus.value = ""
        speakerRequested = false
        val trimmed = rawTarget.trim()
        if (trimmed.isEmpty()) return false

        val target = conversationAddress(trimmed, accountId)
        val account = db.listAccounts().firstOrNull { it.id == target.accountId && it.enabled }
        if ((accountId ?: target.accountId) != 0L && account == null) return false
        val lpAccount = account?.let { accountMap[it.id] ?: return false }
        val addr = Factory.instance().createAddress(target.peerUri) ?: return false
        val (encryption, mandatory) = mediaPolicy(account)
        val savedDefault = c.defaultAccount
        return try {
            if (lpAccount == null) c.defaultAccount = null
            val params = createPolicyParams(c, encryption, mandatory) ?: return false
            params.isAudioEnabled = true
            params.isVideoEnabled = withVideo
            // Disabling the stream is enough. An inactive direction survives in later answers.
            params.videoDirection = MediaDirection.SendRecv
            if (lpAccount != null) params.account = lpAccount else params.fromHeader = c.primaryContact
            c.inviteAddressWithParams(addr, params) != null
        } finally {
            if (lpAccount == null) c.defaultAccount = savedDefault
        }
    }

    fun acceptIncoming(withVideo: Boolean) {
        val c = core ?: return
        val call = c.calls.firstOrNull {
            it.state == Call.State.IncomingReceived ||
                it.state == Call.State.PushIncomingReceived ||
                it.state == Call.State.IncomingEarlyMedia
        } ?: return
        val callAccount = call.params.account
        val accountId = accountMap.entries.firstOrNull { it.value == callAccount }?.key
            ?: accountIdForAddress(call.callLog.localAddress)
        val account = db.listAccounts().firstOrNull { it.id == accountId }
        val (encryption, mandatory) = mediaPolicy(account)
        val params = (if (mandatory) createPolicyParams(c, encryption, true, call) else c.createCallParams(call)) ?: return
        if (mandatory) accountMap[accountId]?.let { params.account = it }
        params.isAudioEnabled = true
        params.isVideoEnabled = withVideo
        params.videoDirection = MediaDirection.SendRecv
        c.isMicEnabled = true
        speakerRequested = false
        if (call.acceptWithParams(params) != 0) return
        onStopRingingAlert?.invoke()
        onCallActiveChanged?.invoke(true)
        acquireCallAudioFocus(forCommunication = true)
        routeAudioForCall(call, toSpeaker = false)
    }

    fun declineIncoming() {
        onStopRingingAlert?.invoke()
        val c = core ?: return
        c.stopRinging()
        val call = c.calls.firstOrNull {
            it.state == Call.State.IncomingReceived ||
                it.state == Call.State.PushIncomingReceived ||
                it.state == Call.State.IncomingEarlyMedia
        } ?: return
        call.decline(Reason.Declined)
    }

    fun hangupCurrent() {
        val c = core ?: return
        (c.currentCall ?: c.calls.firstOrNull())?.terminate()
    }

    fun toggleMute() {
        val c = core ?: return
        c.isMicEnabled = !c.isMicEnabled
        (c.currentCall ?: c.calls.firstOrNull())?.let { _activeCall.value = buildCallUi(it, it.state) }
    }

    fun toggleSpeaker() {
        val c = core ?: return
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return
        val isSpk = speakerRequested || call.outputAudioDevice?.type == AudioDevice.Type.Speaker
        routeAudioForCall(call, toSpeaker = !isSpk)
        _activeCall.value = buildCallUi(call, call.state)
    }

    fun toggleHold() {
        val c = core ?: return
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return
        if (call.state == Call.State.Paused || call.state == Call.State.Pausing) {
            call.resume()
        } else {
            call.pause()
        }
    }

    fun toggleVideo(): Boolean {
        val c = core ?: return false
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return false
        if (call.state != Call.State.StreamsRunning) return false
        val params = c.createCallParams(call) ?: return false
        val current = call.currentParams
        val enable = !current.isVideoEnabled || current.videoDirection == MediaDirection.Inactive
        params.isVideoEnabled = enable
        params.videoDirection = MediaDirection.SendRecv
        val cameraWasEnabled = call.isCameraEnabled
        call.isCameraEnabled = enable
        if (call.update(params) == 0) return true
        call.isCameraEnabled = cameraWasEnabled
        return false
    }

    fun toggleCamera() {
        val c = core ?: return
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return
        call.isCameraEnabled = !call.isCameraEnabled
        _activeCall.value = buildCallUi(call, call.state)
    }

    fun switchCamera() {
        val c = core ?: return
        val devices = c.videoDevicesList.filter { !it.contains("StaticImage", true) }
        if (devices.size < 2) return
        val cur = c.videoDevice
        val next = devices.firstOrNull { it != cur } ?: return
        c.setVideoDevice(next)
    }

    fun sendDtmf(digit: Char) {
        val c = core ?: return
        (c.currentCall ?: c.calls.firstOrNull())?.sendDtmf(digit)
    }

    fun blindTransfer(target: String) {
        val c = core ?: return
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return
        val callAcc = call.params.account
        val callAccId = accountMap.entries.firstOrNull { it.value == callAcc }?.key
            ?: accountIdForAddress(call.callLog.localAddress)
        val allAccounts = db.listAccounts()
        val enabledAccounts = allAccounts.filter { it.enabled }
        val defDomain = allAccounts.firstOrNull { it.id == callAccId }?.domain
            ?: (enabledAccounts.firstOrNull { it.isDefault } ?: enabledAccounts.firstOrNull())?.domain
            ?: ""
        val addr = c.interpretUrl(normalizeSipUri(target, defDomain)) ?: return
        call.transferTo(addr)
    }

    fun setZrtpVerified(verified: Boolean) {
        val c = core ?: return
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return
        call.authenticationTokenVerified = verified
        _activeCall.value = buildCallUi(call, call.state)
    }

    fun attachVideoView(view: TextureView, preview: Boolean) {
        val c = core ?: return
        if (preview) c.nativePreviewWindowId = view else c.nativeVideoWindowId = view
    }

    fun detachVideoView(view: TextureView, preview: Boolean) {
        val c = core ?: return
        if (preview) {
            if (c.nativePreviewWindowId === view) c.nativePreviewWindowId = null
        } else if (c.nativeVideoWindowId === view) {
            c.nativeVideoWindowId = null
        }
    }

    // SIP MESSAGE (works with SIP server AND direct IP even while SIP account is active!)
    fun sendSipMessage(rawPeer: String, text: String, accountId: Long? = null): Boolean {
        val body = text.trim()
        if (body.isEmpty()) return false
        val c = core ?: return false
        val target = conversationAddress(rawPeer, accountId)
        if (accountId != null && accountId != target.accountId) return false
        val direct = target.accountId == 0L
        val lpAccount = if (direct) null else accountMap[target.accountId] ?: return false
        val peerAddr = Factory.instance().createAddress(target.peerUri) ?: return false

        val crParams = c.createDefaultChatRoomParams()
        crParams.backend = ChatRoom.Backend.Basic
        crParams.isGroupEnabled = false
        crParams.isEncryptionEnabled = false

        val savedDefault = c.defaultAccount
        val sent = try {
            val localAddr = if (direct) {
                c.defaultAccount = null
                c.createPrimaryContactParsed()
            } else {
                lpAccount?.params?.identityAddress ?: return false
            }
            val room = c.searchChatRoom(crParams, localAddr, peerAddr, emptyArray())
                ?: c.createChatRoom(crParams, localAddr, arrayOf(peerAddr))
                ?: return false
            val msg = room.createMessageFromUtf8(body)
            msg.send()
            true
        } finally {
            if (direct) c.defaultAccount = savedDefault
        }
        if (!sent) return false
        db.addMessage(
            ChatMsg(
                peerUri = target.peerUri,
                peerName = db.resolveName(target.peerUri),
                direction = "out",
                body = body,
                timestamp = System.currentTimeMillis() / 1000L,
                status = "delivered",
                isRead = true,
                accountId = target.accountId
            )
        )
        refreshMessagesFlow()
        return true
    }

    fun markRead(peerUri: String, accountId: Long) {
        db.markConversationRead(peerUri, accountId)
        refreshMessagesFlow()
    }

    // Codecs
    fun getCodecs(isVideo: Boolean): List<CodecItem> {
        val c = core ?: return emptyList()
        val pts = if (isVideo) c.videoPayloadTypes else c.audioPayloadTypes
        return pts.map { pt ->
            CodecItem(
                mime = pt.mimeType,
                clockRate = pt.clockRate,
                channels = pt.channels,
                enabled = pt.enabled(),
                isVideo = isVideo
            )
        }
    }

    fun setCodecEnabled(item: CodecItem, enabled: Boolean) {
        val c = core ?: return
        val pts = if (item.isVideo) c.videoPayloadTypes else c.audioPayloadTypes
        pts.firstOrNull {
            it.mimeType.equals(item.mime, true) &&
                it.clockRate == item.clockRate &&
                it.channels == item.channels
        }?.enable(enabled)

        val prefs = try {
            JSONObject(db.getSetting("codec_prefs", "{}").ifBlank { "{}" })
        } catch (_: Exception) {
            JSONObject()
        }
        prefs.put(item.key, enabled)
        db.setSetting("codec_prefs", prefs.toString())
    }

    private fun applySavedCodecs() {
        val raw = db.getSetting("codec_prefs", "")
        if (raw.isBlank()) return
        val prefs = try { JSONObject(raw) } catch (_: Exception) { return }
        for (isVideo in listOf(false, true)) {
            for (c in getCodecs(isVideo)) {
                if (prefs.has(c.key)) {
                    val v = prefs.optBoolean(c.key, c.enabled)
                    val pts = if (isVideo) core?.videoPayloadTypes else core?.audioPayloadTypes
                    pts?.firstOrNull {
                        it.mimeType.equals(c.mime, true) &&
                            it.clockRate == c.clockRate &&
                            it.channels == c.channels
                    }?.enable(v)
                }
            }
        }
    }

    fun getUploadPtime(): Int = db.getSetting("audio_upload_ptime", "0").toIntOrNull() ?: 0

    fun getDownloadPtime(): Int = db.getSetting("audio_download_ptime", "0").toIntOrNull() ?: 0

    fun setAudioPtime(uploadPtime: Int, downloadPtime: Int) {
        val up = uploadPtime.coerceAtLeast(0)
        val down = downloadPtime.coerceAtLeast(0)
        db.setSetting("audio_upload_ptime", up.toString())
        db.setSetting("audio_download_ptime", down.toString())
        core?.uploadPtime = up
        core?.downloadPtime = down
    }

    private fun applySavedPtime() {
        core?.uploadPtime = getUploadPtime()
        core?.downloadPtime = getDownloadPtime()
    }

    // Opus settings: bandwidth, FEC, DTX, DRED + DRED duration, bitrate, packet loss %, complexity
    fun getOpusBandwidth(): Int = db.getSetting("opus_bandwidth", "0").toIntOrNull() ?: 0

    fun getOpusFec(): Boolean = db.getSetting("opus_fec", "1") == "1"

    fun getOpusDtx(): Boolean = db.getSetting("opus_dtx", "0") == "1"

    fun getOpusDred(): Boolean =
        BuildConfig.OPUS_DRED_SUPPORTED && db.getSetting("opus_dred", "0") == "1"

    fun getOpusDredDurationMs(): Int =
        (db.getSetting("opus_dred_duration_ms", "100").toIntOrNull() ?: 100).coerceIn(10, 1040)

    fun getOpusBitrateKbps(): Int =
        (db.getSetting("opus_bitrate_kbps", "0").toIntOrNull() ?: 0).coerceIn(0, 510)

    fun getOpusPacketLossPerc(): Int =
        (db.getSetting("opus_packet_loss_perc", "10").toIntOrNull() ?: 10).coerceIn(0, 100)

    fun getOpusComplexity(): Int =
        (db.getSetting("opus_complexity", "-1").toIntOrNull() ?: -1).coerceIn(-1, 10)

    fun getOpusCbr(): Boolean = db.getSetting("opus_cbr", "0") == "1"

    fun getOpusStereo(): Boolean = db.getSetting("opus_stereo", "0") == "1"

    fun getOpusVoipMode(): Boolean = db.getSetting("opus_voip_mode", "1") == "1"

    fun getOpusDynamicDred(): Boolean =
        BuildConfig.OPUS_DRED_SUPPORTED && db.getSetting("opus_dynamic_dred", "0") == "1"

    fun getOpusAutoLoss(): Boolean = db.getSetting("opus_auto_loss", "0") == "1"

    fun setOpusParams(
        bandwidthHz: Int,
        useFec: Boolean,
        useDtx: Boolean,
        useDred: Boolean = getOpusDred(),
        dredDurationMs: Int = getOpusDredDurationMs(),
        bitrateKbps: Int = getOpusBitrateKbps(),
        packetLossPerc: Int = getOpusPacketLossPerc(),
        complexity: Int = getOpusComplexity(),
        useCbr: Boolean = getOpusCbr(),
        useStereo: Boolean = getOpusStereo(),
        voipMode: Boolean = getOpusVoipMode(),
        dynamicDred: Boolean = getOpusDynamicDred(),
        autoLoss: Boolean = getOpusAutoLoss()
    ) {
        val normBr = if (bitrateKbps <= 0) 0 else bitrateKbps.coerceIn(6, 510)
        val normCplx = if (complexity <= 0) -1 else complexity.coerceIn(1, 10)
        db.setSetting("opus_bandwidth", bandwidthHz.toString())
        db.setSetting("opus_fec", if (useFec) "1" else "0")
        db.setSetting("opus_dtx", if (useDtx) "1" else "0")
        db.setSetting("opus_bitrate_kbps", normBr.toString())
        db.setSetting("opus_packet_loss_perc", packetLossPerc.coerceIn(0, 100).toString())
        db.setSetting("opus_complexity", normCplx.toString())
        db.setSetting("opus_cbr", if (useCbr) "1" else "0")
        db.setSetting("opus_stereo", if (useStereo) "1" else "0")
        db.setSetting("opus_voip_mode", if (voipMode) "1" else "0")
        db.setSetting("opus_auto_loss", if (autoLoss) "1" else "0")
        if (BuildConfig.OPUS_DRED_SUPPORTED) {
            db.setSetting("opus_dred", if (useDred) "1" else "0")
            db.setSetting("opus_dred_duration_ms", dredDurationMs.coerceIn(10, 1040).toString())
            db.setSetting("opus_dynamic_dred", if (dynamicDred) "1" else "0")
        }
        applySavedOpusParams()
    }

    private fun applySavedOpusParams() {
        val c = core ?: return
        val bw = getOpusBandwidth()
        val fec = if (getOpusFec()) 1 else 0
        val dtx = if (getOpusDtx()) 1 else 0
        val bitrateKbps = getOpusBitrateKbps()
        val lossPerc = getOpusPacketLossPerc()
        val complexity = getOpusComplexity()
        val cbr = if (getOpusCbr()) 1 else 0
        val stereo = if (getOpusStereo()) 1 else 0
        val voip = if (getOpusVoipMode()) 1 else 0

        try {
            if (complexity in 1..10) {
                Os.setenv("MS2_OPUS_COMPLEXITY", complexity.toString(), true)
            } else {
                Os.unsetenv("MS2_OPUS_COMPLEXITY")
            }
        } catch (_: Exception) {
        }

        val parts = mutableListOf(
            "useinbandfec=$fec",
            "usedtx=$dtx",
            "cbr=$cbr",
            "stereo=$stereo",
            "sprop-stereo=$stereo",
            "opus_voip=$voip",
            "packetlosspercentage=$lossPerc"
        )
        if (bitrateKbps > 0) {
            parts.add("maxaveragebitrate=${bitrateKbps.coerceIn(6, 510) * 1000}")
        }
        if (BuildConfig.OPUS_DRED_SUPPORTED) {
            val dred = if (getOpusDred()) 1 else 0
            parts.add("usedred=$dred")
            if (dred == 1) {
                val dur10ms = (getOpusDredDurationMs() / 10).coerceIn(1, 104)
                parts.add("dred_duration=$dur10ms")
            }
        }
        if (bw > 0) {
            parts.add("maxplaybackrate=$bw")
            parts.add("sprop-maxcapturerate=$bw")
        }
        val fmtp = parts.joinToString(";")
        c.audioPayloadTypes
            .filter { it.mimeType.equals("opus", ignoreCase = true) }
            .forEach { pt ->
                pt.recvFmtp = fmtp
                pt.sendFmtp = fmtp
            }
    }

    fun getCurrentCallStats(): CallStatsUi? {
        val c = core ?: return null
        val call = c.currentCall ?: c.calls.firstOrNull() ?: return null
        val aStats = call.audioStats
        val vStats = call.videoStats
        val aPt = call.currentParams.usedAudioPayloadType
        val vPt = call.currentParams.usedVideoPayloadType
        val enc = when (call.currentParams.mediaEncryption) {
            MediaEncryption.ZRTP -> "ZRTP"
            MediaEncryption.SRTP -> "SRTP"
            MediaEncryption.DTLS -> "DTLS"
            else -> "None"
        }
        return CallStatsUi(
            audioCodec = aPt?.let { I18n.tr("${it.mimeType.uppercase()} ${it.clockRate / 1000} кГц / ${it.channels} кан.") } ?: "—",
            audioFmtp = aPt?.recvFmtp ?: "",
            videoCodec = vPt?.let { I18n.tr("${it.mimeType.uppercase()} ${it.clockRate / 1000} кГц") } ?: "—",
            durationSec = getCurrentCallDurationSec(),
            rttMs = ((aStats?.roundTripDelay ?: 0f) * 1000f).coerceAtLeast(0f),
            rxLossPct = (aStats?.receiverLossRate ?: 0f).coerceAtLeast(0f),
            txLossPct = (aStats?.senderLossRate ?: 0f).coerceAtLeast(0f),
            jitterMs = ((aStats?.receiverInterarrivalJitter ?: 0f) * 1000f).coerceAtLeast(0f),
            jitterBufMs = (aStats?.jitterBufferSizeMs ?: 0f).coerceAtLeast(0f),
            audioDownKbps = (aStats?.downloadBandwidth ?: 0f).coerceAtLeast(0f),
            audioUpKbps = (aStats?.uploadBandwidth ?: 0f).coerceAtLeast(0f),
            videoDownKbps = (vStats?.downloadBandwidth ?: 0f).coerceAtLeast(0f),
            videoUpKbps = (vStats?.uploadBandwidth ?: 0f).coerceAtLeast(0f),
            iceState = aStats?.iceState?.name ?: "—",
            encryption = enc,
            zrtpCipher = aStats?.zrtpCipherAlgo ?: "",
            zrtpKeyAgreement = aStats?.zrtpKeyAgreementAlgo ?: "",
            zrtpPostQuantum = aStats?.isZrtpKeyAgreementAlgoPostQuantum == true
        )
    }

    fun setDefaultEncryption(enc: Int, mandatory: Boolean) {
        db.setSetting("default_encryption", enc.toString())
        db.setSetting("mandatory_encryption", if (mandatory) "1" else "0")
        val (mode, required) = mediaPolicy(null)
        core?.setMediaEncryption(mode)
        core?.isMediaEncryptionMandatory = required
    }

    private fun intToMediaEncryption(v: Int): MediaEncryption = when (v) {
        1 -> MediaEncryption.SRTP
        2 -> MediaEncryption.ZRTP
        3 -> MediaEncryption.DTLS
        else -> MediaEncryption.None
    }

    private fun buildCallUi(call: Call, state: Call.State): ActiveCallUi {
        val cid = call.callLog.callId ?: call.hashCode().toString()
        val uri = normalizeSipUri(call.remoteAddress.asStringUriOnly())
        val disp = call.remoteAddress.displayName ?: call.remoteAddress.username ?: ""
        val enc = call.currentParams.mediaEncryption
        val encName = when (enc) {
            MediaEncryption.ZRTP -> "ZRTP"
            MediaEncryption.SRTP -> "SRTP"
            MediaEncryption.DTLS -> "DTLS"
            else -> "None"
        }
        return ActiveCallUi(
            callId = cid,
            remoteUri = uri,
            remoteName = db.resolveName(uri, disp),
            direction = if (call.dir == Call.Dir.Incoming) "incoming" else "outgoing",
            state = state.name,
            hasVideo = call.currentParams.let {
                it.isVideoEnabled && it.videoDirection != MediaDirection.Inactive
            },
            remoteVideo = call.remoteParams?.isVideoEnabled == true,
            isPaused = state == Call.State.Paused || state == Call.State.Pausing,
            isMuted = core?.isMicEnabled == false,
            isSpeaker = speakerRequested || call.outputAudioDevice?.type == AudioDevice.Type.Speaker,
            cameraEnabled = call.isCameraEnabled,
            encryptionMode = encName,
            encrypted = enc != MediaEncryption.None,
            sasToken = call.authenticationToken ?: "",
            sasVerified = call.authenticationTokenVerified,
            durationSec = call.duration
        )
    }

    // Contacts & Flows
    fun saveContact(contact: Contact) {
        db.saveContact(contact)
        refreshAllFlows()
    }

    fun deleteContact(id: Long) {
        db.deleteContact(id)
        refreshAllFlows()
    }

    fun clearHistory() {
        db.clearCallHistory()
        refreshHistoryFlow()
    }

    fun refreshAllFlows() {
        refreshAccountsFlow()
        refreshHistoryFlow()
        refreshMessagesFlow()
        _contacts.value = db.listContacts()
    }

    private fun refreshAccountsFlow() {
        _accounts.value = db.listAccounts().map { a ->
            val st = regStatusMap[a.id]
            a.copy(regState = st?.first ?: "none", regMessage = st?.second ?: "")
        }
    }

    private fun refreshHistoryFlow() {
        _history.value = db.listCallHistory()
    }

    private val _messagesRevision = MutableStateFlow(0L)
    val messagesRevision: StateFlow<Long> = _messagesRevision.asStateFlow()

    private val _pendingChatTarget = MutableStateFlow<ConversationAddress?>(null)
    val pendingChatTarget: StateFlow<ConversationAddress?> = _pendingChatTarget.asStateFlow()

    fun requestOpenChat(peerUri: String, accountId: Long) {
        if (peerUri.isNotBlank()) {
            _pendingChatTarget.value = ConversationAddress(normalizeSipUri(peerUri), accountId)
        }
    }

    fun clearPendingChatTarget() {
        _pendingChatTarget.value = null
    }

    private fun refreshMessagesFlow() {
        _conversations.value = db.listConversations()
        _unreadCount.value = db.totalUnread()
        _messagesRevision.value = _messagesRevision.value + 1L
    }

    private fun notifyServiceStatus() {
        val accs = _accounts.value
        val okCnt = accs.count { it.regState == "ok" }
        val status = buildString {
            if (accs.isNotEmpty()) {
                append(I18n.tr("SIP: $okCnt/${accs.size} онлайн") + " • ")
            }
            append("IP: ${_localDirectUri.value}")
        }
        onStatusChanged?.invoke(status)
    }

    @Synchronized
    fun shutdown() {
        stopCallLimitTimer()
        stopRtcpAdaptiveLoop()
        releaseCallAudioFocus()
        if (audioDeviceCallbackRegistered) {
            try {
                audioManager.unregisterAudioDeviceCallback(audioDeviceCallback)
            } catch (_: Exception) {
            }
            audioDeviceCallbackRegistered = false
        }
        if (networkCallbackRegistered) {
            try {
                connectivityManager.unregisterNetworkCallback(networkCallback)
            } catch (_: Exception) {
            }
            networkCallbackRegistered = false
        }
        try {
            core?.let {
                it.calls.forEach { call -> call.terminate() }
                it.removeListener(listener)
                it.stop()
            }
        } catch (_: Exception) {
        }
        core = null
        _activeCall.value = null
        _incomingCall.value = null
    }
}
