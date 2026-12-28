package pl.katalogator.telefon

import android.content.ClipData
import pl.katalogator.madera.BladKatalogatora
import pl.katalogator.madera.JSON
import pl.katalogator.madera.Klient
import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.serialization.Serializable
import okhttp3.Request
import java.io.File
import java.io.IOException

/** Zdjęcia z komputera → plik w pamięci podręcznej → systemowe okno udostępniania (WhatsApp, Messenger, Gmail…). */
class Udostepnianie(private val klient: Klient, private val folder: File) {
    @Serializable private data class Opis(val nazwa: String = "", val rodzaj: String = "zdjecie")

    suspend fun pobierz(ids: List<Long>, zakres: String, oryginaly: Boolean, postep: (Int, Int) -> Unit): List<File> {
        folder.deleteRecursively(); folder.mkdirs()      // poprzednio wysłane kopie nie zajmują miejsca
        return ids.mapIndexed { i, id ->
            currentCoroutineContext().ensureActive(); postep(i + 1, ids.size)
            val o = JSON.decodeFromString<Opis>(klient.pobierz("api/g/plik", "id" to "$id", "z" to zakres))
            val f = wolna(if (oryginaly || o.rodzaj != "zdjecie") o.nazwa else o.nazwa.substringBeforeLast('.') + ".jpg")
            klient.http.newCall(Request.Builder().url(klient.url("api/g/do-wyslania", "id" to "$id", "z" to zakres, "oryg" to if (oryginaly) "1" else "0") ?: throw IOException("Nieprawidłowy adres Katalogatora.")).build()).execute().use { r ->
                if (r.code == 404) throw BladKatalogatora(404, "nie da się odczytać „${o.nazwa}”. Jeśli dotyczy to wszystkich zdjęć, zaktualizuj Katalogator na komputerze.")
                if (!r.isSuccessful) throw BladKatalogatora(r.code, "Katalogator odpowiedział błędem ${r.code}.")
                f.outputStream().use { s -> r.body!!.byteStream().copyTo(s) }
            }
            f
        }
    }

    private fun wolna(nazwa: String): File {
        val n = nazwa.replace(Regex("[\\\\/:*?\"<>|]"), "_").trim('.', ' ').ifEmpty { "zdjecie.jpg" }
        return generateSequence(1) { it + 1 }.map { File(folder, if (it == 1) n else "${n.substringBeforeLast('.')} ($it).${n.substringAfterLast('.')}") }.first { !it.exists() }
    }

    companion object {
        fun typ(l: List<File>): String {
            val film = setOf("mp4", "mov", "m4v", "3gp", "mkv", "avi", "webm", "mts", "mpg", "wmv"); val ile = l.count { it.extension.lowercase() in film }
            return when { ile == 0 && l.all { it.extension.lowercase() in setOf("jpg", "jpeg") } -> "image/jpeg"; ile == 0 -> "image/*"; ile == l.size -> "video/*"; else -> "*/*" }
        }
        fun okno(ctx: Context, l: List<File>): Intent {
            val u = l.map { FileProvider.getUriForFile(ctx, "${ctx.packageName}.pliki", it) }
            val i = Intent(if (u.size == 1) Intent.ACTION_SEND else Intent.ACTION_SEND_MULTIPLE).setType(typ(l)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            if (u.size == 1) i.putExtra(Intent.EXTRA_STREAM, u[0]) else i.putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(u))
            i.clipData = ClipData.newRawUri("", u[0]).apply { u.drop(1).forEach { addItem(ClipData.Item(it)) } }      // zgoda na odczyt także dla podglądu w oknie wyboru
            return Intent.createChooser(i, null).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }
}
