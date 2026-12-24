package cn.lexguard.lexguard

import android.app.Activity
import android.content.Intent
import android.content.Context
import android.database.Cursor
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.annotation.NonNull
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.embedding.android.FlutterActivity
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class MainActivity : FlutterActivity() {
    companion object {
        private const val CHANNEL = "cn.lexguard.lexguard/files"
        private const val SESSION_CHANNEL = "cn.lexguard.lexguard/session"
        private const val OPEN_DOCX = 4101
        private const val CREATE_DOCX = 4102
        private const val MAX_DOCX_BYTES = 20L * 1024L * 1024L
        private const val XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        private const val DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    }

    private val io: ExecutorService = Executors.newSingleThreadExecutor()
    private var pendingPick: MethodChannel.Result? = null
    private var pendingSave: MethodChannel.Result? = null
    private var pendingSaveBytes: ByteArray? = null
    private lateinit var sessionStore: AndroidSessionStore

    override fun configureFlutterEngine(@NonNull flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        sessionStore = AndroidSessionStore(this)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, CHANNEL)
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "pickDocx" -> launchPicker(result)
                    "saveDocx", "saveXlsx" -> launchSave(call.argument<ByteArray>("bytes"), call.argument<String>("name"), result, call.method == "saveXlsx")
                    else -> result.notImplemented()
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, SESSION_CHANNEL)
            .setMethodCallHandler { call, result -> handleSessionCall(call, result) }
    }

    private fun handleSessionCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "device" -> result.success(sessionStore.deviceName())
            "read", "write", "clear" -> {
                val url = call.argument<String>("url")
                if (url.isNullOrBlank() || url.length > 2048) {
                    result.error("invalid_url", "服务地址无效", null)
                    return
                }
                val token = if (call.method == "write") call.argument<String>("token") else null
                if (call.method == "write" && (token.isNullOrEmpty() || token.length > 4096)) {
                    result.error("invalid_token", "会话凭据无效", null)
                    return
                }
                io.execute {
                    try {
                        val value: Any? = when (call.method) {
                            "read" -> sessionStore.read(url)
                            "write" -> {
                                sessionStore.write(url, token!!)
                                null
                            }
                            else -> {
                                sessionStore.clear(url)
                                null
                            }
                        }
                        runOnUiThread { result.success(value) }
                    } catch (_: Exception) {
                        runOnUiThread {
                            if (call.method == "read") result.success(null)
                            else result.error("secure_storage_failed", "无法安全保存会话凭据", null)
                        }
                    }
                }
            }
            else -> result.notImplemented()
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

    private fun launchSave(bytes: ByteArray?, requestedName: String?, result: MethodChannel.Result, spreadsheet: Boolean) {
        if (pendingPick != null || pendingSave != null) {
            result.error("busy", "已有文件操作正在进行，请稍后重试", null)
            return
        }
        if (bytes == null || requestedName == null) {
            result.error("invalid_file", "保存内容无效", null)
            return
        }
        val extension = if (spreadsheet) ".xlsx" else ".docx"
        val safeName = requestedName.substringAfterLast('/').substringAfterLast('\\')
            .filter { it.isLetterOrDigit() || it in "-_.() " }
            .trim().let { if (it.endsWith(extension, ignoreCase = true)) it.dropLast(5) else it }
            .take(72).ifBlank { "lexguard-review" } + extension
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            type = if (spreadsheet) XLSX_MIME else DOCX_MIME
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
                val data = output.toByteArray()
                runOnUiThread { result.success(mapOf("name" to name, "bytes" to data)) }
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
        sessionStore.close()
        io.shutdown()
        super.onDestroy()
    }
}

private class AndroidSessionStore(context: Context) {
    companion object {
        private const val KEY_ALIAS = "cn.lexguard.session.refresh.v1"
        private const val PREFS = "lexguard_secure_session_v1"
    }

    private val preferences = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val lock = Any()

    fun deviceName(): String = (Build.MODEL ?: "Android")
        .replace(Regex("[\\x00-\\x1f\\x7f]"), "")
        .trim()
        .ifBlank { "Android" }
        .take(80)

    fun read(url: String): String? = synchronized(lock) {
        val slot = slot(url)
        val nonceText = preferences.getString("$slot.nonce", null) ?: return null
        val payloadText = preferences.getString("$slot.payload", null) ?: run {
            remove(slot)
            return null
        }
        try {
            val nonce = Base64.decode(nonceText, Base64.NO_WRAP)
            val payload = Base64.decode(payloadText, Base64.NO_WRAP)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, existingKey(), GCMParameterSpec(128, nonce))
            cipher.updateAAD(url.toByteArray(Charsets.UTF_8))
            String(cipher.doFinal(payload), Charsets.UTF_8).takeIf { it.isNotEmpty() }
        } catch (_: Exception) {
            remove(slot)
            null
        }
    }

    fun write(url: String, token: String) = synchronized(lock) {
        val slot = slot(url)
        val encrypted = try {
            encrypt(url, token, key())
        } catch (_: Exception) {
            deleteKey()
            encrypt(url, token, key())
        }
        val saved = preferences.edit()
            .putString("$slot.nonce", Base64.encodeToString(encrypted.first, Base64.NO_WRAP))
            .putString("$slot.payload", Base64.encodeToString(encrypted.second, Base64.NO_WRAP))
            .commit()
        if (!saved) throw IOException("Secure preferences write failed")
        Unit
    }

    fun clear(url: String) = synchronized(lock) {
        if (!remove(slot(url))) throw IOException("Secure preferences clear failed")
    }

    fun close() = Unit

    private fun slot(url: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(url.toByteArray(Charsets.UTF_8))
        return "session." + digest.joinToString("") { "%02x".format(it) }
    }

    private fun encrypt(url: String, token: String, key: SecretKey): Pair<ByteArray, ByteArray> {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD(url.toByteArray(Charsets.UTF_8))
        return cipher.iv to cipher.doFinal(token.toByteArray(Charsets.UTF_8))
    }

    private fun existingKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        return store.getKey(KEY_ALIAS, null) as? SecretKey
            ?: throw IOException("Session key unavailable")
    }

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build(),
        )
        return generator.generateKey()
    }

    private fun deleteKey() {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (store.containsAlias(KEY_ALIAS)) store.deleteEntry(KEY_ALIAS)
    }

    private fun remove(slot: String): Boolean = preferences.edit()
        .remove("$slot.nonce")
        .remove("$slot.payload")
        .commit()
}
