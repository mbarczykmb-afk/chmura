package pl.katalogator.telefon

import android.annotation.SuppressLint
import android.webkit.*
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.serialization.Serializable
import okhttp3.Request
import pl.katalogator.madera.BladKatalogatora
import pl.katalogator.madera.JSON
import pl.katalogator.madera.Klient
import java.io.File
import java.io.IOException

@Serializable data class Wyprawa(val id: String, val tytul: String = "", val kiedy: String = "", val od: String = "", val plik: String = "", val bajty: Long = 0)

/** Wyprawy zapisane w telefonie: jeden plik HTML z mapami i zdjęciami w środku. Działa bez internetu i przy wyłączonym komputerze. */
class Wyprawy(folder: File) {
    private val f = File(folder, "wyprawy").apply { mkdirs() }; private val spis = File(f, "spis.json")
    fun lista(): List<Wyprawa> = runCatching { JSON.decodeFromString<List<Wyprawa>>(spis.readText()).filter { strona(it).isFile } }.getOrDefault(emptyList())
    fun strona(w: Wyprawa) = File(f, "${w.plik}.html")
    fun okladka(w: Wyprawa) = File(f, "${w.plik}.jpg")

    /** Pobiera wyprawę przygotowaną przez komputer. Poprzednia wersja zostaje, dopóki nowa nie jest cała. */
    fun zapisz(k: Klient, w: Wyprawa): Wyprawa {
        require(Regex("[0-9a-f]{40}").matches(w.plik)) { "Nieprawidłowa wyprawa." }
        val t = File(f, "${w.plik}.tmp")
        try {
            k.http.newCall(Request.Builder().url(k.url("podroze/api/library-offline", "plik" to w.plik) ?: throw IOException("Nieprawidłowy adres Katalogatora.")).build()).execute().use { r ->
                if (!r.isSuccessful) throw BladKatalogatora(r.code, if (r.code == 404) "Ta wyprawa nie jest już przygotowana. Kliknij „Zapisz w telefonie” jeszcze raz." else "Katalogator odpowiedział błędem ${r.code}.")
                t.outputStream().use { o -> r.body!!.byteStream().copyTo(o) } }
            val tresc = t.readText(); if (!tresc.trimEnd().endsWith("</html>")) throw IOException("Nie udało się pobrać całej wyprawy. Spróbuj jeszcze raz.")
            val nowa = w.copy(bajty = t.length())
            Regex("class=\"okl\" src=\"data:image/jpeg;base64,([^\"]+)\"").find(tresc)?.let { m -> runCatching { okladka(nowa).writeBytes(java.util.Base64.getDecoder().decode(m.groupValues[1])) } }
            if (!t.renameTo(strona(nowa))) throw IOException("Brak miejsca w telefonie.")
            spisz((lista().filter { it.id != w.id } + nowa).sortedByDescending { it.od }); return nowa
        } finally { t.delete() }
    }
    fun usun(w: Wyprawa) = spisz(lista().filter { it.id != w.id })
    private fun spisz(l: List<Wyprawa>) {
        val t = File(f, "spis.tmp"); t.writeText(JSON.encodeToString(kotlinx.serialization.builtins.ListSerializer(Wyprawa.serializer()), l)); t.renameTo(spis)
        val idy = l.map { it.plik }.toSet(); f.listFiles()?.forEach { if (it.name != "spis.json" && it.name.substringBeforeLast('.') !in idy) it.delete() }
    }
}

private const val ADRES = "https://wyprawa.katalogator/"

/** Strona z pliku w telefonie. Niczego nie pobiera z sieci: każde inne zapytanie dostaje pustą odpowiedź. */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun EkranWyprawy(w: Wyprawa, plik: File, zamknij: () -> Unit, usun: () -> Unit) {
    var web by remember { mutableStateOf<WebView?>(null) }; var pytanie by remember { mutableStateOf(false) }
    BackHandler { web?.evaluateJavascript("(()=>{const d=document.querySelector('dialog');if(d&&d.open){d.close();return 1}return 0})()") { if (it != "1") zamknij() } ?: zamknij() }
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) { Column(Modifier.fillMaxSize()) {
        TopAppBar({ Text(w.tytul, Modifier.semantics { heading() }, maxLines = 1, overflow = TextOverflow.Ellipsis) }, navigationIcon = { IconButton(zamknij) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } }, actions = { IconButton({ pytanie = true }) { Icon(Icons.Default.Delete, "Usuń z telefonu") } })
        AndroidView({ c -> WebView(c).apply {
            settings.apply { javaScriptEnabled = true; allowFileAccess = false; allowContentAccess = false; blockNetworkLoads = false; builtInZoomControls = true; displayZoomControls = false }
            webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(v: WebView, z: WebResourceRequest): WebResourceResponse = if (z.url.toString() == ADRES && plik.isFile) WebResourceResponse("text/html", "utf-8", plik.inputStream()) else WebResourceResponse("text/plain", "utf-8", 404, "Brak", emptyMap(), "".byteInputStream())
                override fun shouldOverrideUrlLoading(v: WebView, z: WebResourceRequest) = true
                override fun onRenderProcessGone(v: WebView, d: RenderProcessGoneDetail): Boolean { zamknij(); return true }
            }
            loadUrl(ADRES); web = this } }, Modifier.fillMaxSize().navigationBarsPadding(), onRelease = { web = null; it.destroy() })
    } }
    if (pytanie) AlertDialog({ pytanie = false }, { TextButton({ pytanie = false; usun() }) { Text("Usuń") } }, dismissButton = { TextButton({ pytanie = false }) { Text("Zostaw") } },
        title = { Text("Usunąć z telefonu?") }, text = { Text("Zwolni się ${rozmiar(w.bajty)}. Wyprawa i zdjęcia zostają na komputerze.") })
}
