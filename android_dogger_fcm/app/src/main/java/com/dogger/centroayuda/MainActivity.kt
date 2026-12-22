
package com.dogger.centroayuda

import android.content.ActivityNotFoundException
import android.webkit.WebResourceRequest
import android.webkit.MimeTypeMap
import android.content.Intent
import android.os.Bundle
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import android.net.Uri
import android.webkit.WebView
import android.widget.FrameLayout
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import android.webkit.WebViewClient
import android.webkit.WebChromeClient
import android.webkit.ValueCallback
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView

    private var fileCallback: ValueCallback<Array<Uri>>? = null

    private val filePickerLauncher =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val files = WebChromeClient.FileChooserParams.parseResult(result.resultCode, result.data)
                ?.filter { it.scheme == "content" }
                ?.takeIf { it.isNotEmpty() }
                ?.toTypedArray()
            fileCallback?.onReceiveValue(files)
            fileCallback = null
        }

    private data class Document(val url: URL, val agent: String?, val cookie: String?)

    private var pendingDocument: Document? = null

    private val saveDocument =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
            val document = pendingDocument
            pendingDocument = null
            if (result.resultCode == RESULT_OK) {
                val destination = result.data?.data
                if (document == null || destination == null) {
                    notifyUser("Vuelve a seleccionar el documento")
                } else {
                    lifecycleScope.launch {
                        try {
                            withContext(Dispatchers.IO) { download(document, destination) }
                            notifyUser("Documento guardado")
                        } catch (error: IOException) {
                            notifyUser("No se pudo descargar el documento. Revisa tu conexión y sesión.")
                        } catch (error: SecurityException) {
                            notifyUser("No se pudo escribir en la ubicación elegida")
                        }
                    }
                }
            }
        }

    private fun download(document: Document, destination: Uri) {
        var url = document.url
        repeat(6) {
            val connection = url.openConnection() as HttpURLConnection
            try {
                connection.instanceFollowRedirects = false
                connection.connectTimeout = 15000
                connection.readTimeout = 30000
                document.agent?.let { connection.setRequestProperty("User-Agent", it) }
                if (url.host.equals(document.url.host, true) && url.port == document.url.port) {
                    document.cookie?.let { connection.setRequestProperty("Cookie", it) }
                }
                when (connection.responseCode) {
                    301, 302, 303, 307, 308 -> {
                        val location = connection.getHeaderField("Location") ?: throw IOException()
                        url = URL(url, location)
                        if (url.protocol != "https") throw IOException()
                    }
                    200 -> {
                        if (connection.contentType?.startsWith("text/html", true) == true) {
                            throw IOException()
                        }
                        connection.inputStream.use { input ->
                            val output = contentResolver.openOutputStream(destination) ?: throw IOException()
                            output.use { input.copyTo(it) }
                        }
                        return
                    }
                    else -> throw IOException()
                }
            } finally {
                connection.disconnect()
            }
        }
        throw IOException("Demasiadas redirecciones")
    }

    private fun notifyUser(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show()
    }

    private val notificationPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { allowed -> if (allowed) registerDevice() }

    private fun registerDevice() {
        if (!androidx.core.app.NotificationManagerCompat.from(this).areNotificationsEnabled()) return
        TokenSyncWorker.schedule(this)
    }

    private fun configureAlerts() {
        if (android.os.Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) !=
                android.content.pm.PackageManager.PERMISSION_GRANTED) {
            val prefs = getSharedPreferences("alerts", MODE_PRIVATE)
            if (!prefs.getBoolean("asked", false)) {
                prefs.edit().putBoolean("asked", true).apply()
                notificationPermission.launch(android.Manifest.permission.POST_NOTIFICATIONS)
            }
        } else registerDevice()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        DoggerChannels.create(this)
        webView = WebView(this)

        val container = FrameLayout(this)
        container.addView(webView)
        ViewCompat.setOnApplyWindowInsetsListener(container) { view, insets ->
            val safeArea = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or
                    WindowInsetsCompat.Type.displayCutout() or
                    WindowInsetsCompat.Type.ime()
            )
            view.setPadding(safeArea.left, safeArea.top, safeArea.right, safeArea.bottom)
            WindowInsetsCompat.CONSUMED
        }
        setContentView(container)
        ViewCompat.requestApplyInsets(container)

        if (android.os.Build.VERSION.SDK_INT >= 26) {
            val channel = android.app.NotificationChannel(
                "tickets", "Tickets y respuestas", android.app.NotificationManager.IMPORTANCE_DEFAULT
            )
            getSystemService(android.app.NotificationManager::class.java)?.createNotificationChannel(channel)
        }

        // Configuración del navegador integrado
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true

        // Mantener la navegación dentro de la aplicación
        webView.settings.allowFileAccess = false
        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String?) {
                if (url?.startsWith("https://soporte.dogger.com.co/cuenta/login/") == true ||
                    url?.startsWith("https://soporte.dogger.com.co/cuenta/logout/") == true) {
                    getSharedPreferences("alerts", MODE_PRIVATE).edit().remove("session_binding").apply()
                }
                if (url?.startsWith("https://soporte.dogger.com.co/") == true) configureAlerts()
            }

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (!request.isForMainFrame) return false
                val uri = request.url
                if (uri.scheme == "https" && uri.host.equals("soporte.dogger.com.co", true)
                    && uri.port in listOf(-1, 443) && uri.userInfo == null
                ) return false
                val action = when (uri.scheme) {
                    "http", "https", "geo" -> Intent.ACTION_VIEW
                    "mailto", "sms", "smsto" -> Intent.ACTION_SENDTO
                    "tel" -> Intent.ACTION_DIAL
                    else -> return true
                }
                if (!request.hasGesture() && !request.isRedirect) return true
                try {
                    startActivity(Intent(action, uri))
                } catch (_: ActivityNotFoundException) {
                    notifyUser("No hay una aplicación para abrir este enlace")
                } catch (_: SecurityException) {
                    notifyUser("No se pudo abrir este enlace")
                }
                return true
            }
        }

        // Permitir seleccionar archivos
        webView.webChromeClient = object : WebChromeClient() {

            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams
            ): Boolean {

                if (fileCallback != null) {
                    filePathCallback.onReceiveValue(null)
                    return true
                }
                val types = fileChooserParams.acceptTypes.flatMap { it.split(',') }
                    .mapNotNull {
                        val type = it.trim().lowercase()
                        if ('/' in type) type else MimeTypeMap.getSingleton()
                            .getMimeTypeFromExtension(type.removePrefix("."))
                    }.distinct()
                val picker = Intent(Intent.ACTION_GET_CONTENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = types.singleOrNull() ?: "*/*"
                    if (types.size > 1) putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
                    putExtra(Intent.EXTRA_ALLOW_MULTIPLE, fileChooserParams.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
                }
                fileCallback = filePathCallback
                try {
                    filePickerLauncher.launch(picker)
                } catch (_: ActivityNotFoundException) {
                    fileCallback = null
                    filePathCallback.onReceiveValue(null)
                    notifyUser("No se encontró un selector de archivos")
                }

                return true
            }
        }

        webView.setDownloadListener { link, agent, disposition, mime, _ ->
            if (pendingDocument != null) return@setDownloadListener
            val url = runCatching { URL(link) }.getOrNull()
            if (url == null || url.protocol != "https") {
                notifyUser("Este tipo de enlace no admite descarga directa")
                return@setDownloadListener
            }
            val cookie = if (url.host.equals("soporte.dogger.com.co", true)) {
                CookieManager.getInstance().getCookie(link)
            } else null
            pendingDocument = Document(url, agent, cookie)
            val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = mime?.substringBefore(';') ?: "application/octet-stream"
                putExtra(Intent.EXTRA_TITLE, URLUtil.guessFileName(link, disposition, mime))
            }
            try {
                saveDocument.launch(intent)
            } catch (_: ActivityNotFoundException) {
                pendingDocument = null
                notifyUser("No se encontró un selector de destino")
            }
        }

        // Dirección de Centro de Ayuda Dogger
        if (savedInstanceState == null || webView.restoreState(savedInstanceState) == null) {
            val id = intent.getStringExtra("dogger_aviso")?.toLongOrNull()
            val path = if (id != null && id > 0) "/dogger-android/$id/" else "/"
            webView.loadUrl("https://soporte.dogger.com.co$path")
        }

        // Botón atrás del dispositivo
        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    if (webView.canGoBack()) {
                        webView.goBack()
                    } else {
                        isEnabled = false
                        onBackPressedDispatcher.onBackPressed()
                        isEnabled = true
                    }
                }
            }
        )
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val id = intent.getStringExtra("dogger_aviso")?.toLongOrNull()
        if (id != null && id > 0 && ::webView.isInitialized) {
            webView.loadUrl("https://soporte.dogger.com.co/dogger-android/$id/")
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        webView.saveState(outState)
        super.onSaveInstanceState(outState)
    }

    override fun onDestroy() {
        fileCallback?.onReceiveValue(null)
        fileCallback = null
        webView.destroy()
        super.onDestroy()
    }
}
