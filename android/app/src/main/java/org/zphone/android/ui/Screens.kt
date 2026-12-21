package org.zphone.android.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.view.TextureView
import android.widget.Toast
import androidx.core.content.FileProvider
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Backspace
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.CallEnd
import androidx.compose.material.icons.filled.Cameraswitch
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Dialpad
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.MicOff
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PersonAdd
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Send
import androidx.compose.material.icons.filled.Videocam
import androidx.compose.material.icons.filled.VideocamOff
import androidx.compose.material.icons.filled.VolumeUp
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import org.zphone.android.BuildConfig
import org.zphone.android.data.ActiveCallUi
import org.zphone.android.data.CallStatsUi
import org.zphone.android.data.Contact
import org.zphone.android.data.SipAccount
import org.zphone.android.data.formatDuration
import org.zphone.android.data.normalizeSipUri
import org.zphone.android.sip.SipCoreManager
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private val DIALPAD = listOf(
    listOf("1" to "", "2" to "ABC", "3" to "DEF"),
    listOf("4" to "GHI", "5" to "JKL", "6" to "MNO"),
    listOf("7" to "PQRS", "8" to "TUV", "9" to "WXYZ"),
    listOf("*" to "", "0" to "+", "#" to "")
)

@Composable
fun IncomingCallBanner(
    call: ActiveCallUi,
    onAcceptAudio: () -> Unit,
    onAcceptVideo: () -> Unit,
    onDecline: () -> Unit
) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(8.dp),
        colors = CardDefaults.cardColors(containerColor = Color(0xFF1B4332))
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Text(
                text = if (call.remoteVideo) "Входящий видеозвонок" else "Входящий звонок",
                fontWeight = FontWeight.Bold,
                color = Color.White
            )
            Text(text = "${call.remoteName} (${call.remoteUri})", color = Color(0xFFD8F3DC), fontSize = 13.sp)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = onAcceptAudio,
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF26A269))
                ) { Text("Ответить") }
                Button(onClick = onAcceptVideo) { Text("Видео") }
                Button(
                    onClick = onDecline,
                    colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFE01B24))
                ) { Text("Отклонить") }
            }
        }
    }
}

// ============================================================================
// 1. DIALER SCREEN (with Direct IP address badge & sleek circular keypad)
// ============================================================================
@Composable
fun DialerScreen(mgr: SipCoreManager, onOpenChat: (String) -> Unit) {
    val ctx = LocalContext.current
    val accounts by mgr.accounts.collectAsState()
    val localDirect by mgr.localDirectUri.collectAsState()
    val lastCallStatus by mgr.lastCallStatus.collectAsState()
    var target by remember { mutableStateOf("") }

    LaunchedEffect(Unit) {
        mgr.refreshLocalDirectUri()
    }

    val enabledAccounts = accounts.filter { it.enabled }
    val defAcc = enabledAccounts.firstOrNull { it.isDefault } ?: enabledAccounts.firstOrNull()
    val statusColor = when (defAcc?.regState) {
        "ok" -> Color(0xFF2EC27E)
        "progress" -> Color(0xFFE5A50A)
        "failed" -> Color(0xFFE01B24)
        else -> Color(0xFF77767B)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        // Account & Direct-IP status card
        Card(
            modifier = Modifier.fillMaxWidth(),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)
        ) {
            Column(modifier = Modifier.padding(12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(10.dp)
                            .clip(CircleShape)
                            .background(statusColor)
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(
                        text = defAcc?.let { "${it.displayName.ifBlank { it.aor }} (${it.regState})" }
                            ?: "Без SIP-сервера (прямые звонки по IP)",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium
                    )
                }
                Spacer(Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Text(
                        text = "Прямой IP: $localDirect",
                        fontSize = 12.sp,
                        fontFamily = FontFamily.Monospace,
                        color = Color(0xFF9AA4B2)
                    )
                    IconButton(
                        onClick = {
                            val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                            cm.setPrimaryClip(ClipData.newPlainText("SIP URI", localDirect))
                            Toast.makeText(ctx, "Скопировано: $localDirect", Toast.LENGTH_SHORT).show()
                        },
                        modifier = Modifier.size(28.dp)
                    ) {
                        Icon(Icons.Default.ContentCopy, contentDescription = "Копировать", modifier = Modifier.size(16.dp))
                    }
                }
                if (lastCallStatus.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = lastCallStatus,
                        fontSize = 12.sp,
                        color = Color(0xFFFF6B6B)
                    )
                }
            }
        }

        Spacer(Modifier.height(16.dp))

        // Target input
        OutlinedTextField(
            value = target,
            onValueChange = { target = it },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            placeholder = { Text("Номер, sip:user@domain или IP", fontSize = 13.sp, maxLines = 1) },
            trailingIcon = {
                if (target.isNotEmpty()) {
                    IconButton(onClick = { target = target.dropLast(1) }) {
                        Icon(Icons.Default.Backspace, contentDescription = "Стереть")
                    }
                }
            },
            shape = RoundedCornerShape(16.dp)
        )

        Spacer(Modifier.height(18.dp))

        // Circular 4x3 keypad
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            for (row in DIALPAD) {
                Row(horizontalArrangement = Arrangement.spacedBy(18.dp)) {
                    for ((digit, letters) in row) {
                        Surface(
                            modifier = Modifier
                                .size(72.dp)
                                .clip(CircleShape)
                                .clickable { target += digit },
                            shape = CircleShape,
                            color = MaterialTheme.colorScheme.surfaceVariant
                        ) {
                            Column(
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.Center
                            ) {
                                Text(digit, fontSize = 22.sp, fontWeight = FontWeight.Bold)
                                if (letters.isNotEmpty()) {
                                    Text(letters, fontSize = 10.sp, color = Color(0xFF9AA4B2))
                                }
                            }
                        }
                    }
                }
            }
        }

        Spacer(Modifier.height(22.dp))

        // Call action dock
        Row(
            horizontalArrangement = Arrangement.spacedBy(22.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            FilledIconButton(
                onClick = {
                    if (target.isNotBlank()) onOpenChat(target.trim())
                },
                modifier = Modifier.size(54.dp),
                colors = IconButtonDefaults.filledIconButtonColors(
                    containerColor = MaterialTheme.colorScheme.surfaceVariant
                )
            ) {
                Icon(Icons.Default.Chat, contentDescription = "SIP сообщение")
            }

            FilledIconButton(
                onClick = {
                    if (target.isNotBlank()) mgr.makeCall(target.trim(), withVideo = false)
                },
                modifier = Modifier.size(68.dp),
                colors = IconButtonDefaults.filledIconButtonColors(
                    containerColor = Color(0xFF26A269),
                    contentColor = Color.White
                )
            ) {
                Icon(Icons.Default.Call, contentDescription = "Позвонить", modifier = Modifier.size(30.dp))
            }

            FilledIconButton(
                onClick = {
                    if (target.isNotBlank()) mgr.makeCall(target.trim(), withVideo = true)
                },
                modifier = Modifier.size(54.dp),
                colors = IconButtonDefaults.filledIconButtonColors(
                    containerColor = Color(0xFF1C71D8),
                    contentColor = Color.White
                )
            ) {
                Icon(Icons.Default.Videocam, contentDescription = "Видеозвонок")
            }
        }
    }
}

