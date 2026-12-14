package com.djmixer.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.view.Gravity
import android.view.ViewGroup
import android.webkit.*
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.FileProvider
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLDecoder

class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView
    private lateinit var splash: LinearLayout
    private lateinit var splashText: TextView
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var pendingLink: String? = null
    private val ui = Handler(Looper.getMainLooper())
    private val base = "http://127.0.0.1:${MixService.PORT}"
    private var tries = 0

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = FrameLayout(this).apply { setBackgroundColor(Color.parseColor("#0D0D12")) }

        web = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#0D0D12"))
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.allowFileAccess = false
            settings.textZoom = 100
            addJavascriptInterface(Bridge(), "Android")
            webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView, url: String) {
                    splash.animate().alpha(0f).withEndAction { splash.visibility = android.view.View.GONE }
                    pendingLink?.let { addLink(it); pendingLink = null }
                }
                override fun shouldOverrideUrlLoading(view: WebView, req: WebResourceRequest): Boolean {
                    val u = req.url.toString()
                    if (u.startsWith(base)) return false
                    startActivity(Intent(Intent.ACTION_VIEW, req.url))      // outside links open in the browser
                    return true
                }
            }
            webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(v: WebView, cb: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean {
                    fileCallback?.onReceiveValue(null)
                    fileCallback = cb
                    val pick = Intent(Intent.ACTION_GET_CONTENT).apply {
                        type = "audio/*"; addCategory(Intent.CATEGORY_OPENABLE)
                        putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                    }
                    startActivityForResult(Intent.createChooser(pick, "Choose songs"), 42)
                    return true
                }
                override fun onJsAlert(v: WebView, url: String, msg: String, r: JsResult): Boolean {
                    Toast.makeText(this@MainActivity, msg, Toast.LENGTH_LONG).show(); r.confirm(); return true
                }
            }
            setDownloadListener { url, _, disposition, mime, _ -> saveDownload(url, disposition, mime) }
        }
        root.addView(web, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))

        splash = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER
            setBackgroundColor(Color.parseColor("#0D0D12"))
            addView(TextView(context).apply {
                text = "DJMixer"; textSize = 34f; setTextColor(Color.WHITE); gravity = Gravity.CENTER
                typeface = android.graphics.Typeface.DEFAULT_BOLD
            })
            addView(ProgressBar(context).apply { isIndeterminate = true }, LinearLayout.LayoutParams(120, 120).apply { topMargin = 40 })
            splashText = TextView(context).apply {
                text = "Starting the mixing engine…"; textSize = 14f; setTextColor(Color.parseColor("#9A9AAB"))
                gravity = Gravity.CENTER; setPadding(40, 30, 40, 0)
            }
            addView(splashText)
        }
        root.addView(splash, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        setContentView(root)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() { if (web.canGoBack()) web.goBack() else moveTaskToBack(true) }
        })

        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 7)
        }
        MixService.start(this)
        handleShare(intent)
        waitForEngine()
        askBatteryExemption()
    }

    /** Samsung/Android battery saving can freeze the engine mid-mix: ask once to be left alone. */
    @SuppressLint("BatteryLife")
    private fun askBatteryExemption() {
        val prefs = getSharedPreferences("djmixer", MODE_PRIVATE)
        val pm = getSystemService(POWER_SERVICE) as android.os.PowerManager
        if (pm.isIgnoringBatteryOptimizations(packageName) || prefs.getBoolean("askedBattery", false)) return
        prefs.edit().putBoolean("askedBattery", true).apply()
        try {
            startActivity(Intent(android.provider.Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                Uri.parse("package:$packageName")))
        } catch (_: Exception) {}
    }

    /** Coming back to the app: if Android closed the engine, start it again. */
    override fun onResume() {
        super.onResume()
        if (splash.visibility == android.view.View.VISIBLE) return
        Thread {
            val alive = try {
                (URL("$base/brain/status").openConnection() as HttpURLConnection).run {
                    connectTimeout = 1500; readTimeout = 5000; responseCode == 200
                }
            } catch (_: Exception) { false }
            if (!alive) ui.post {
                MixService.started = false
                MixService.start(this)
                splash.alpha = 1f; splash.visibility = android.view.View.VISIBLE
                splashText.text = "Restarting the mixing engine…"
                tries = 0
                waitForEngine()
            }
        }.start()
    }

    /** The Python engine needs a few seconds to start on first launch: poll, then show the app. */
    private fun waitForEngine() {
        Thread {
            val ok = try {
                (URL("$base/brain/status").openConnection() as HttpURLConnection).run {
                    connectTimeout = 800; readTimeout = 4000; responseCode == 200
                }
            } catch (_: Exception) { false }
            ui.post {
                if (ok) web.loadUrl(base)
                else {
                    tries++
                    if (tries == 15) splashText.text = "First start unpacks the music engine.\nThis takes up to a minute, only once…"
                    ui.postDelayed({ waitForEngine() }, 700)
                }
            }
        }.start()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShare(intent)
    }

    /** Share a YouTube video/playlist from the YouTube app -> it lands in "My links". */
    private fun handleShare(i: Intent?) {
        if (i?.action != Intent.ACTION_SEND) return
        val text = i.getStringExtra(Intent.EXTRA_TEXT) ?: return
        val link = Regex("https?://\\S+").find(text)?.value ?: return
        if (splash.visibility == android.view.View.GONE) addLink(link) else pendingLink = link
    }

    private fun addLink(link: String) {
        val safe = link.replace("\\", "").replace("'", "")
        web.evaluateJavascript("window.djAddLink && window.djAddLink('$safe')", null)
        Toast.makeText(this, "Added to My links", Toast.LENGTH_SHORT).show()
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != 42) return
        val uris = mutableListOf<Uri>()
        if (resultCode == RESULT_OK && data != null) {
            data.clipData?.let { c -> for (k in 0 until c.itemCount) uris.add(c.getItemAt(k).uri) }
            data.data?.let { if (uris.isEmpty()) uris.add(it) }
        }
        fileCallback?.onReceiveValue(if (uris.isEmpty()) null else uris.toTypedArray())
        fileCallback = null
    }

    /** "Download" in the app -> save the mix to Music/DJMixer (guide -> Download/DJMixer). */
    private fun saveDownload(url: String, disposition: String?, mime: String?) {
        Toast.makeText(this, "Saving…", Toast.LENGTH_SHORT).show()
        Thread {
            try {
                val conn = URL(url).openConnection() as HttpURLConnection
                val cd = disposition ?: conn.getHeaderField("Content-Disposition") ?: ""
                var name = Regex("filename\\*?=(?:UTF-8'')?\"?([^\";]+)").find(cd)?.groupValues?.get(1)
                    ?: url.substringAfterLast('/').substringBefore('?')
                name = URLDecoder.decode(name, "UTF-8")
                val type = mime ?: conn.contentType ?: "application/octet-stream"
                val isAudio = type.startsWith("audio") || name.endsWith(".m4a") || name.endsWith(".wav") || name.endsWith(".mp3")
                val where: String
                if (Build.VERSION.SDK_INT >= 29) {
                    val cv = ContentValues().apply {
                        put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                        put(MediaStore.MediaColumns.MIME_TYPE, if (name.endsWith(".m4a")) "audio/mp4" else type)
                        put(MediaStore.MediaColumns.RELATIVE_PATH,
                            if (isAudio) Environment.DIRECTORY_MUSIC + "/DJMixer" else Environment.DIRECTORY_DOWNLOADS + "/DJMixer")
                    }
                    val col = if (isAudio) MediaStore.Audio.Media.EXTERNAL_CONTENT_URI else MediaStore.Downloads.EXTERNAL_CONTENT_URI
                    val uri = contentResolver.insert(col, cv)!!
                    contentResolver.openOutputStream(uri)!!.use { o -> conn.inputStream.use { it.copyTo(o) } }
                    where = if (isAudio) "Music/DJMixer" else "Download/DJMixer"
                } else {
                    val dir = File(getExternalFilesDir(if (isAudio) Environment.DIRECTORY_MUSIC else Environment.DIRECTORY_DOWNLOADS), "DJMixer").apply { mkdirs() }
                    File(dir, name).outputStream().use { o -> conn.inputStream.use { it.copyTo(o) } }
                    where = dir.absolutePath
                }
                ui.post { Toast.makeText(this, "Saved to $where", Toast.LENGTH_LONG).show() }
            } catch (e: Exception) {
                ui.post { Toast.makeText(this, "Couldn't save: ${e.message}", Toast.LENGTH_LONG).show() }
            }
        }.start()
    }

    /** window.Android.* for the web page. */
    inner class Bridge {
        @JavascriptInterface
        fun share(path: String, title: String) {
            // path = a URL on the local engine, e.g. /file/<job>/mp3
            Thread {
                try {
                    val conn = URL(base + path).openConnection() as HttpURLConnection
                    val cd = conn.getHeaderField("Content-Disposition") ?: ""
                    val name = Regex("filename\\*?=(?:UTF-8'')?\"?([^\";]+)").find(cd)?.groupValues?.get(1)
                        ?.let { URLDecoder.decode(it, "UTF-8") } ?: "djmixer-mix.m4a"
                    val f = File(cacheDir, name)
                    f.outputStream().use { o -> conn.inputStream.use { it.copyTo(o) } }
                    val uri = FileProvider.getUriForFile(this@MainActivity, "com.djmixer.app.files", f)
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "audio/mp4"; putExtra(Intent.EXTRA_STREAM, uri)
                        putExtra(Intent.EXTRA_SUBJECT, title)
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }
                    ui.post { startActivity(Intent.createChooser(send, "Share your mix")) }
                } catch (e: Exception) {
                    ui.post { Toast.makeText(this@MainActivity, "Couldn't share: ${e.message}", Toast.LENGTH_LONG).show() }
                }
            }.start()
        }

        @JavascriptInterface
        fun isPhone(): Boolean = true
    }
}
