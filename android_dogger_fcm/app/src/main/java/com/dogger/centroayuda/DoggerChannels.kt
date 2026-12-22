package com.dogger.centroayuda

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.media.AudioAttributes
import android.net.Uri
import android.os.Build

object DoggerChannels {
    const val TICKETS = "dogger_tickets_v1"
    const val ASIGNACION = "dogger_asignaciones_v1"
    const val ANS = "dogger_ans_v1"
    const val URGENTE = "dogger_urgentes_v1"
    const val SISTEMA = "dogger_sistema_v1"
    fun create(context: Context) {
        if (Build.VERSION.SDK_INT < 26) return
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        val attrs = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build()
        val channels = listOf(
            Triple(TICKETS, "Tickets y respuestas", R.raw.dogger_general),
            Triple(ASIGNACION, "Nuevas asignaciones", R.raw.dogger_asignacion),
            Triple(ANS, "Alertas ANS", R.raw.dogger_urgente),
            Triple(URGENTE, "Tickets urgentes", R.raw.dogger_urgente),
            Triple(SISTEMA, "Avisos del sistema", R.raw.dogger_general)
        )
        channels.forEach { (id, name, sound) ->
            val importance = if (id == URGENTE || id == ANS) NotificationManager.IMPORTANCE_HIGH else NotificationManager.IMPORTANCE_DEFAULT
            val channel = NotificationChannel(id, name, importance).apply {
                enableVibration(true)
                lockscreenVisibility = android.app.Notification.VISIBILITY_PRIVATE
                setSound(Uri.parse("android.resource://${context.packageName}/$sound"), attrs)
            }
            manager.createNotificationChannel(channel)
        }
    }
    fun channel(type: String?): String = when (type) {
        "asignacion" -> ASIGNACION
        "ans" -> ANS
        "urgente" -> URGENTE
        "sistema" -> SISTEMA
        else -> TICKETS
    }
}