// ============================================================================
// 2. ACTIVE CALL SCREEN (Video + PiP + ZRTP SAS + Controls)
// ============================================================================
@Composable
fun CallScreen(mgr: SipCoreManager, call: ActiveCallUi) {
    var showDtmf by remember { mutableStateOf(false) }
    var dtmfBuffer by remember(call.callId) { mutableStateOf("") }
    var showTransfer by remember { mutableStateOf(false) }
    var showStats by remember { mutableStateOf(false) }
    var stats by remember { mutableStateOf<CallStatsUi?>(null) }
    var elapsed by remember(call.callId) { mutableIntStateOf(call.durationSec) }
    val remainingLimitSec by mgr.remainingCallLimitSec.collectAsState()

    LaunchedEffect(call.callId, call.state, showStats) {
        while (call.state == "StreamsRunning" || call.state == "Connected") {
            if (showStats) {
                stats = mgr.getCurrentCallStats()
            }
            delay(1000)
            elapsed += 1
        }
    }

    var remoteTex by remember { mutableStateOf<TextureView?>(null) }
    var previewTex by remember { mutableStateOf<TextureView?>(null) }

    DisposableEffect(remoteTex, previewTex) {
        if (remoteTex != null || previewTex != null) {
            mgr.attachVideoViews(remoteTex, previewTex)
        }
        onDispose {
            mgr.attachVideoViews(null, null)
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color(0xFF0E1015))
    ) {
        if (call.hasVideo || call.remoteVideo) {
            AndroidView(
                factory = { ctx -> TextureView(ctx).also { remoteTex = it } },
                modifier = Modifier.fillMaxSize()
            )
            Box(
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .padding(end = 16.dp, bottom = 130.dp)
                    .size(110.dp, 150.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(Color.Black)
            ) {
                AndroidView(
                    factory = { ctx -> TextureView(ctx).also { previewTex = it } },
                    modifier = Modifier.fillMaxSize()
                )
            }
        } else {
            Column(
                modifier = Modifier.align(Alignment.Center),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(call.remoteName, fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Color.White)
                Spacer(Modifier.height(6.dp))
                Text(call.remoteUri, fontSize = 14.sp, color = Color(0xFF9AA4B2))
                Spacer(Modifier.height(8.dp))
                Text(
                    "${call.state} • ${formatDuration(maxOf(elapsed, call.durationSec))}",
                    fontSize = 15.sp,
                    color = Color(0xFFD0D7E2)
                )
                if (remainingLimitSec != null) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "Лимит Opus DRED: осталось $remainingLimitSec сек",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = Color(0xFFFFD166)
                    )
                }
            }
        }

        // Top ZRTP SAS Card
        Card(
            modifier = Modifier
                .align(Alignment.TopCenter)
                .statusBarsPadding()
                .fillMaxWidth()
                .padding(12.dp),
            colors = CardDefaults.cardColors(
                containerColor = when {
                    call.encryptionMode == "ZRTP" && call.sasVerified -> Color(0xDD1B5E3C)
                    call.encryptionMode == "ZRTP" -> Color(0xDD6D4C00)
                    call.encrypted -> Color(0xDD1B5E3C)
                    else -> Color(0xCC22262F)
                }
            )
        ) {
            Row(
                modifier = Modifier.padding(10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Icon(Icons.Default.Lock, contentDescription = null, tint = Color.White)
                Spacer(Modifier.width(8.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = when {
                            call.encryptionMode == "ZRTP" && call.sasVerified -> "ZRTP подтверждён"
                            call.encryptionMode == "ZRTP" -> "ZRTP — сверьте SAS"
                            call.encrypted -> "Шифрование: ${call.encryptionMode}"
                            else -> "Без шифрования"
                        },
                        color = Color.White,
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp
                    )
                    if (call.sasToken.isNotBlank()) {
                        Text(
                            text = "SAS: ${call.sasToken}",
                            color = Color.White,
                            fontFamily = FontFamily.Monospace,
                            fontWeight = FontWeight.ExtraBold,
                            fontSize = 16.sp
                        )
                    }
                }
                if (call.encryptionMode == "ZRTP" && call.sasToken.isNotBlank()) {
                    TextButton(onClick = { mgr.setZrtpVerified(!call.sasVerified) }) {
                        Text(if (call.sasVerified) "Сбросить" else "Подтвердить", color = Color.White)
                    }
                }
            }
        }

        // Bottom controls
        Column(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .background(Color(0xCC12151C))
                .navigationBarsPadding()
                .padding(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            if (showDtmf) {
                val dtmfRows = listOf(
                    listOf('1', '2', '3', 'A'),
                    listOf('4', '5', '6', 'B'),
                    listOf('7', '8', '9', 'C'),
                    listOf('*', '0', '#', 'D')
                )
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    if (dtmfBuffer.isNotEmpty()) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text(
                                "DTMF: $dtmfBuffer",
                                color = Color(0xFFD0D7E2),
                                fontSize = 13.sp,
                                fontFamily = FontFamily.Monospace,
                                maxLines = 1
                            )
                            TextButton(onClick = { dtmfBuffer = "" }) {
                                Text("Очистить", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                            }
                        }
                    }
                    dtmfRows.forEach { row ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            row.forEach { ch ->
                                val isLetter = ch in 'A'..'D'
                                Button(
                                    onClick = {
                                        mgr.sendDtmf(ch)
                                        dtmfBuffer = (dtmfBuffer + ch).takeLast(24)
                                    },
                                    modifier = Modifier
                                        .weight(1f)
                                        .height(44.dp),
                                    shape = RoundedCornerShape(10.dp),
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = if (isLetter) Color(0xFF283449) else Color(0xFF252A34),
                                        contentColor = if (isLetter) Color(0xFF8AB4F8) else Color.White
                                    )
                                ) {
                                    Text(
                                        ch.toString(),
                                        fontSize = 17.sp,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                            }
                        }
                    }
                }
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceEvenly,
                verticalAlignment = Alignment.CenterVertically
            ) {
                IconButton(onClick = { mgr.toggleMute() }) {
                    Icon(
                        if (call.isMuted) Icons.Default.MicOff else Icons.Default.Mic,
                        contentDescription = "Микрофон",
                        tint = if (call.isMuted) Color(0xFFFF6B6B) else Color.White
                    )
                }
                IconButton(onClick = { mgr.toggleSpeaker() }) {
                    Icon(
                        Icons.Default.VolumeUp,
                        contentDescription = "Громкая связь",
                        tint = if (call.isSpeaker) Color(0xFF3584E4) else Color.White
                    )
                }
                IconButton(onClick = { mgr.toggleVideo() }) {
                    Icon(
                        if (call.hasVideo) Icons.Default.Videocam else Icons.Default.VideocamOff,
                        contentDescription = "Видео",
                        tint = if (call.hasVideo) Color(0xFF2EC27E) else Color.White
                    )
                }
                if (call.hasVideo) {
                    IconButton(onClick = { mgr.switchCamera() }) {
                        Icon(Icons.Default.Cameraswitch, contentDescription = "Сменить камеру", tint = Color.White)
                    }
                }
                IconButton(onClick = { mgr.toggleHold() }) {
                    Icon(
                        if (call.isPaused) Icons.Default.PlayArrow else Icons.Default.Pause,
                        contentDescription = "Удержание",
                        tint = if (call.isPaused) Color(0xFFF5C211) else Color.White
                    )
                }
                IconButton(onClick = { showDtmf = !showDtmf }) {
                    Icon(
                        Icons.Default.Dialpad,
                        contentDescription = "DTMF",
                        tint = if (showDtmf) Color(0xFF3584E4) else Color.White
                    )
                }
                IconButton(onClick = {
                    showStats = !showStats
                    if (showStats) stats = mgr.getCurrentCallStats()
                }) {
                    Icon(
                        Icons.Default.Info,
                        contentDescription = "Статистика звонка",
                        tint = if (showStats) Color(0xFF3584E4) else Color.White
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(16.dp), verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = { showTransfer = true }) { Text("Перевод") }
                FilledIconButton(
                    onClick = { mgr.hangupCurrent() },
                    modifier = Modifier.size(62.dp),
                    colors = IconButtonDefaults.filledIconButtonColors(
                        containerColor = Color(0xFFE01B24),
                        contentColor = Color.White
                    )
                ) {
                    Icon(Icons.Default.CallEnd, contentDescription = "Завершить", modifier = Modifier.size(28.dp))
                }
            }
        }
    }

    if (showStats) {
        val s = stats ?: mgr.getCurrentCallStats()
        AlertDialog(
            onDismissRequest = { showStats = false },
            title = { Text("Статистика звонка") },
            text = {
                if (s == null) {
                    Text("Нет данных статистики")
                } else {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("Длительность: ${formatDuration(maxOf(elapsed, s.durationSec))}", fontSize = 13.sp)
                        Text("Аудиокодек: ${s.audioCodec}", fontSize = 13.sp, fontWeight = FontWeight.Medium)
                        if (s.audioFmtp.isNotBlank()) {
                            Text("FMTP: ${s.audioFmtp}", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                        }
                        if (call.hasVideo || call.remoteVideo) {
                            Text("Видеокодек: ${s.videoCodec}", fontSize = 13.sp)
                        }
                        HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
                        Text("RTT (задержка): %.1f мс".format(s.rttMs), fontSize = 13.sp)
                        Text("Jitter: %.1f мс (буфер %.0f мс)".format(s.jitterMs, s.jitterBufMs), fontSize = 13.sp)
                        Text("Потери пакетов: ↓%.1f%% / ↑%.1f%%".format(s.rxLossPct, s.txLossPct), fontSize = 13.sp)
                        Text("Аудио битрейт: ↓%.1f / ↑%.1f кбит/с".format(s.audioDownKbps, s.audioUpKbps), fontSize = 13.sp)
                        if (call.hasVideo || call.remoteVideo) {
                            Text("Видео битрейт: ↓%.1f / ↑%.1f кбит/с".format(s.videoDownKbps, s.videoUpKbps), fontSize = 13.sp)
                        }
                        HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
                        Text("Шифрование: ${s.encryption}", fontSize = 13.sp)
                        if (s.zrtpCipher.isNotBlank() || s.zrtpKeyAgreement.isNotBlank()) {
                            Text("ZRTP: ${s.zrtpCipher} / ${s.zrtpKeyAgreement}${if (s.zrtpPostQuantum) " (PQ)" else ""}", fontSize = 12.sp)
                        }
                        Text("ICE: ${s.iceState}", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showStats = false }) { Text("Закрыть") }
            }
        )
    }

    if (showTransfer) {
        var xferTarget by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showTransfer = false },
            title = { Text("Перевод звонка") },
            text = {
                OutlinedTextField(
                    value = xferTarget,
                    onValueChange = { xferTarget = it },
                    placeholder = { Text("sip:user@domain или 102") },
                    singleLine = true
                )
            },
            confirmButton = {
                Button(onClick = {
                    if (xferTarget.isNotBlank()) mgr.blindTransfer(xferTarget.trim())
                    showTransfer = false
                }) { Text("Перевести") }
            },
            dismissButton = {
                TextButton(onClick = { showTransfer = false }) { Text("Отмена") }
            }
        )
    }
}

