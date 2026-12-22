package cn.lexguard.lexguard

import android.app.Activity
import android.content.Intent
import android.database.Cursor
import android.net.Uri
import android.provider.OpenableColumns
import androidx.annotation.NonNull
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.embedding.android.FlutterActivity
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL = "cn.lexguard.lexguard/files"
        private const val OPEN_DOCX = 4101
        private const val CREATE_DOCX = 4102
        private const val MAX_DOCX_BYTES = 20L * 1024L * 1024L
        private const val DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    }

    private val io: ExecutorService = Executors.newSingleThreadExecutor()
    private var pendingPick: MethodChannel.Result? = null
    private var pendingSave: MethodChannel.Result? = null
    private var pendingSaveBytes: ByteArray? = null

    override fun configureFlutterEngine(@NonNull flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "pickDocx" -> launchPicker(result)
                    "saveDocx" -> launchSave(call.argument<ByteArray>("bytes"), call.argument<String>("name"), result)
                    else -> result.notImplemented()
                }
            }
    }

    private fun launchPicker(result: MethodChannel.Result) {
        if (pendingPick != null || pendingSave != null) {
            result.error("busy", "已有文件操作正在进行，请稍后重试", null)
            return
        }
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = DOCX_MIME
        }
        try {
            pendingPick = result
            startActivityForResult(intent, OPEN_DOCX)
        } catch (_: Exception) {
            pendingPick = null
            result.error("picker_unavailable", "无法打开系统文件选择器", null)
        }
    }

    private fun launchSave(bytes: ByteArray?, requestedName: String?, result: MethodChannel.Result) {
        if (pendingPick != null || pendingSave != null) {
            result.error("busy", "已有文件操作正在进行，请稍后重试", null)
            return
        }
        if (bytes == null || requestedName == null) {
            result.error("invalid_file", "保存内容无效", null)
            return
        }
        val safeName = requestedName.substringAfterLast('/').substringAfterLast('\\')
            .filter { it.isLetterOrDigit() || it in "-_.() " }
            .trim().take(120).ifBlank { "lexguard-review.docx" }
            .let { if (it.endsWith(".docx", ignoreCase = true)) it else "$it.docx" }
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = DOCX_MIME
            putExtra(Intent.EXTRA_TITLE, safeName)
        }
        try {
            pendingSave = result
            pendingSaveBytes = bytes
            startActivityForResult(intent, CREATE_DOCX)
        } catch (_: Exception) {
            pendingSave = null
            pendingSaveBytes = null
            result.error("picker_unavailable", "无法打开系统保存窗口", null)
        }
    }

    @Deprecated("Uses the platform document provider result callback")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        when (requestCode) {
            OPEN_DOCX -> {
                val result = pendingPick ?: return
                pendingPick = null
                if (resultCode != Activity.RESULT_OK || data?.data == null) {
                    result.success(null)
                    return
                }
                readDocx(data.data!!, result)
            }
            CREATE_DOCX -> {
                val result = pendingSave ?: return
                val bytes = pendingSaveBytes
                pendingSave = null
                pendingSaveBytes = null
                if (resultCode != Activity.RESULT_OK || data?.data == null) {
                    result.success(false)
                    return
                }
                writeDocx(data.data!!, bytes, result)
            }
        }
    }

    private fun readDocx(uri: Uri, result: MethodChannel.Result) {
        io.execute {
            try {
                val name = displayName(uri)
                if (!name.endsWith(".docx", ignoreCase = true)) {
                    postError(result, "invalid_file", "请选择有效的 DOCX 文件")
                    return@execute
                }
                val declaredSize = declaredSize(uri)
                if (declaredSize != null && declaredSize > MAX_DOCX_BYTES) {
                    postError(result, "too_large", "文件超过 20 MB 限制")
                    return@execute
                }
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                var total = 0L
                contentResolver.openInputStream(uri)?.use { input ->
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        if (total > MAX_DOCX_BYTES) {
                            postError(result, "too_large", "文件超过 20 MB 限制")
                            return@execute
                        }
                        output.write(buffer, 0, count)
                    }
                } ?: throw IOException("No input stream")
                if (total == 0L) {
                    postError(result, "invalid_file", "文件为空，请选择有效的 DOCX 文件")
                    return@execute
                }
                runOnUiThread { result.success(output.toByteArray()) }
            } catch (_: Exception) {
                postError(result, "read_failed", "读取文件失败，请检查文件是否可访问")
            }
        }
    }

    private fun writeDocx(uri: Uri, bytes: ByteArray?, result: MethodChannel.Result) {
        io.execute {
            try {
                if (bytes == null) throw IOException("Missing bytes")
                contentResolver.openOutputStream(uri, "w")?.use { output ->
                    var offset = 0
                    while (offset < bytes.size) {
                        val count = minOf(64 * 1024, bytes.size - offset)
                        output.write(bytes, offset, count)
                        offset += count
                    }
                    output.flush()
                } ?: throw IOException("No output stream")
                runOnUiThread { result.success(true) }
            } catch (_: Exception) {
                postError(result, "write_failed", "保存文件失败，请选择其他位置")
            }
        }
    }

    private fun displayName(uri: Uri): String = query(uri) { cursor ->
        val index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
        if (index >= 0 && cursor.moveToFirst()) cursor.getString(index) else null
    } ?: uri.lastPathSegment.orEmpty()

    private fun declaredSize(uri: Uri): Long? = query(uri) { cursor ->
        val index = cursor.getColumnIndex(OpenableColumns.SIZE)
        if (index >= 0 && cursor.moveToFirst() && !cursor.isNull(index)) cursor.getLong(index) else null
    }

    private fun <T> query(uri: Uri, read: (Cursor) -> T?): T? = try {
        contentResolver.query(uri, null, null, null, null)?.use(read)
    } catch (_: Exception) {
        null
    }

    private fun postError(result: MethodChannel.Result, code: String, message: String) {
        runOnUiThread { result.error(code, message, null) }
    }

    override fun onDestroy() {
        pendingPick?.error("cancelled", "文件选择已取消", null)
        pendingSave?.error("cancelled", "文件保存已取消", null)
        pendingPick = null
        pendingSave = null
        pendingSaveBytes = null
        io.shutdown()
        super.onDestroy()
    }
}
