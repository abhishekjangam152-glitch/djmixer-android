package com.djmixer.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

/**
 * Runs DJMixer's engine (Python: search, download, analyse, mix) on the phone,
 * as a foreground service so a mix keeps going when the screen is off or you switch apps.
 */
class MixService : Service() {

    companion object {
        const val PORT = 5050
        @Volatile var started = false
        private const val CHANNEL = "djmixer"

        fun start(ctx: Context) {
            val i = Intent(ctx, MixService::class.java)
            if (Build.VERSION.SDK_INT >= 26) ctx.startForegroundService(i) else ctx.startService(i)
        }
    }

    private var wake: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForegroundNow()
        if (!started) {
            started = true
            wake = (getSystemService(POWER_SERVICE) as PowerManager)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "djmixer:engine").apply { acquire(6 * 60 * 60 * 1000L) }
            Thread({
                if (!Python.isStarted()) Python.start(AndroidPlatform(this))
                val qjs = applicationInfo.nativeLibraryDir + "/libqjs.so"
                Python.getInstance().getModule("phone_main")
                    .callAttr("start", filesDir.absolutePath, cacheDir.absolutePath, qjs, PORT)
            }, "djmixer-engine").start()
        }
        return START_STICKY
    }

    private fun startForegroundNow() {
        val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "DJMixer engine", NotificationManager.IMPORTANCE_LOW))
        }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n: Notification = Notification.Builder(this, CHANNEL)
            .setContentTitle("DJMixer is ready")
            .setContentText("Mixes keep going in the background")
            .setSmallIcon(android.R.drawable.ic_media_play)
            .setContentIntent(open)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(1, n)
        }
    }

    override fun onDestroy() {
        try { wake?.release() } catch (_: Exception) {}
        super.onDestroy()
    }
}