// ============================================================================
// 3. SIP MESSAGE CHAT SCREEN
// ============================================================================
@Composable
fun ChatScreen(mgr: SipCoreManager, initialPeer: String?, onClearInitial: () -> Unit) {
    val conversations by mgr.conversations.collectAsState()
    var activePeer by remember { mutableStateOf<String?>(null) }
    var showNewDialog by remember { mutableStateOf(false) }

    LaunchedEffect(initialPeer) {
        if (!initialPeer.isNullOrBlank()) {
            val defDom = mgr.accounts.value.firstOrNull { it.isDefault }?.domain ?: ""
            val norm = normalizeSipUri(initialPeer, defDom)
            activePeer = norm
            mgr.markRead(norm)
            onClearInitial()
        }
    }

    if (activePeer != null) {
        val peer = activePeer!!
        var draft by remember { mutableStateOf("") }
        val msgs = remember(conversations, peer) { mgr.db.getMessages(peer) }
        val fmt = remember { SimpleDateFormat("HH:mm", Locale.getDefault()) }

        Column(modifier = Modifier.fillMaxSize().padding(10.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                TextButton(onClick = { activePeer = null }) { Text("← Назад") }
                Text(mgr.db.resolveName(peer), fontWeight = FontWeight.Bold)
                IconButton(onClick = { mgr.makeCall(peer, false) }) {
                    Icon(Icons.Default.Call, contentDescription = "Позвонить")
                }
            }
            HorizontalDivider()
            LazyColumn(
                modifier = Modifier.weight(1f).fillMaxWidth().padding(vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                items(msgs) { m ->
                    val isOut = m.direction == "out"
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = if (isOut) Arrangement.End else Arrangement.Start
                    ) {
                        Card(
                            colors = CardDefaults.cardColors(
                                containerColor = if (isOut) Color(0xFF1C71D8) else MaterialTheme.colorScheme.surfaceVariant
                            )
                        ) {
                            Column(modifier = Modifier.padding(10.dp)) {
                                Text(m.body, color = Color.White)
                                Text(
                                    fmt.format(Date(m.timestamp * 1000L)),
                                    fontSize = 10.sp,
                                    color = Color(0xCCD0D7E2),
                                    textAlign = TextAlign.End
                                )
                            }
                        }
                    }
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = draft,
                    onValueChange = { draft = it },
                    modifier = Modifier.weight(1f),
                    placeholder = { Text("SIP MESSAGE...") },
                    singleLine = true
                )
                Spacer(Modifier.width(6.dp))
                IconButton(onClick = {
                    if (draft.isNotBlank()) {
                        mgr.sendSipMessage(peer, draft)
                        draft = ""
                    }
                }) {
                    Icon(Icons.Default.Send, contentDescription = "Отправить")
                }
            }
        }
        return
    }

    Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("SIP Сообщения", fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Button(onClick = { showNewDialog = true }) {
                Icon(Icons.Default.Add, contentDescription = null)
                Spacer(Modifier.width(4.dp))
                Text("Новый чат")
            }
        }
        Spacer(Modifier.height(8.dp))
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(conversations) { c ->
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable {
                            activePeer = c.peerUri
                            mgr.markRead(c.peerUri)
                        }
                ) {
                    Row(
                        modifier = Modifier.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(c.peerName, fontWeight = FontWeight.Bold)
                            Text(c.lastBody, fontSize = 13.sp, color = Color(0xFF9AA4B2), maxLines = 1)
                        }
                        if (c.unreadCount > 0) {
                            Text(
                                "${c.unreadCount}",
                                color = Color.White,
                                modifier = Modifier
                                    .clip(CircleShape)
                                    .background(Color(0xFF3584E4))
                                    .padding(horizontal = 8.dp, vertical = 2.dp)
                            )
                        }
                    }
                }
            }
        }
    }

    if (showNewDialog) {
        var peerInput by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showNewDialog = false },
            title = { Text("Новый SIP-чат") },
            text = {
                OutlinedTextField(
                    value = peerInput,
                    onValueChange = { peerInput = it },
                    placeholder = { Text("sip:alice@domain или 192.168.1.50:5060") },
                    singleLine = true
                )
            },
            confirmButton = {
                Button(onClick = {
                    if (peerInput.isNotBlank()) {
                        val defDom = mgr.accounts.value.firstOrNull { it.isDefault }?.domain ?: ""
                        activePeer = normalizeSipUri(peerInput.trim(), defDom)
                    }
                    showNewDialog = false
                }) { Text("Открыть") }
            },
            dismissButton = { TextButton(onClick = { showNewDialog = false }) { Text("Отмена") } }
        )
    }
}

