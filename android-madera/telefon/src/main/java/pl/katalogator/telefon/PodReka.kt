package pl.katalogator.telefon

import android.content.Context
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.pager.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import kotlinx.serialization.Serializable
import okhttp3.Request
import pl.katalogator.madera.JSON
import pl.katalogator.madera.Klient
import java.io.File
import java.io.IOException
import java.time.LocalDate

@Serializable data class Foto(val id: Long, val nazwa: String = "", val rodzaj: String = "zdjecie", val data: String? = null) { val rok get() = data?.take(4).orEmpty() }
@Serializable private data class ListaFot(val pliki: List<Foto> = emptyList(), val razem: Int = 0)
/** [id]: numer zdjęcia na komputerze, gdy da się je odszukać na mapie. */
data class DoObejrzenia(val male: Any?, val duze: Any?, val opis: String, val id: Long? = null)
@Serializable data class MiejsceZdjecia(val lat: Double? = null, val lon: Double? = null, val miejsce: String? = null)

/** Najwyżej dwa zdjęcia z każdego roku, żeby jeden wyjazd nie zajął całego paska. */
fun wspomnienia(json: String): List<Foto> = JSON.decodeFromString<ListaFot>(json).pliki.filter { it.rodzaj == "zdjecie" && it.data != null }.groupBy { it.rok }.toSortedMap(reverseOrder()).values.flatMap { l -> if (l.size <= 2) l else listOf(l[l.size / 3], l[l.size * 2 / 3]) }.take(14)
fun latTemu(rok: String, dzis: LocalDate = LocalDate.now()) = (dzis.year - (rok.toIntOrNull() ?: dzis.year)).let { if (it <= 0) "w tym roku" else if (it == 1) "rok temu" else "$it ${if (it % 10 in 2..4 && it % 100 !in 12..14) "lata" else "lat"} temu" }

/** Ulubione zdjęcia zapisane w telefonie: widać je bez internetu i bez komputera. */
class Ulubione(folder: File) {
    private val f = File(folder, "ulubione").apply { mkdirs() }; private val spis = File(f, "spis.json")
    fun lista(): List<Foto> = runCatching { JSON.decodeFromString<List<Foto>>(spis.readText()).filter { plik(it).isFile } }.getOrDefault(emptyList())
    fun plik(x: Foto) = File(f, "${x.id}.jpg")
    fun usun() { f.listFiles()?.forEach { it.delete() } }
    /** Pobiera brakujące, usuwa zdjęte z ulubionych. Przerwane pobieranie zostawia to, co już jest. */
    fun odswiez(k: Klient, postep: (Int, Int) -> Unit = { _, _ -> }): Int {
        val nowe = ArrayList<Foto>(); while (nowe.size < 2000) { val s = JSON.decodeFromString<ListaFot>(k.pobierz("api/g/kolekcja", "typ" to "ulubione", "z" to "przegladarka", "od" to "${nowe.size}", "ile" to "500", "kol" to "nowe")); nowe += s.pliki; if (s.pliki.isEmpty() || nowe.size >= s.razem) break }
        val zdj = nowe.filter { it.rodzaj == "zdjecie" }; val stare = lista().associateBy { it.id }
        zdj.forEachIndexed { i, x -> postep(i + 1, zdj.size); val c = plik(x)
            if (c.isFile && stare[x.id] == x) return@forEachIndexed      // numer w bazie bywa użyty ponownie, więc porównujemy też nazwę i datę
            k.http.newCall(Request.Builder().url(k.url("api/g/podglad", "id" to "${x.id}", "z" to "przegladarka") ?: throw IOException("Nieprawidłowy adres.")).build()).execute().use { r ->
                if (r.isSuccessful) { val t = File(f, "${x.id}.tmp"); t.outputStream().use { o -> r.body!!.byteStream().copyTo(o) }; if (t.length() > 0) t.renameTo(c) else t.delete() } else if (r.code != 404) throw IOException("Komputer odpowiedział błędem ${r.code}.") }
            if (i % 20 == 19) zapisz(zdj.take(i + 1) + stare.values.filter { s -> zdj.none { it.id == s.id } }) }
        zapisz(zdj); val idy = zdj.map { "${it.id}.jpg" }.toSet(); f.listFiles()?.forEach { if (it.name != "spis.json" && it.name !in idy) it.delete() }
        return lista().size
    }
    private fun zapisz(l: List<Foto>) { val t = File(f, "spis.tmp"); t.writeText(JSON.encodeToString(kotlinx.serialization.builtins.ListSerializer(Foto.serializer()), l)); t.renameTo(spis) }
}

