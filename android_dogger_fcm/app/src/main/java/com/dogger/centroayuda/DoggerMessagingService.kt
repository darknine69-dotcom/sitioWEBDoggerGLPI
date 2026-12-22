package com.dogger.centroayuda

import android.Manifest
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

class DoggerMessagingService : FirebaseMessagingService() {
    override fun onNewToken(token: String) {
        // El registro se reintenta en la proxima apertura con la sesion web activa.
        TokenSyncWorker.schedule(this)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return

        val binding = message.data["vinculo"] ?: return
        val localBinding = getSharedPreferences("alerts", MODE_PRIVATE).getString("session_binding", null)
        if (binding != localBinding) return
        DoggerChannels.create(this)
        val event = message.data["evento"] ?: message.messageId ?: java.util.UUID.randomUUID().toString()
        val intent = Intent(this, MainActivity::class.java)
            .putExtra("dogger_aviso", message.data["dogger_aviso"])
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val open = PendingIntent.getActivity(
            this, event.hashCode(), intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val channel = DoggerChannels.channel(message.data["canal"])
        val sound = when (channel) { DoggerChannels.ASIGNACION -> R.raw.dogger_asignacion; DoggerChannels.ANS, DoggerChannels.URGENTE -> R.raw.dogger_urgente; else -> R.raw.dogger_general }
        val notification = NotificationCompat.Builder(this, channel)
            .setSmallIcon(R.drawable.ic_aviso)
            .setContentTitle("Dogger")
            .setContentText(message.notification?.body ?: "Tienes un aviso nuevo")
            .setContentIntent(open)
            .setAutoCancel(true)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPriority(if (channel == DoggerChannels.URGENTE || channel == DoggerChannels.ANS) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
            .setSound(android.net.Uri.parse("android.resource://$packageName/$sound"))
            .setVibrate(longArrayOf(0, 120, 100, 120))
            .build()
        getSystemService(NotificationManager::class.java)?.notify(event, 0, notification)
    }
}