// ============================================================================
// 4. CALL HISTORY SCREEN
// ============================================================================
@Composable
fun HistoryScreen(mgr: SipCoreManager, onOpenChat: (String) -> Unit) {
    val ctx = LocalContext.current
    val history by mgr.history.collectAsState()
    val fmt = remember { SimpleDateFormat("dd.MM HH:mm", Locale.getDefault()) }
    var saveContactPrefill by remember { mutableStateOf<Pair<String, String>?>(null) }

    Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("История звонков", fontSize = 20.sp, fontWeight = FontWeight.Bold)
            TextButton(onClick = { mgr.clearHistory() }) { Text("Очистить") }
        }
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(history) { r ->
                Card(modifier = Modifier.fillMaxWidth()) {
                    Row(
                        modifier = Modifier.padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            val arrow = if (r.direction == "incoming") "↙" else "↗"
                            Text("$arrow ${r.remoteName}", fontWeight = FontWeight.Bold, fontSize = 14.sp)
                            val enc = if (r.encryption != "None") " • ${r.encryption}${if (r.zrtpVerified) " ✓" else ""}" else ""
                            Text(
                                "${fmt.format(Date(r.startedAt * 1000L))} • ${formatDuration(r.durationSec)}$enc",
                                fontSize = 11.sp,
                                color = if (r.status == "missed") Color(0xFFFF6B6B) else Color(0xFF9AA4B2)
                            )
                        }
                        IconButton(onClick = { mgr.makeCall(r.remoteUri, false) }, modifier = Modifier.size(36.dp)) {
                            Icon(Icons.Default.Call, contentDescription = "Позвонить", modifier = Modifier.size(20.dp))
                        }
                        IconButton(onClick = { mgr.makeCall(r.remoteUri, true) }, modifier = Modifier.size(36.dp)) {
                            Icon(Icons.Default.Videocam, contentDescription = "Видео", modifier = Modifier.size(20.dp))
                        }
                        IconButton(onClick = { onOpenChat(r.remoteUri) }, modifier = Modifier.size(36.dp)) {
                            Icon(Icons.Default.Chat, contentDescription = "Чат", modifier = Modifier.size(20.dp))
                        }
                        IconButton(
                            onClick = { saveContactPrefill = r.remoteName to r.remoteUri },
                            modifier = Modifier.size(36.dp)
                        ) {
                            Icon(Icons.Default.PersonAdd, contentDescription = "Сохранить в контакты", modifier = Modifier.size(20.dp))
                        }
                    }
                }
            }
        }
    }

    saveContactPrefill?.let { (prefillName, prefillUri) ->
        var name by remember(prefillName, prefillUri) { mutableStateOf(prefillName) }
        var uri by remember(prefillName, prefillUri) { mutableStateOf(prefillUri) }
        AlertDialog(
            onDismissRequest = { saveContactPrefill = null },
            title = { Text("Сохранить в контакты") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Имя") }, singleLine = true)
                    OutlinedTextField(value = uri, onValueChange = { uri = it }, label = { Text("SIP URI или IP:порт") }, singleLine = true)
                }
            },
            confirmButton = {
                Button(onClick = {
                    if (name.isNotBlank() && uri.isNotBlank()) {
                        mgr.saveContact(Contact(name = name.trim(), sipUri = uri.trim()))
                        Toast.makeText(ctx, "Контакт сохранён", Toast.LENGTH_SHORT).show()
                        saveContactPrefill = null
                    }
                }) { Text("Сохранить") }
            },
            dismissButton = { TextButton(onClick = { saveContactPrefill = null }) { Text("Отмена") } }
        )
    }
}

// ============================================================================
// 5. CONTACTS SCREEN
// ============================================================================
@Composable
fun ContactsScreen(mgr: SipCoreManager, onOpenChat: (String) -> Unit) {
    val contacts by mgr.contacts.collectAsState()
    var showAdd by remember { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("Контакты", fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Button(onClick = { showAdd = true }) {
                Icon(Icons.Default.Add, contentDescription = null)
                Spacer(Modifier.width(4.dp))
                Text("Добавить")
            }
        }
        Spacer(Modifier.height(8.dp))
        LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            items(contacts) { c ->
                Card(modifier = Modifier.fillMaxWidth()) {
                    Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(c.name, fontWeight = FontWeight.Bold)
                            Text(c.sipUri, fontSize = 12.sp, color = Color(0xFF9AA4B2))
                        }
                        IconButton(onClick = { mgr.makeCall(c.sipUri, false) }) {
                            Icon(Icons.Default.Call, contentDescription = "Позвонить")
                        }
                        IconButton(onClick = { mgr.makeCall(c.sipUri, true) }) {
                            Icon(Icons.Default.Videocam, contentDescription = "Видео")
                        }
                        IconButton(onClick = { onOpenChat(c.sipUri) }) {
                            Icon(Icons.Default.Chat, contentDescription = "Чат")
                        }
                        IconButton(onClick = { mgr.deleteContact(c.id) }) {
                            Icon(Icons.Default.Delete, contentDescription = "Удалить")
                        }
                    }
                }
            }
        }
    }

    if (showAdd) {
        var name by remember { mutableStateOf("") }
        var uri by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showAdd = false },
            title = { Text("Новый контакт") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Имя") }, singleLine = true)
                    OutlinedTextField(
                        value = uri,
                        onValueChange = { uri = it },
                        label = { Text("SIP URI или IP:порт") },
                        singleLine = true
                    )
                }
            },
            confirmButton = {
                Button(onClick = {
                    if (name.isNotBlank() && uri.isNotBlank()) {
                        mgr.saveContact(Contact(name = name, sipUri = uri))
                        showAdd = false
                    }
                }) { Text("Сохранить") }
            },
            dismissButton = { TextButton(onClick = { showAdd = false }) { Text("Отмена") } }
        )
    }
}