/** Pasek zdjęć na ekranie startowym. */
@Composable
fun PasekZdjec(tytul: String, l: List<DoObejrzenia>, przycisk: String? = null, akcja: () -> Unit = {}, otworz: (Int) -> Unit) = Column {
    Row(verticalAlignment = Alignment.CenterVertically) { Text(tytul, Modifier.weight(1f).padding(vertical = 8.dp).semantics { heading() }, style = MaterialTheme.typography.titleLarge); if (przycisk != null) TextButton(akcja) { Text(przycisk) } }
    LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) { itemsIndexed(l) { i, x ->
        Box(Modifier.size(132.dp, 168.dp).clip(MaterialTheme.shapes.large).background(MaterialTheme.colorScheme.surfaceContainerHighest).clickable(role = Role.Button) { otworz(i) }.semantics(mergeDescendants = true) {}) {
            AsyncImage(x.male, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
            Text(x.opis, Modifier.align(Alignment.BottomStart).fillMaxWidth().background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .78f)))).padding(12.dp, 22.dp, 8.dp, 10.dp), Color.White, style = MaterialTheme.typography.labelLarge) } } }
}

@Composable
fun Ogladanie(l: List<DoObejrzenia>, od: Int, gdzie: suspend (Long) -> MiejsceZdjecia? = { null }, naMape: (Int, Long) -> Unit = { _, _ -> }, zamknij: () -> Unit) { BackHandler(onBack = zamknij); val p = rememberPagerState(od.coerceIn(0, l.lastIndex)) { l.size }
    val x = l[p.currentPage]; val m by produceState<MiejsceZdjecia?>(null, x) { value = null; value = x.id?.let { gdzie(it) } }
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        HorizontalPager(p, Modifier.fillMaxSize()) { i -> var sk by remember { mutableFloatStateOf(1f) }; var dx by remember { mutableFloatStateOf(0f) }; var dy by remember { mutableFloatStateOf(0f) }
            val t = rememberTransformableState { z, prz, _ -> sk = (sk * z).coerceIn(1f, 6f); if (sk > 1f) { dx += prz.x; dy += prz.y } else { dx = 0f; dy = 0f } }
            Box(Modifier.fillMaxSize().transformable(t, canPan = { sk > 1f }), Alignment.Center) { AsyncImage(l[i].male, null, Modifier.fillMaxSize(), contentScale = ContentScale.Fit); AsyncImage(l[i].duze, l[i].opis, Modifier.fillMaxSize().graphicsLayer(sk, sk, translationX = dx, translationY = dy), contentScale = ContentScale.Fit) } }
        IconButton(zamknij, Modifier.statusBarsPadding().padding(8.dp)) { Icon(Icons.Default.Close, "Zamknij", tint = Color.White) }
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(Color(0x99000000)).navigationBarsPadding().padding(16.dp), Arrangement.spacedBy(10.dp)) {
            Text(listOfNotNull(x.opis, m?.miejsce?.takeIf { it.isNotBlank() }, "${p.currentPage + 1} z ${l.size}").joinToString("   ·   "), color = Color.White)
            if (m != null) { val jest = m?.lat != null; FilledTonalButton({ x.id?.let { naMape(p.currentPage, it) } }, enabled = jest, colors = ButtonDefaults.filledTonalButtonColors(disabledContainerColor = Color(0x33FFFFFF), disabledContentColor = Color(0xCCFFFFFF))) {
                Icon(if (jest) Icons.Default.Map else Icons.Default.LocationOff, null, Modifier.size(20.dp)); Spacer(Modifier.width(8.dp)); Text(if (jest) "Zlokalizuj na mapie" else "Bez zapisanego miejsca") } } } }
}

/** Zdjęcia i filmy udostępnione z innej aplikacji („Udostępnij” → Katalogator). */
fun udostepnione(c: Context, l: List<Uri>): List<Plik> = l.distinct().mapNotNull { u -> runCatching {
    val typ = c.contentResolver.getType(u).orEmpty(); var nazwa = u.lastPathSegment.orEmpty().substringAfterLast('/'); var rozm = 0L; var czas = 0L
    c.contentResolver.query(u, null, null, null, null)?.use { k -> if (k.moveToFirst()) { fun i(n: String) = k.getColumnIndex(n)
        i("_display_name").let { if (it >= 0) nazwa = k.getString(it) ?: nazwa }; i("_size").let { if (it >= 0) rozm = k.getLong(it) }
        i("datetaken").let { if (it >= 0) czas = k.getLong(it) }; if (czas <= 0) i("last_modified").let { if (it >= 0) czas = k.getLong(it) }; if (czas <= 0) i("date_modified").let { if (it >= 0) czas = k.getLong(it) * 1000 } } }
    if (rozm <= 0) rozm = c.contentResolver.openAssetFileDescriptor(u, "r")?.use { it.length } ?: 0
    if ('.' !in nazwa) nazwa += "." + (android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(typ) ?: "jpg")
    Plik(-(nazwa.hashCode().toLong() and 0x7fffffff) - 1, "$u", nazwa, rozm, if (czas > 0) czas else System.currentTimeMillis(), typ.startsWith("video/"), false)
}.getOrNull()?.takeIf { it.rozmiar > 0 } }
