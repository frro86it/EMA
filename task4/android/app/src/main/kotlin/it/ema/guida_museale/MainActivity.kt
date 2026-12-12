package it.ema.guida_museale

import android.content.ContentValues
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "it.ema/salva")
            .setMethodCallHandler { call, result ->
                if (call.method != "salvaInDownload") {
                    result.notImplemented()
                    return@setMethodCallHandler
                }
                try {
                    val nome = call.argument<String>("nome")!!
                    val mime = call.argument<String>("mime")!!
                    val bytes = call.argument<ByteArray>("bytes")!!
                    if (Build.VERSION.SDK_INT < 29) {
                        result.error("salva", "Richiede Android 10 o superiore", null)
                        return@setMethodCallHandler
                    }
                    val values = ContentValues().apply {
                        put(MediaStore.Downloads.DISPLAY_NAME, nome)
                        put(MediaStore.Downloads.MIME_TYPE, mime)
                        put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                    }
                    val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)!!
                    contentResolver.openOutputStream(uri)!!.use { it.write(bytes) }
                    result.success(nome)
                } catch (e: Exception) {
                    result.error("salva", e.message, null)
                }
            }
    }
}
