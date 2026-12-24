package org.zphone.android.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.core.content.ContextCompat
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.Contacts
import androidx.compose.material.icons.filled.Dialpad
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.sp
import org.zphone.android.ZPhoneApp
import org.zphone.android.data.I18n
import org.zphone.android.sip.SipCoreManager
import org.zphone.android.sip.ZPhoneService

private val ZPhoneDarkColors = darkColorScheme(
    primary = Color(0xFF3584E4),
    secondary = Color(0xFF2EC27E),
    background = Color(0xFF12151C),
    surface = Color(0xFF1B1F29),
    surfaceVariant = Color(0xFF252A36),
    onBackground = Color(0xFFF0F2F5),
    onSurface = Color(0xFFF0F2F5)
)

class MainActivity : ComponentActivity() {

    private val permLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) {
        ZPhoneService.start(this)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            )
        }

        val sipManager = (application as ZPhoneApp).sipManager
        sipManager.ensureStarted()

        val isIncomingLaunch = sipManager.incomingCall.value != null ||
            intent?.action == ZPhoneService.ACTION_ACCEPT_AUDIO ||
            intent?.action == ZPhoneService.ACTION_ACCEPT_VIDEO

        handleCallActionIntent(intent, sipManager)

        val perms = mutableListOf(
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.CAMERA
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            perms.add(Manifest.permission.BLUETOOTH_CONNECT)
        }
        val missing = perms.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty() && !isIncomingLaunch) {
            permLauncher.launch(missing.toTypedArray())
        } else {
            ZPhoneService.start(this)
        }

        setContent {
            MaterialTheme(colorScheme = ZPhoneDarkColors) {
                ZPhoneRoot(sipManager)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val sipManager = (application as ZPhoneApp).sipManager
        handleCallActionIntent(intent, sipManager)
    }

    private fun handleCallActionIntent(intent: Intent?, sipManager: SipCoreManager) {
        when (intent?.action) {
            ZPhoneService.ACTION_ACCEPT_AUDIO -> {
                intent.action = null
                sipManager.acceptIncoming(withVideo = false)
            }
            ZPhoneService.ACTION_ACCEPT_VIDEO -> {
                intent.action = null
                sipManager.acceptIncoming(withVideo = true)
            }
            ZPhoneService.ACTION_DECLINE -> {
                intent.action = null
                sipManager.declineIncoming()
            }
            ZPhoneService.ACTION_OPEN_CHAT -> {
                val peerUri = intent.getStringExtra(ZPhoneService.EXTRA_PEER_URI) ?: ""
                val accountId = intent.getLongExtra(ZPhoneService.EXTRA_ACCOUNT_ID, 0L)
                intent.action = null
                if (peerUri.isNotBlank()) {
                    sipManager.requestOpenChat(peerUri, accountId)
                }
            }
        }
    }
}

@Composable
fun ZPhoneRoot(mgr: SipCoreManager) {
    var selectedTab by remember { mutableIntStateOf(0) }
    var openChatPeer by remember { mutableStateOf<String?>(null) }

    val activeCall by mgr.activeCall.collectAsState()
    val incomingCall by mgr.incomingCall.collectAsState()
    val unread by mgr.unreadCount.collectAsState()
    val pendingChat by mgr.pendingChatTarget.collectAsState()
    val appLang by I18n.lang.collectAsState()

    androidx.compose.runtime.LaunchedEffect(pendingChat) {
        if (pendingChat != null) {
            selectedTab = 1
        }
    }

    // Full-screen active call UI whenever a call is active (overlay second incoming call if any)
    if (activeCall != null && (incomingCall == null || incomingCall?.callId != activeCall?.callId)) {
        key(appLang) {
            Box(modifier = Modifier.fillMaxSize()) {
                CallScreen(mgr = mgr, call = activeCall!!)
                if (incomingCall != null) {
                    Box(modifier = Modifier.statusBarsPadding()) {
                        IncomingCallBanner(
                            call = incomingCall!!,
                            onAcceptAudio = { mgr.acceptIncoming(false) },
                            onAcceptVideo = { mgr.acceptIncoming(true) },
                            onDecline = { mgr.declineIncoming() }
                        )
                    }
                }
            }
        }
        return
    }

    key(appLang) {
    Scaffold(
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = selectedTab == 0,
                    onClick = { selectedTab = 0 },
                    icon = { Icon(Icons.Default.Dialpad, contentDescription = I18n.tr("Набор")) },
                    label = { Text(I18n.tr("Набор"), fontSize = 10.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis) }
                )
                NavigationBarItem(
                    selected = selectedTab == 1,
                    onClick = { selectedTab = 1 },
                    icon = {
                        BadgedBox(badge = {
                            if (unread > 0) Badge { Text(unread.toString()) }
                        }) {
                            Icon(Icons.Default.Chat, contentDescription = I18n.tr("Чаты"))
                        }
                    },
                    label = { Text(I18n.tr("Чаты"), fontSize = 10.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis) }
                )
                NavigationBarItem(
                    selected = selectedTab == 2,
                    onClick = { selectedTab = 2 },
                    icon = { Icon(Icons.Default.History, contentDescription = I18n.tr("История")) },
                    label = { Text(I18n.tr("История"), fontSize = 10.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis) }
                )
                NavigationBarItem(
                    selected = selectedTab == 3,
                    onClick = { selectedTab = 3 },
                    icon = { Icon(Icons.Default.Contacts, contentDescription = I18n.tr("Контакты")) },
                    label = { Text(I18n.tr("Контакты"), fontSize = 10.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis) }
                )
                NavigationBarItem(
                    selected = selectedTab == 4,
                    onClick = { selectedTab = 4 },
                    icon = { Icon(Icons.Default.Settings, contentDescription = I18n.tr("Настройки")) },
                    label = { Text(I18n.tr("Настройки"), fontSize = 10.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis) }
                )
            }
        }
    ) { pad ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(pad)
                .consumeWindowInsets(pad)
                .imePadding()
        ) {
            if (incomingCall != null) {
                IncomingCallBanner(
                    call = incomingCall!!,
                    onAcceptAudio = { mgr.acceptIncoming(false) },
                    onAcceptVideo = { mgr.acceptIncoming(true) },
                    onDecline = { mgr.declineIncoming() }
                )
            }
            Box(modifier = Modifier.weight(1f)) {
                when (selectedTab) {
                    0 -> DialerScreen(
                        mgr = mgr,
                        onOpenChat = { peer ->
                            openChatPeer = peer
                            selectedTab = 1
                        }
                    )
                    1 -> ChatScreen(
                        mgr = mgr,
                        initialPeer = openChatPeer,
                        onClearInitial = { openChatPeer = null }
                    )
                    2 -> HistoryScreen(
                        mgr = mgr,
                        onOpenChat = { peer ->
                            openChatPeer = peer
                            selectedTab = 1
                        }
                    )
                    3 -> ContactsScreen(
                        mgr = mgr,
                        onOpenChat = { peer ->
                            openChatPeer = peer
                            selectedTab = 1
                        }
                    )
                    4 -> SettingsScreen(mgr = mgr)
                }
            }
        }
    }
    }
}