// ============================================================================
// 6. SETTINGS SCREEN (SIP Accounts + Direct IP Port + ZRTP + Codecs)
// ============================================================================
@Composable
fun SettingsScreen(mgr: SipCoreManager) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val accounts by mgr.accounts.collectAsState()
    val localDirect by mgr.localDirectUri.collectAsState()
    var editingAccount by remember { mutableStateOf<SipAccount?>(null) }
    var showAccountDialog by remember { mutableStateOf(false) }
    var localPortText by remember { mutableStateOf(mgr.getLocalSipPort().toString()) }
    var mandatoryEnc by remember { mutableStateOf(mgr.db.getSetting("mandatory_encryption", "0") == "1") }
    var uploadPtimeText by remember { mutableStateOf(mgr.getUploadPtime().toString()) }
    var downloadPtimeText by remember { mutableStateOf(mgr.getDownloadPtime().toString()) }
    var opusBandwidth by remember { mutableIntStateOf(mgr.getOpusBandwidth()) }
    var opusFec by remember { mutableStateOf(mgr.getOpusFec()) }
    var opusDtx by remember { mutableStateOf(mgr.getOpusDtx()) }
    var opusDred by remember { mutableStateOf(mgr.getOpusDred()) }
    var showDredPremiumDialog by remember { mutableStateOf(false) }
    var opusDredDurationMs by remember { mutableIntStateOf(mgr.getOpusDredDurationMs()) }
    var opusDredDurationText by remember { mutableStateOf(mgr.getOpusDredDurationMs().toString()) }
    var opusBitrateKbps by remember { mutableIntStateOf(mgr.getOpusBitrateKbps()) }
    var opusBitrateText by remember { mutableStateOf(mgr.getOpusBitrateKbps().toString()) }
    var opusPacketLossPerc by remember { mutableIntStateOf(mgr.getOpusPacketLossPerc()) }
    var opusPacketLossText by remember { mutableStateOf(mgr.getOpusPacketLossPerc().toString()) }
    var opusComplexity by remember { mutableIntStateOf(mgr.getOpusComplexity()) }
    var opusComplexityText by remember { mutableStateOf(if (mgr.getOpusComplexity() in 1..10) mgr.getOpusComplexity().toString() else "0") }
    var opusCbr by remember { mutableStateOf(mgr.getOpusCbr()) }
    var opusStereo by remember { mutableStateOf(mgr.getOpusStereo()) }
    var opusVoipMode by remember { mutableStateOf(mgr.getOpusVoipMode()) }
    var opusDynamicDred by remember { mutableStateOf(mgr.getOpusDynamicDred()) }
    var opusAutoLoss by remember { mutableStateOf(mgr.getOpusAutoLoss()) }

    fun applyOpusSettings() {
        mgr.setOpusParams(
            bandwidthHz = opusBandwidth,
            useFec = opusFec,
            useDtx = opusDtx,
            useDred = opusDred,
            dredDurationMs = opusDredDurationMs,
            bitrateKbps = opusBitrateKbps,
            packetLossPerc = opusPacketLossPerc,
            complexity = opusComplexity,
            useCbr = opusCbr,
            useStereo = opusStereo,
            voipMode = opusVoipMode,
            dynamicDred = opusDynamicDred,
            autoLoss = opusAutoLoss
        )
    }
    var audioCodecs by remember { mutableStateOf(mgr.getCodecs(false)) }
    var videoCodecs by remember { mutableStateOf(mgr.getCodecs(true)) }

    var updateCheckEnabled by remember { mutableStateOf(mgr.db.getSetting("update_check_enabled", "1") == "1") }
    var updateStatus by remember { mutableStateOf("") }
    var updateDownloadUrl by remember { mutableStateOf("") }
    var updateApkUrl by remember { mutableStateOf("") }
    var updateApkName by remember { mutableStateOf("") }
    var updateTag by remember { mutableStateOf("") }
    var checkingUpdates by remember { mutableStateOf(false) }
    var downloadingUpdate by remember { mutableStateOf(false) }
    var downloadProgress by remember { mutableStateOf(0f) }
    var downloadedApkFile by remember { mutableStateOf<File?>(null) }
    val licenseUnlocked by mgr.licenseUnlocked.collectAsState()
    val deviceIdFormatted = remember { mgr.getDeviceIdFormatted() }
    var activationKeyInput by remember { mutableStateOf("") }
    var activationFeedback by remember { mutableStateOf("") }
    val currentVersion = remember {
        try {
            ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionName ?: "1.2.20"
        } catch (_: Exception) {
            "1.2.20"
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text("Настройки ZPhone", fontSize = 20.sp, fontWeight = FontWeight.Bold)

        // Direct IP section
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Прямые звонки по IP (P2P)", fontWeight = FontWeight.Bold)
                Text("Ваш адрес для входящих: $localDirect", fontSize = 13.sp, fontFamily = FontFamily.Monospace)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = localPortText,
                        onValueChange = { localPortText = it.filter { ch -> ch.isDigit() } },
                        label = { Text("Локальный SIP-порт (0 = авто)") },
                        modifier = Modifier.weight(1f),
                        singleLine = true
                    )
                    Button(onClick = {
                        mgr.setLocalSipPort(localPortText.toIntOrNull() ?: 5060)
                    }) { Text("Применить") }
                }
            }
        }

        // SIP accounts section
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("SIP-аккаунты", fontWeight = FontWeight.Bold)
                    Button(onClick = {
                        editingAccount = null
                        showAccountDialog = true
                    }) { Text("+ Аккаунт") }
                }
                if (accounts.isEmpty()) {
                    Text("Аккаунты не добавлены (работают прямые звонки по IP).", fontSize = 13.sp, color = Color(0xFF9AA4B2))
                } else {
                    accounts.forEach { acc ->
                        val encLbl = when (acc.encryption) {
                            1 -> "SRTP"
                            2 -> "ZRTP"
                            3 -> "DTLS"
                            else -> "Нет"
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Switch(
                                checked = acc.enabled,
                                onCheckedChange = { enabled -> mgr.setAccountEnabled(acc.id, enabled) }
                            )
                            Spacer(Modifier.width(8.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                val portStr = if (acc.port > 0) ":${acc.port}" else " (SRV)"
                                Text(
                                    "${acc.displayName.ifBlank { acc.username }} — ${acc.aor}",
                                    fontWeight = FontWeight.Medium
                                )
                                val stText = if (!acc.enabled) "Отключён" else acc.regState
                                Text(
                                    "${acc.transportLabel}$portStr • $encLbl • $stText",
                                    fontSize = 12.sp,
                                    color = Color(0xFF9AA4B2)
                                )
                            }
                            IconButton(onClick = {
                                editingAccount = acc
                                showAccountDialog = true
                            }) {
                                Icon(Icons.Default.Edit, contentDescription = "Редактировать")
                            }
                            IconButton(onClick = { mgr.deleteAccount(acc.id) }) {
                                Icon(Icons.Default.Delete, contentDescription = "Удалить")
                            }
                        }
                    }
                }
            }
        }

        // ZRTP security
        Card(modifier = Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Обязательное ZRTP-шифрование", fontWeight = FontWeight.Bold)
                    Text("Отклонять незашифрованные звонки", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                }
                Switch(
                    checked = mandatoryEnc,
                    onCheckedChange = {
                        mandatoryEnc = it
                        mgr.setDefaultEncryption(2, it)
                    }
                )
            }
        }

        // Codecs + arbitrary ptime input
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Пакетизация аудио (ptime, мс)", fontWeight = FontWeight.Bold)
                Text("Введите произвольное значение в мс или 0 = авто", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    OutlinedTextField(
                        value = uploadPtimeText,
                        onValueChange = { uploadPtimeText = it.filter { ch -> ch.isDigit() } },
                        label = { Text("Upload (0=авто)", fontSize = 12.sp) },
                        modifier = Modifier.weight(1f),
                        singleLine = true
                    )
                    OutlinedTextField(
                        value = downloadPtimeText,
                        onValueChange = { downloadPtimeText = it.filter { ch -> ch.isDigit() } },
                        label = { Text("Download (0=авто)", fontSize = 12.sp) },
                        modifier = Modifier.weight(1f),
                        singleLine = true
                    )
                }
                Button(onClick = {
                    val up = uploadPtimeText.toIntOrNull() ?: 0
                    val down = downloadPtimeText.toIntOrNull() ?: 0
                    uploadPtimeText = up.toString()
                    downloadPtimeText = down.toString()
                    mgr.setAudioPtime(up, down)
                    Toast.makeText(ctx, "ptime сохранён: $up / $down мс", Toast.LENGTH_SHORT).show()
                }) { Text("Применить ptime") }

                HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
                Text("Настройки Opus", fontWeight = FontWeight.Bold)
                Text("Полоса пропускания:", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                val opusModes = listOf(
                    0 to "Авто",
                    8000 to "NB (8к)",
                    16000 to "WB (16к)",
                    24000 to "SWB (24к)",
                    48000 to "FB (48к)"
                )
                Row(
                    modifier = Modifier.horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    opusModes.forEach { (hz, lbl) ->
                        if (opusBandwidth == hz) {
                            Button(onClick = {
                                opusBandwidth = hz
                                applyOpusSettings()
                            }) { Text(lbl, fontSize = 11.sp) }
                        } else {
                            OutlinedButton(onClick = {
                                opusBandwidth = hz
                                applyOpusSettings()
                            }) { Text(lbl, fontSize = 11.sp) }
                        }
                    }
                }
                Text("Битрейт (6–510 кбит/с, 0=авто) и режим VBR/CBR:", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    OutlinedTextField(
                        value = opusBitrateText,
                        onValueChange = { opusBitrateText = it.filter { ch -> ch.isDigit() }.take(3) },
                        label = { Text("кбит/с (6–510, 0=авто)", fontSize = 11.sp) },
                        modifier = Modifier.weight(1f),
                        singleLine = true
                    )
                    if (!opusCbr) {
                        Button(onClick = { opusCbr = false; applyOpusSettings() }) { Text("VBR", fontSize = 11.sp) }
                        OutlinedButton(onClick = { opusCbr = true; applyOpusSettings() }) { Text("CBR", fontSize = 11.sp) }
                    } else {
                        OutlinedButton(onClick = { opusCbr = false; applyOpusSettings() }) { Text("VBR", fontSize = 11.sp) }
                        Button(onClick = { opusCbr = true; applyOpusSettings() }) { Text("CBR", fontSize = 11.sp) }
                    }
                }
                Text("Каналы (Моно экономит трафик):", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (!opusStereo) {
                        Button(onClick = { opusStereo = false; applyOpusSettings() }) { Text("Моно", fontSize = 12.sp) }
                        OutlinedButton(onClick = { opusStereo = true; applyOpusSettings() }) { Text("Стерео", fontSize = 12.sp) }
                    } else {
                        OutlinedButton(onClick = { opusStereo = false; applyOpusSettings() }) { Text("Моно", fontSize = 12.sp) }
                        Button(onClick = { opusStereo = true; applyOpusSettings() }) { Text("Стерео", fontSize = 12.sp) }
                    }
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Режим VoIP / SILK (OPUS_APPLICATION_VOIP)", fontSize = 13.sp)
                        Text("Приоритет голоса (SILK), подавление лишних частот", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                    }
                    Switch(
                        checked = opusVoipMode,
                        onCheckedChange = {
                            opusVoipMode = it
                            applyOpusSettings()
                        }
                    )
                }
                Text("Ожидаемые потери (0–100%) и сложность (1–10, 0=авто):", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedTextField(
                        value = opusPacketLossText,
                        onValueChange = { opusPacketLossText = it.filter { ch -> ch.isDigit() }.take(3) },
                        label = { Text("Потери % (0–100)", fontSize = 11.sp) },
                        modifier = Modifier.weight(1f),
                        singleLine = true
                    )
                    OutlinedTextField(
                        value = opusComplexityText,
                        onValueChange = { opusComplexityText = it.filter { ch -> ch.isDigit() }.take(2) },
                        label = { Text("Сложность (1–10)", fontSize = 11.sp) },
                        modifier = Modifier.weight(1f),
                        singleLine = true
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Автоподстройка потерь по RTCP", fontSize = 13.sp)
                        Text("Меняет OPUS_SET_PACKET_LOSS_PERC на лету по RTCP RR/XR", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                    }
                    Switch(
                        checked = opusAutoLoss,
                        onCheckedChange = {
                            opusAutoLoss = it
                            applyOpusSettings()
                        }
                    )
                }
                if (BuildConfig.OPUS_DRED_SUPPORTED && opusDred) {
                    OutlinedTextField(
                        value = opusDredDurationText,
                        onValueChange = { opusDredDurationText = it.filter { ch -> ch.isDigit() }.take(4) },
                        label = { Text("Глубина DRED, мс (10–1040)", fontSize = 11.sp) },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("Динамический DRED по RTCP", fontSize = 13.sp)
                            Text("Меняет OPUS_SET_DRED_DURATION на лету по RTCP RR/XR", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                        }
                        Switch(
                            checked = opusDynamicDred,
                            onCheckedChange = {
                                opusDynamicDred = it
                                applyOpusSettings()
                            }
                        )
                    }
                }
                Button(onClick = {
                    val rawBr = opusBitrateText.toIntOrNull() ?: 0
                    opusBitrateKbps = if (rawBr <= 0) 0 else rawBr.coerceIn(6, 510)
                    opusBitrateText = opusBitrateKbps.toString()

                    opusPacketLossPerc = (opusPacketLossText.toIntOrNull() ?: 10).coerceIn(0, 100)
                    opusPacketLossText = opusPacketLossPerc.toString()

                    val rawCplx = opusComplexityText.toIntOrNull() ?: 0
                    opusComplexity = if (rawCplx <= 0) -1 else rawCplx.coerceIn(1, 10)
                    opusComplexityText = if (opusComplexity in 1..10) opusComplexity.toString() else "0"

                    opusDredDurationMs = (opusDredDurationText.toIntOrNull() ?: 100).coerceIn(10, 1040)
                    opusDredDurationText = opusDredDurationMs.toString()

                    applyOpusSettings()
                    val brStr = if (opusBitrateKbps == 0) "авто" else "${opusBitrateKbps}к"
                    val modeStr = if (opusCbr) "CBR" else "VBR"
                    val chStr = if (opusStereo) "стерео" else "моно"
                    val cplxStr = if (opusComplexity < 0) "авто" else opusComplexity.toString()
                    Toast.makeText(
                        ctx,
                        "Opus: $brStr $modeStr, $chStr, потери $opusPacketLossPerc%, сложн. $cplxStr, DRED ${opusDredDurationMs}мс",
                        Toast.LENGTH_SHORT
                    ).show()
                }) {
                    Text("Применить параметры Opus")
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("FEC (useinbandfec=1)", fontSize = 13.sp)
                        Text("Коррекция потерь пакетов", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                    }
                    Switch(
                        checked = opusFec,
                        onCheckedChange = {
                            opusFec = it
                            applyOpusSettings()
                        }
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("DTX (usedtx=1)", fontSize = 13.sp)
                        Text("Экономия трафика в паузах речи", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                    }
                    Switch(
                        checked = opusDtx,
                        onCheckedChange = {
                            opusDtx = it
                            applyOpusSettings()
                        }
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("DRED (usedred=1) • Премиум", fontSize = 13.sp)
                        Text(
                            when {
                                !BuildConfig.OPUS_DRED_SUPPORTED ->
                                    "Доступно только в сборке с libopus 1.6.1"
                                licenseUnlocked ->
                                    "Глубокое восстановление потерь (libopus 1.6.1) — активировано"
                                else ->
                                    "Премиум-функция (libopus 1.6.1). Без ключа активации на Opus ограничение ${BuildConfig.CALL_LIMIT_SEC} сек."
                            },
                            fontSize = 11.sp,
                            color = if (BuildConfig.OPUS_DRED_SUPPORTED && !licenseUnlocked) Color(0xFFFFD166) else Color(0xFF9AA4B2)
                        )
                    }
                    Switch(
                        checked = opusDred,
                        enabled = BuildConfig.OPUS_DRED_SUPPORTED,
                        onCheckedChange = {
                            opusDred = it
                            applyOpusSettings()
                            if (it && BuildConfig.CALL_LIMIT_SEC > 0 && !licenseUnlocked) {
                                showDredPremiumDialog = true
                            }
                        }
                    )
                }

                HorizontalDivider(modifier = Modifier.padding(vertical = 4.dp))
                Text("Аудиокодеки", fontWeight = FontWeight.Bold)
                audioCodecs.forEach { c ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = c.enabled,
                            onCheckedChange = { checked ->
                                mgr.setCodecEnabled(c, checked)
                                audioCodecs = mgr.getCodecs(false)
                            }
                        )
                        Text("${c.mime.uppercase()} • ${c.clockRate} Гц • ${c.channels} кан.")
                    }
                }
                Spacer(Modifier.height(8.dp))
                Text("Видеокодеки", fontWeight = FontWeight.Bold)
                videoCodecs.forEach { c ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Checkbox(
                            checked = c.enabled,
                            onCheckedChange = { checked ->
                                mgr.setCodecEnabled(c, checked)
                                videoCodecs = mgr.getCodecs(true)
                            }
                        )
                        Text("${c.mime.uppercase()} • ${c.clockRate} Гц")
                    }
                }
            }
        }

        // Updates & Version Check
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Обновления программы", fontWeight = FontWeight.Bold)
                Text("Текущая версия: v$currentVersion", fontSize = 13.sp, color = Color(0xFF9AA4B2))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("Разрешить проверку обновлений", fontSize = 14.sp)
                        Text("Запрос последней версии с GitHub", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                    }
                    Switch(
                        checked = updateCheckEnabled,
                        onCheckedChange = {
                            updateCheckEnabled = it
                            mgr.db.setSetting("update_check_enabled", if (it) "1" else "0")
                            if (!it) {
                                updateStatus = "Проверка обновлений отключена"
                                updateDownloadUrl = ""
                                updateApkUrl = ""
                                updateApkName = ""
                                updateTag = ""
                                downloadedApkFile = null
                            }
                        }
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(
                        enabled = updateCheckEnabled && !checkingUpdates && !downloadingUpdate,
                        onClick = {
                            checkingUpdates = true
                            updateStatus = "Проверка..."
                            updateDownloadUrl = ""
                            updateApkUrl = ""
                            updateApkName = ""
                            updateTag = ""
                            downloadedApkFile = null
                            scope.launch {
                                val res = withContext(Dispatchers.IO) {
                                    checkLatestGithubRelease(currentVersion)
                                }
                                updateStatus = res.message
                                updateDownloadUrl = res.htmlUrl
                                updateApkUrl = res.apkUrl
                                updateApkName = res.apkName
                                updateTag = res.tag
                                checkingUpdates = false
                            }
                        }
                    ) {
                        Text(if (checkingUpdates) "Проверка..." else "Проверить обновления")
                    }
                    if (downloadedApkFile != null && downloadedApkFile!!.exists()) {
                        Button(
                            enabled = !downloadingUpdate,
                            onClick = {
                                val msg = launchApkInstaller(ctx, downloadedApkFile!!)
                                if (msg.isNotBlank()) updateStatus = msg
                            }
                        ) {
                            Text("Установить")
                        }
                    } else if (updateApkUrl.isNotBlank()) {
                        Button(
                            enabled = !downloadingUpdate,
                            onClick = {
                                downloadingUpdate = true
                                downloadProgress = 0f
                                updateStatus = "Скачивание ${updateApkName.ifBlank { "APK" }}..."
                                scope.launch {
                                    val result = withContext(Dispatchers.IO) {
                                        downloadUpdateApk(
                                            ctx = ctx,
                                            apkUrl = updateApkUrl,
                                            fileName = updateApkName.ifBlank { "ZPhone-update.apk" }
                                        ) { frac, doneMb, totalMb ->
                                            downloadProgress = frac
                                            updateStatus = if (totalMb > 0f) {
                                                "Скачивание: ${(frac * 100).toInt()}% (%.1f / %.1f МБ)".format(doneMb, totalMb)
                                            } else {
                                                "Скачивание: %.1f МБ...".format(doneMb)
                                            }
                                        }
                                    }
                                    downloadingUpdate = false
                                    if (result.first != null) {
                                        downloadedApkFile = result.first
                                        updateStatus = "Загрузка завершена — запуск установки..."
                                        val instMsg = launchApkInstaller(ctx, result.first!!)
                                        if (instMsg.isNotBlank()) updateStatus = instMsg
                                    } else {
                                        updateStatus = result.second
                                    }
                                }
                            }
                        ) {
                            Text(if (downloadingUpdate) "Загрузка..." else "Обновить${if (updateTag.isNotBlank()) " до $updateTag" else ""}")
                        }
                    } else if (updateDownloadUrl.isNotBlank()) {
                        OutlinedButton(onClick = {
                            ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(updateDownloadUrl)))
                        }) {
                            Text("Скачать")
                        }
                    }
                }
                if (downloadingUpdate) {
                    LinearProgressIndicator(
                        progress = { downloadProgress.coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxWidth()
                    )
                }
                if (updateStatus.isNotBlank()) {
                    Text(updateStatus, fontSize = 12.sp, color = Color(0xFFD0D7E2))
                }
            }
        }

        // Activation / Call Time Limit section (only in builds with CALL_LIMIT_SEC > 0)
        if (BuildConfig.CALL_LIMIT_SEC > 0) {
            Card(modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Icon(Icons.Default.Lock, contentDescription = null, tint = if (licenseUnlocked) Color(0xFF33D17A) else Color(0xFFFFD166))
                        Text("Активация ZPhone", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                    }
                    Text(
                        if (licenseUnlocked)
                            "Статус: Активировано (Opus DRED без ограничений)"
                        else
                            "Статус: Ограничение ${BuildConfig.CALL_LIMIT_SEC} сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = if (licenseUnlocked) Color(0xFF33D17A) else Color(0xFFFFD166)
                    )
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("ID устройства:", fontSize = 11.sp, color = Color(0xFF9AA4B2))
                            Text(deviceIdFormatted, fontSize = 14.sp, fontFamily = FontFamily.Monospace)
                        }
                        IconButton(onClick = {
                            val cb = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                            cb.setPrimaryClip(ClipData.newPlainText("Device ID", deviceIdFormatted))
                            Toast.makeText(ctx, "ID устройства скопирован", Toast.LENGTH_SHORT).show()
                        }) {
                            Icon(Icons.Default.ContentCopy, contentDescription = "Копировать ID")
                        }
                    }
                    if (!licenseUnlocked) {
                        OutlinedTextField(
                            value = activationKeyInput,
                            onValueChange = { activationKeyInput = it },
                            label = { Text("Ключ активации (ZPH1-...)") },
                            modifier = Modifier.fillMaxWidth(),
                            singleLine = true
                        )
                        Button(onClick = {
                            val ok = mgr.activateLicense(activationKeyInput)
                            if (ok) {
                                activationKeyInput = ""
                                activationFeedback = "Активация успешна! Ограничение снято."
                                Toast.makeText(ctx, "Активация успешна!", Toast.LENGTH_SHORT).show()
                            } else {
                                activationFeedback = "Неверный ключ активации для этого устройства."
                            }
                        }) {
                            Text("Активировать")
                        }
                        if (activationFeedback.isNotBlank()) {
                            Text(
                                activationFeedback,
                                fontSize = 12.sp,
                                color = if (licenseUnlocked) Color(0xFF33D17A) else Color(0xFFE05252)
                            )
                        }
                    }
                }
            }
        }

        // About section
        Card(modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Default.Info, contentDescription = null, tint = Color(0xFF4C8BF5))
                    Text("О программе", fontWeight = FontWeight.Bold, fontSize = 16.sp)
                }
                Text("ZPhone — SIP/ZRTP софтфон", fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                Text("Версия: v$currentVersion", fontSize = 13.sp, color = Color(0xFFD0D7E2))
                Text("Дата сборки: ${BuildConfig.BUILD_DATE}", fontSize = 13.sp, color = Color(0xFFD0D7E2))
                Text("Создатель: ${BuildConfig.APP_AUTHOR}", fontSize = 13.sp, color = Color(0xFFD0D7E2))
                Text("Кодек Opus: ${BuildConfig.OPUS_BUILD_INFO}", fontSize = 13.sp, color = Color(0xFFD0D7E2))
                Spacer(Modifier.height(2.dp))
                OutlinedButton(onClick = {
                    ctx.startActivity(
                        Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/liberioroberto0-stack/zphone"))
                    )
                }) {
                    Text("Открыть GitHub")
                }
            }
        }
    }

    if (showDredPremiumDialog) {
        AlertDialog(
            onDismissRequest = { showDredPremiumDialog = false },
            title = { Text("Премиум-функция Opus DRED") },
            text = {
                Text(
                    "DRED (libopus 1.6.1) — премиум-функция.\n\n" +
                        "Без ключа активации звонки через Opus с включённым DRED ограничены ${BuildConfig.CALL_LIMIT_SEC} секундами.\n\n" +
                        "Обычный Opus (без DRED) и остальные кодеки работают без ограничений. Ввести ключ можно в разделе «Активация ZPhone» ниже."
                )
            },
            confirmButton = {
                Button(onClick = { showDredPremiumDialog = false }) {
                    Text("Понятно")
                }
            }
        )
    }

    if (showAccountDialog) {
        val orig = editingAccount
        var disp by remember(orig) { mutableStateOf(orig?.displayName ?: "") }
        var user by remember(orig) { mutableStateOf(orig?.username ?: "") }
        var authUser by remember(orig) { mutableStateOf(orig?.authUser ?: "") }
        var pass by remember(orig) { mutableStateOf(orig?.password ?: "") }
        var domain by remember(orig) { mutableStateOf(orig?.domain ?: "") }
        var port by remember(orig) { mutableStateOf((orig?.port ?: 0).toString()) }
        var transport by remember(orig) { mutableIntStateOf(orig?.transport ?: 2) } // 2=TLS, 1=TCP, 0=UDP
        var encryption by remember(orig) { mutableIntStateOf(orig?.encryption ?: 2) } // 2=ZRTP, 1=SRTP, 3=DTLS, 0=None
        var proxy by remember(orig) { mutableStateOf(orig?.outboundProxy ?: "") }
        var stun by remember(orig) { mutableStateOf(orig?.stunServer ?: "") }
        var ice by remember(orig) { mutableStateOf(orig?.iceEnabled ?: true) }
        var enabled by remember(orig) { mutableStateOf(orig?.enabled ?: true) }

        AlertDialog(
            onDismissRequest = { showAccountDialog = false },
            title = { Text(if (orig != null) "Редактировать SIP-аккаунт" else "Новый SIP-аккаунт") },
            text = {
                Column(
                    modifier = Modifier.verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    OutlinedTextField(value = disp, onValueChange = { disp = it }, label = { Text("Имя") }, singleLine = true)
                    OutlinedTextField(value = user, onValueChange = { user = it }, label = { Text("SIP пользователь") }, singleLine = true)
                    OutlinedTextField(value = authUser, onValueChange = { authUser = it }, label = { Text("Auth ID (опц.)") }, singleLine = true)
                    OutlinedTextField(value = pass, onValueChange = { pass = it }, label = { Text("Пароль") }, singleLine = true)
                    OutlinedTextField(value = domain, onValueChange = { domain = it }, label = { Text("SIP-домен / сервер") }, singleLine = true)
                    OutlinedTextField(
                        value = port,
                        onValueChange = { port = it.filter { ch -> ch.isDigit() } },
                        label = { Text("Порт (0 = DNS SRV)") },
                        singleLine = true
                    )
                    Text("Транспорт:", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf(2 to "TLS", 1 to "TCP", 0 to "UDP").forEach { (code, label) ->
                            if (transport == code) {
                                Button(onClick = { transport = code }) { Text(label) }
                            } else {
                                OutlinedButton(onClick = { transport = code }) { Text(label) }
                            }
                        }
                    }
                    Text("Шифрование медиа:", fontSize = 12.sp, color = Color(0xFF9AA4B2))
                    Row(
                        modifier = Modifier.horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        listOf(2 to "ZRTP", 1 to "SRTP", 3 to "DTLS", 0 to "Нет").forEach { (code, label) ->
                            if (encryption == code) {
                                Button(onClick = { encryption = code }) { Text(label) }
                            } else {
                                OutlinedButton(onClick = { encryption = code }) { Text(label) }
                            }
                        }
                    }
                    OutlinedTextField(value = proxy, onValueChange = { proxy = it }, label = { Text("Outbound Proxy (опц.)") }, singleLine = true)
                    OutlinedTextField(value = stun, onValueChange = { stun = it }, label = { Text("STUN-сервер (опц.)") }, singleLine = true)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = ice, onCheckedChange = { ice = it })
                        Text("ICE (обход NAT)")
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Checkbox(checked = enabled, onCheckedChange = { enabled = it })
                        Text("Аккаунт включён")
                    }
                }
            },
            confirmButton = {
                Button(onClick = {
                    if (user.isNotBlank() && domain.isNotBlank()) {
                        mgr.saveAccount(
                            SipAccount(
                                id = orig?.id ?: 0L,
                                displayName = disp.trim(),
                                username = user.trim(),
                                authUser = authUser.trim(),
                                password = pass,
                                domain = domain.trim(),
                                port = port.toIntOrNull() ?: 0,
                                transport = transport,
                                outboundProxy = proxy.trim(),
                                stunServer = stun.trim(),
                                iceEnabled = ice,
                                encryption = encryption,
                                enabled = enabled,
                                isDefault = orig?.isDefault ?: true
                            )
                        )
                        showAccountDialog = false
                    }
                }) { Text("Сохранить") }
            },
            dismissButton = { TextButton(onClick = { showAccountDialog = false }) { Text("Отмена") } }
        )
    }
}

