package org.zphone.android.sip

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.Ringtone
import android.media.RingtoneManager
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import org.zphone.android.ZPhoneApp
import org.zphone.android.data.ActiveCallUi
import org.zphone.android.data.ChatMsg
import org.zphone.android.ui.MainActivity

class ZPhoneService : Service() {

    companion object {
        const val CHANNEL_SERVICE = "zphone_service"
        const val CHANNEL_INCOMING = "zphone_incoming_v2"
        const val CHANNEL_MESSAGES = "zphone_messages"
        const val NOTIF_SERVICE_ID = 1001
        const val NOTIF_CALL_ID = 1002
        const val NOTIF_MSG_ID = 1003

        const val ACTION_ACCEPT_AUDIO = "org.zphone.android.ACCEPT_AUDIO"
        const val ACTION_ACCEPT_VIDEO = "org.zphone.android.ACCEPT_VIDEO"
        const val ACTION_DECLINE = "org.zphone.android.DECLINE"
        const val ACTION_EXIT = "org.zphone.android.EXIT"

        fun start(context: Context) {
            val i = Intent(context, ZPhoneService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(i)
            } else {
                context.startService(i)
            }
        }
    }

    private lateinit var nm: NotificationManager
    private var activeRingtone: Ringtone? = null

    override fun onCreate() {
        super.onCreate()
        nm = getSystemService(NotificationManager::class.java)
        createChannels()

        val mgr = (application as ZPhoneApp).sipManager
        mgr.ensureStarted()

        val serviceType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            ServiceInfo.FOREGROUND_SERVICE_TYPE_PHONE_CALL
        } else {
            0
        }
        ServiceCompat.startForeground(
            this,
            NOTIF_SERVICE_ID,
            buildPersistentNotification("Готов к звонкам • ${mgr.localDirectUri.value}"),
            serviceType
        )

        mgr.onStatusChanged = { text ->
            nm.notify(NOTIF_SERVICE_ID, buildPersistentNotification(text))
        }
        mgr.onIncomingCallAlert = { call ->
            startLoudspeakerRingtone()
            showIncomingCallNotification(call)
        }
        mgr.onStopRingingAlert = {
            stopLoudspeakerRingtone()
            nm.cancel(NOTIF_CALL_ID)
        }
        mgr.onCallEndedAlert = {
            stopLoudspeakerRingtone()
            nm.cancel(NOTIF_CALL_ID)
        }
        mgr.onMessageAlert = { msg ->
            showMessageNotification(msg)
        }
    }

    override fun onDestroy() {
        stopLoudspeakerRingtone()
        super.onDestroy()
    }

    private fun startLoudspeakerRingtone() {
        stopLoudspeakerRingtone()
        try {
            val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
                ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
                ?: return
            val r = RingtoneManager.getRingtone(applicationContext, uri) ?: return
            r.audioAttributes = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                r.isLooping = true
            }
            r.play()
            activeRingtone = r
        } catch (_: Exception) {
        }
    }

    private fun stopLoudspeakerRingtone() {
        try {
            activeRingtone?.stop()
        } catch (_: Exception) {
        }
        activeRingtone = null
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val mgr = (application as ZPhoneApp).sipManager
        when (intent?.action) {
            ACTION_ACCEPT_AUDIO -> {
                stopLoudspeakerRingtone()
                nm.cancel(NOTIF_CALL_ID)
                mgr.acceptIncoming(withVideo = false)
                openApp()
            }
            ACTION_ACCEPT_VIDEO -> {
                stopLoudspeakerRingtone()
                nm.cancel(NOTIF_CALL_ID)
                mgr.acceptIncoming(withVideo = true)
                openApp()
            }
            ACTION_DECLINE -> {
                stopLoudspeakerRingtone()
                nm.cancel(NOTIF_CALL_ID)
                mgr.declineIncoming()
            }
            ACTION_EXIT -> {
                stopLoudspeakerRingtone()
                nm.cancelAll()
                mgr.shutdown()
                ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
                stopSelf()
                android.os.Handler(android.os.Looper.getMainLooper()).postDelayed({
                    android.os.Process.killProcess(android.os.Process.myPid())
                }, 150L)
                return START_NOT_STICKY
            }
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun openApp() {
        val i = Intent(this, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        startActivity(i)
    }

    private fun createChannels() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_SERVICE, "Фоновая служба ZPhone", NotificationManager.IMPORTANCE_LOW)
        )
        // Silent high-priority channel so notification sound doesn't clash with our loudspeaker Ringtone
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_INCOMING, "Входящие звонки", NotificationManager.IMPORTANCE_HIGH).apply {
                setSound(null, null)
                enableVibration(true)
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_MESSAGES, "SIP сообщения", NotificationManager.IMPORTANCE_DEFAULT)
        )
    }

    private fun buildPersistentNotification(statusText: String): Notification {
        val openPi = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val exitPi = PendingIntent.getService(
            this,
            99,
            Intent(this, ZPhoneService::class.java).setAction(ACTION_EXIT),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return NotificationCompat.Builder(this, CHANNEL_SERVICE)
            .setSmallIcon(android.R.drawable.stat_sys_phone_call)
            .setContentTitle("ZPhone активен")
            .setContentText(statusText)
            .setOngoing(true)
            .setContentIntent(openPi)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, "Выход", exitPi)
            .build()
    }

    private fun showIncomingCallNotification(call: ActiveCallUi) {
        val openPi = PendingIntent.getActivity(
            this,
            1,
            Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val acceptPi = PendingIntent.getService(
            this,
            2,
            Intent(this, ZPhoneService::class.java).setAction(ACTION_ACCEPT_AUDIO),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val declinePi = PendingIntent.getService(
            this,
            3,
            Intent(this, ZPhoneService::class.java).setAction(ACTION_DECLINE),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val title = if (call.remoteVideo) "Входящий видеозвонок" else "Входящий звонок"
        val notif = NotificationCompat.Builder(this, CHANNEL_INCOMING)
            .setSmallIcon(android.R.drawable.sym_call_incoming)
            .setContentTitle(title)
            .setContentText("${call.remoteName} (${call.remoteUri})")
            .setPriority(NotificationCompat.PRIORITY_MAX)
            .setCategory(NotificationCompat.CATEGORY_CALL)
            .setSilent(true)
            .setFullScreenIntent(openPi, true)
            .setContentIntent(openPi)
            .setOngoing(true)
            .addAction(0, "Ответить", acceptPi)
            .addAction(0, "Отклонить", declinePi)
            .build()
        nm.notify(NOTIF_CALL_ID, notif)
    }

    private fun showMessageNotification(msg: ChatMsg) {
        val openPi = PendingIntent.getActivity(
            this,
            4,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notif = NotificationCompat.Builder(this, CHANNEL_MESSAGES)
            .setSmallIcon(android.R.drawable.sym_action_chat)
            .setContentTitle("SIP сообщение от ${msg.peerName}")
            .setContentText(msg.body)
            .setAutoCancel(true)
            .setContentIntent(openPi)
            .build()
        nm.notify(NOTIF_MSG_ID, notif)
    }
}
