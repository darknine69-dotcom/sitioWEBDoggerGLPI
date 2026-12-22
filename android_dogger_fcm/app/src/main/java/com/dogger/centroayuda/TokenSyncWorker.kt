package com.dogger.centroayuda

import android.content.Context
import android.os.Build
import android.webkit.CookieManager
import androidx.core.app.NotificationManagerCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.google.android.gms.tasks.Tasks
import com.google.firebase.messaging.FirebaseMessaging
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import java.util.concurrent.TimeUnit

class TokenSyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    companion object {
        private const val ORIGIN = "https://soporte.dogger.com.co"
        fun schedule(context: Context) {
            context.getSharedPreferences("alerts", Context.MODE_PRIVATE).edit().putBoolean("token_pending", true).apply()
            val work = OneTimeWorkRequestBuilder<TokenSyncWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork("dogger-fcm-registration", ExistingWorkPolicy.KEEP, work)
        }
    }
    override suspend fun doWork(): Result {
        if (!NotificationManagerCompat.from(applicationContext).areNotificationsEnabled()) return Result.success()
        val cookies = CookieManager.getInstance().getCookie(ORIGIN) ?: return Result.success()
        val prefs = applicationContext.getSharedPreferences("alerts", Context.MODE_PRIVATE)
        val install = prefs.getString("installation_id", null) ?: UUID.randomUUID().toString().also {
            prefs.edit().putString("installation_id", it).apply()
        }
        var get: HttpURLConnection? = null
        var post: HttpURLConnection? = null
        try {
            val token = Tasks.await(FirebaseMessaging.getInstance().token, 20, TimeUnit.SECONDS)
            get = URL("$ORIGIN/dogger-android/").openConnection() as HttpURLConnection
            get.instanceFollowRedirects = false; get.connectTimeout = 15000; get.readTimeout = 15000
            get.setRequestProperty("Cookie", cookies)
            val status = get.responseCode
            if (status == 401 || status == 403 || status in 300..399) {
                prefs.edit().remove("session_binding").apply()
                return Result.success()
            }
            if (status >= 500) return Result.retry()
            if (status != 200) return Result.failure()
            val csrf = JSONObject(get.inputStream.bufferedReader().use { it.readText() }).optString("csrf")
            if (csrf.isEmpty()) return Result.failure()
            val csrfCookie = get.headerFields.entries.asSequence().filter { it.key?.equals("Set-Cookie", true) == true }
                .flatMap { it.value.asSequence() }.map { it.substringBefore(';') }
                .firstOrNull { it.startsWith("csrftoken=") }
            val postCookies = if (csrfCookie == null) cookies else cookies.split(';').map { it.trim() }
                .filterNot { it.startsWith("csrftoken=") }.plus(csrfCookie).joinToString("; ")
            val data = JSONObject().put("token", token).put("instalacion", install)
                .put("modelo", Build.MODEL.take(120)).put("version_android", Build.VERSION.RELEASE.take(32))
                .put("version_app", "1.0.4").toString()
            post = URL("$ORIGIN/dogger-android/").openConnection() as HttpURLConnection
            post.instanceFollowRedirects = false; post.connectTimeout = 15000; post.readTimeout = 15000
            post.requestMethod = "POST"; post.doOutput = true
            post.setRequestProperty("Cookie", postCookies); post.setRequestProperty("X-CSRFToken", csrf)
            post.setRequestProperty("Origin", ORIGIN); post.setRequestProperty("Content-Type", "application/json")
            post.outputStream.use { it.write(data.toByteArray(Charsets.UTF_8)) }
            return when (post.responseCode) {
                200 -> {
                    val binding = JSONObject(post.inputStream.bufferedReader().use { it.readText() }).optString("vinculo")
                    if (!binding.matches(Regex("[a-f0-9]{64}"))) return Result.failure()
                    if (CookieManager.getInstance().getCookie(ORIGIN) != cookies) {
                        prefs.edit().remove("session_binding").apply()
                        return Result.retry()
                    }
                    // Un giro del token durante el POST requiere otra sincronizacion.
                    if (Tasks.await(FirebaseMessaging.getInstance().token, 20, TimeUnit.SECONDS) != token) return Result.retry()
                    prefs.edit().putString("session_binding", binding).putBoolean("token_pending", false).putLong("last_sync", System.currentTimeMillis()).apply()
                    Result.success()
                }
                in 500..599, 429 -> Result.retry()
                else -> Result.failure()
            }
        } catch (_: Exception) {
            return Result.retry()
        } finally { get?.disconnect(); post?.disconnect() }
    }
}