private fun compareSemver(latest: String, current: String): Int {
    val a = latest.trimStart('v', 'V').split('.').map { it.toIntOrNull() ?: 0 }
    val b = current.trimStart('v', 'V').split('.').map { it.toIntOrNull() ?: 0 }
    val n = maxOf(a.size, b.size)
    for (i in 0 until n) {
        val av = a.getOrElse(i) { 0 }
        val bv = b.getOrElse(i) { 0 }
        if (av != bv) return av.compareTo(bv)
    }
    return 0
}

private data class GithubReleaseCheck(
    val message: String,
    val tag: String = "",
    val apkUrl: String = "",
    val apkName: String = "",
    val htmlUrl: String = ""
)

private fun checkLatestGithubRelease(currentVersion: String): GithubReleaseCheck {
    return try {
        val conn = (URL("https://api.github.com/repos/liberioroberto0-stack/zphone/releases/latest").openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 8000
            readTimeout = 8000
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("User-Agent", "ZPhone-Android/$currentVersion")
        }
        if (conn.responseCode != 200) {
            return GithubReleaseCheck("Не удалось проверить (HTTP ${conn.responseCode})")
        }
        val body = conn.inputStream.bufferedReader().use { it.readText() }
        val json = JSONObject(body)
        val tag = json.optString("tag_name", "")
        val htmlUrl = json.optString("html_url", "https://github.com/liberioroberto0-stack/zphone/releases")
        if (tag.isBlank()) {
            return GithubReleaseCheck("Релизы не найдены")
        }
        if (compareSemver(tag, currentVersion) > 0) {
            var apkUrl = ""
            var apkName = ""
            val assets = json.optJSONArray("assets")
            if (assets != null) {
                for (i in 0 until assets.length()) {
                    val a = assets.optJSONObject(i) ?: continue
                    val name = a.optString("name", "")
                    if (name.endsWith(".apk", ignoreCase = true)) {
                        apkName = name
                        apkUrl = a.optString("browser_download_url", "")
                        break
                    }
                }
            }
            GithubReleaseCheck(
                message = "Доступна новая версия: $tag (у вас v$currentVersion)",
                tag = tag,
                apkUrl = apkUrl,
                apkName = apkName,
                htmlUrl = htmlUrl
            )
        } else {
            GithubReleaseCheck("Установлена актуальная версия (v$currentVersion)")
        }
    } catch (e: Exception) {
        GithubReleaseCheck("Ошибка проверки: ${e.message ?: "нет сети"}")
    }
}

private fun downloadUpdateApk(
    ctx: Context,
    apkUrl: String,
    fileName: String,
    onProgress: (Float, Float, Float) -> Unit
): Pair<File?, String> {
    return try {
        val dir = File(ctx.cacheDir, "updates").apply { mkdirs() }
        val safeName = fileName.substringAfterLast('/').ifBlank { "ZPhone-update.apk" }
        val target = File(dir, safeName)
        val part = File(dir, "$safeName.part")
        if (part.exists()) part.delete()

        var currentUrl = apkUrl
        var conn: HttpURLConnection? = null
        var redirects = 0
        while (redirects < 6) {
            val c = (URL(currentUrl).openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = false
                connectTimeout = 15000
                readTimeout = 30000
                setRequestProperty("User-Agent", "ZPhone-Android-Updater")
            }
            val code = c.responseCode
            if (code in 301..308) {
                val loc = c.getHeaderField("Location") ?: break
                c.disconnect()
                currentUrl = loc
                redirects++
            } else {
                conn = c
                break
            }
        }
        val activeConn = conn ?: return null to "Ошибка скачивания: слишком много перенаправлений"
        if (activeConn.responseCode != 200) {
            val code = activeConn.responseCode
            activeConn.disconnect()
            return null to "Ошибка скачивания APK (HTTP $code)"
        }
        val total = activeConn.contentLengthLong
        var downloaded = 0L
        var lastReportMs = 0L
        val buf = ByteArray(65536)
        val mainHandler = android.os.Handler(android.os.Looper.getMainLooper())
        activeConn.inputStream.use { input ->
            FileOutputStream(part).use { out ->
                while (true) {
                    val read = input.read(buf)
                    if (read <= 0) break
                    out.write(buf, 0, read)
                    downloaded += read
                    val now = System.currentTimeMillis()
                    if (now - lastReportMs >= 120L || (total > 0L && downloaded >= total)) {
                        lastReportMs = now
                        val frac = if (total > 0L) (downloaded.toFloat() / total.toFloat()).coerceIn(0f, 1f) else 0f
                        val doneMb = downloaded / (1024f * 1024f)
                        val totalMb = if (total > 0L) total / (1024f * 1024f) else 0f
                        mainHandler.post { onProgress(frac, doneMb, totalMb) }
                    }
                }
            }
        }
        activeConn.disconnect()
        if (downloaded <= 0L || (total > 0L && downloaded < total)) {
            part.delete()
            return null to "Загрузка APK прервалась неполностью"
        }
        if (target.exists()) target.delete()
        if (!part.renameTo(target)) {
            part.copyTo(target, overwrite = true)
            part.delete()
        }
        target to ""
    } catch (e: Exception) {
        null to "Ошибка скачивания: ${e.message ?: "нет сети"}"
    }
}

private fun launchApkInstaller(ctx: Context, apkFile: File): String {
    return try {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !ctx.packageManager.canRequestPackageInstalls()) {
            val permIntent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${ctx.packageName}")
            ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            ctx.startActivity(permIntent)
            return "Разрешите установку приложений для ZPhone и нажмите «Установить»"
        }
        val apkUri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", apkFile)
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(apkUri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        ctx.startActivity(installIntent)
        ""
    } catch (e: Exception) {
        "Ошибка запуска установки: ${e.message ?: "неизвестная ошибка"}"
    }
}
