package pl.katalogator.telefon

import androidx.compose.foundation.BorderStroke
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val PL = Locale("pl")
fun kiedy(sek: Double, dzis: LocalDate = LocalDate.now()): String {
    val d = Instant.ofEpochMilli((sek * 1000).toLong()).atZone(ZoneId.systemDefault()); val g = d.format(DateTimeFormatter.ofPattern("H:mm"))
    return when (d.toLocalDate()) { dzis -> "dziś o $g"; dzis.minusDays(1) -> "wczoraj o $g"; else -> d.format(DateTimeFormatter.ofPattern("d MMMM yyyy", PL)) + " o $g" }
}

@Composable
fun Pusto(ikona: ImageVector, tytul: String, opis: String, przycisk: String? = null, akcja: () -> Unit = {}, drugi: String? = null, druga: () -> Unit = {}) = Column(
    Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(32.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
    Box(Modifier.size(104.dp).clip(MaterialShapes.Cookie9Sided.toShape()).background(MaterialTheme.colorScheme.primaryContainer), Alignment.Center) { Icon(ikona, null, Modifier.size(44.dp), MaterialTheme.colorScheme.onPrimaryContainer) }
    Text(tytul, Modifier.padding(top = 20.dp).semantics { heading() }, style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center)
    Text(opis, Modifier.padding(top = 8.dp).widthIn(max = 420.dp), color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
    if (przycisk != null) Button(akcja, Modifier.padding(top = 20.dp)) { Text(przycisk) }
    if (drugi != null) TextButton(druga, Modifier.padding(top = 4.dp)) { Text(drugi) }
}

@Composable
private fun Karta(ikona: ImageVector, tytul: String, opis: String, tresc: @Composable ColumnScope.() -> Unit) = Card(Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large, colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainerLow)) {
    Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(44.dp).clip(MaterialTheme.shapes.medium).background(MaterialTheme.colorScheme.primaryContainer), Alignment.Center) { Icon(ikona, null, tint = MaterialTheme.colorScheme.onPrimaryContainer) }
            Text(tytul, Modifier.padding(start = 14.dp).semantics { heading() }, style = MaterialTheme.typography.titleLarge)
        }
        Text(opis, color = MaterialTheme.colorScheme.onSurfaceVariant); tresc()
    }
}

/** Zakładka „Dograj”: nowe pliki z dysków komputera i wysyłanie z telefonu. */
@Composable
fun EkranDograj(st: Stan, dograj: () -> Unit, przerwij: () -> Unit, odswiez: () -> Unit, pokaz: () -> Unit, wybierz: () -> Unit, przerwijWysylanie: () -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        val k = st.komputer
        Column(Modifier.widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Karta(Icons.Default.Bolt, "Nowe na komputerze", "Komputer sprawdzi tylko foldery, w których coś się zmieniło, i dopisze nowe zdjęcia do Przeglądarki.") {
                if (k?.ostatniSkan != null && !k.trwa) Text("Ostatnio: ${kiedy(k.ostatniSkan)}", style = MaterialTheme.typography.labelLarge)
                when {
                    k?.trwa == true || st.zlecono -> Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
                        val p = k?.takeIf { it.trwa }?.postep
                        if (p != null) LinearWavyProgressIndicator({ p }, Modifier.fillMaxWidth()) else LinearWavyProgressIndicator(Modifier.fillMaxWidth())
                        Text(listOfNotNull(k?.etap?.ifEmpty { null } ?: "Zlecam…", k?.takeIf { it.wszystkie > 0 }?.let { "${it.zrobione} z ${it.wszystkie}" }).joinToString(" · ").replaceFirstChar { it.uppercase() }, Modifier.padding(top = 8.dp), style = MaterialTheme.typography.bodyMedium.liczby)
                        if (!k?.czeka.isNullOrEmpty()) Text(k!!.czeka!!, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        OutlinedButton(przerwij, Modifier.padding(top = 12.dp), enabled = k?.trwa == true) { Text("Przerwij") }
                    }
                    k?.pracuje == true -> Uwaga(Icons.Default.HourglassTop, "Komputer porządkuje teraz pliki. Dogrywanie włączy się, gdy skończy.")
                    k != null && k.foldery.isEmpty() -> Uwaga(Icons.Default.Info, "Przeglądarka nie ma jeszcze żadnego folderu. Dodaj go na komputerze: Przeglądarka → Dyski.")
                    else -> {
                        if (!k?.blad.isNullOrEmpty()) Uwaga(Icons.Default.ErrorOutline, k!!.blad!!)
                        k?.poSkanie?.takeIf { it.nowe > 0 }?.let { Wynik(it, k.pozaBiblioteka, pokaz) } ?: k?.komunikat?.ifEmpty { null }?.let { Text(it) }
                        Button(dograj, Modifier.fillMaxWidth().heightIn(min = 56.dp), enabled = k != null) { Icon(Icons.Default.Bolt, null); Spacer(Modifier.width(8.dp)); Text("Dograj nowe", style = MaterialTheme.typography.titleMedium) }
                    }
                }
                st.bladKomputera?.let { Uwaga(Icons.Default.ErrorOutline, it); TextButton(odswiez) { Text("Spróbuj ponownie") } }
            }
            Karta(Icons.Default.Upload, "Wyślij z telefonu", "Zdjęcia trafią do biblioteki, do folderu „Z telefonu”, w pełnej jakości i z lokalizacją. Jeśli telefon sam wysyła je na serwer w domu, wystarczy „Dograj nowe”.") {
                val w = st.wysylka
                if (w.trwa) Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) {
                    LinearWavyProgressIndicator({ w.ulamek }, Modifier.fillMaxWidth())
                    Text(if (w.numer == 0) "Przygotowuję…" else "Wysyłam ${w.numer} z ${w.razem} · ${rozmiar(w.bajty)} z ${rozmiar(w.bajtyRazem)}", Modifier.padding(top = 8.dp), style = MaterialTheme.typography.bodyMedium.liczby)
                    OutlinedButton(przerwijWysylanie, Modifier.padding(top = 12.dp)) { Text("Przerwij") }
                } else {
                    if (w.zakonczone) WynikWysylki(w)
                    if (k?.pracuje == true) Uwaga(Icons.Default.HourglassTop, "Komputer porządkuje teraz pliki. Wyślij zdjęcia, gdy skończy.")
                    FilledTonalButton(wybierz, Modifier.fillMaxWidth().heightIn(min = 56.dp), enabled = k != null && !k.pracuje) { Icon(Icons.Default.PhotoLibrary, null); Spacer(Modifier.width(8.dp)); Text("Wybierz zdjęcia", style = MaterialTheme.typography.titleMedium) }
                }
            }
        }
    }
}

@Composable
private fun Uwaga(ikona: ImageVector, t: String) = Row(Modifier.fillMaxWidth().clip(MaterialTheme.shapes.medium).background(MaterialTheme.colorScheme.surfaceContainerHigh).padding(14.dp)) { Icon(ikona, null, Modifier.size(20.dp)); Text(t, Modifier.padding(start = 10.dp)) }

@Composable
private fun Wynik(p: PoSkanie, poza: Int, pokaz: () -> Unit) = Column(Modifier.fillMaxWidth().clip(MaterialTheme.shapes.medium).background(MaterialTheme.colorScheme.secondaryContainer).padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
    val c = MaterialTheme.colorScheme.onSecondaryContainer
    Text("Dograno ${liczba(p.nowe, "nowy plik", "nowe pliki", "nowych plików")}", color = c, style = MaterialTheme.typography.titleMedium)
    for ((klucz, opis) in listOf("duplikaty" to "wygląda na duplikaty", "bez_gps" to "bez lokalizacji", "bez_daty" to "bez daty zrobienia", "nieczytelne" to "nie da się odczytać")) p.kategorie[klucz]?.takeIf { it > 0 }?.let { Text("${plikow(it)}: $opis", color = c) }
    if (poza > 0) Text("${plikow(poza)} poza uporządkowaną biblioteką", color = c)
    TextButton(pokaz, Modifier.align(Alignment.End), colors = ButtonDefaults.textButtonColors(contentColor = c)) { Text("Pokaż w Przeglądarce") }
}

@Composable
private fun WynikWysylki(w: Postep) = Column(Modifier.fillMaxWidth().clip(MaterialTheme.shapes.medium).background(if (w.bledy.isEmpty()) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.errorContainer).padding(16.dp)) {
    val c = if (w.bledy.isEmpty()) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onErrorContainer
    Text((if (w.przerwane) "Przerwano. " else "") + "Wysłano ${plikow(w.wyslane)}", color = c, style = MaterialTheme.typography.titleMedium)
    if (w.juz > 0) Text("Już były w bibliotece: ${w.juz}", color = c)
    if (w.bledy.isNotEmpty()) { Text("Nie udało się wysłać:", color = c); w.bledy.take(3).forEach { Text(it, color = c, style = MaterialTheme.typography.bodySmall) }; if (w.bledy.size > 3) Text("…i ${w.bledy.size - 3} więcej", color = c, style = MaterialTheme.typography.bodySmall) }
}

@Composable
fun EkranWyboru(st: Stan, vm: AppVM, wroc: () -> Unit) {
    val ctx = LocalContext.current; val prosba = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { vm.wczytajPliki() }
    LaunchedEffect(Unit) { if (!Galeria.zgoda(ctx) || !Galeria.zGps(ctx)) prosba.launch(Galeria.zgody) else vm.wczytajPliki() }
    Scaffold(
        topBar = { TopAppBar({ Text("Zdjęcia do wysłania", Modifier.semantics { heading() }) }, navigationIcon = { IconButton(wroc) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } },
            actions = { if (st.lista.isNotEmpty()) { val wszystkie = st.wybrane.size == st.lista.size; TextButton({ vm.zaznaczWszystko(!wszystkie) }) { Text(if (wszystkie) "Odznacz" else "Zaznacz") } } }) },
        bottomBar = { if (st.lista.isNotEmpty()) Surface(color = MaterialTheme.colorScheme.surfaceContainer) {
            Button({ vm.wyslij(); wroc() }, Modifier.navigationBarsPadding().fillMaxWidth().padding(16.dp).heightIn(min = 56.dp), enabled = st.wybrane.isNotEmpty()) {
                Icon(Icons.Default.Upload, null); Spacer(Modifier.width(8.dp)); Text(if (st.wybrane.isEmpty()) "Nic nie zaznaczono" else "Wyślij ${plikow(st.wybrane.size)} (${rozmiar(st.wybrane.sumOf { it.rozmiar })})", style = MaterialTheme.typography.titleMedium) } } },
    ) { m ->
        Column(Modifier.padding(m).fillMaxSize()) {
            FlowRow(Modifier.padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((d, n) in listOf(7 to "7 dni", 30 to "30 dni", 0 to "Wszystkie")) Filtr(st.dni == d, n) { vm.filtr(dni = d) }
                Filtr(st.tylkoAparat, "Tylko aparat") { vm.filtr(tylkoAparat = !st.tylkoAparat) }
                Filtr(st.filmy, "Filmy") { vm.filtr(filmy = !st.filmy) }
            }
            if (st.czesciowo) TextButton({ prosba.launch(Galeria.zgody) }, Modifier.padding(horizontal = 8.dp)) { Text("Aplikacja widzi tylko wybrane zdjęcia. Zmień") }
            if (st.zgoda && !Galeria.zGps(ctx)) Text("Bez zgody na lokalizację w zdjęciach Android usunie z nich GPS przed wysłaniem.", Modifier.padding(16.dp, 4.dp), color = MaterialTheme.colorScheme.error)
            when {
                st.pliki == null && !st.zgoda -> Pusto(Icons.Default.PhotoLibrary, "Potrzebna zgoda na zdjęcia", "Aplikacja czyta zdjęcia tylko po to, żeby wysłać je na Twój komputer.", "Daj zgodę", { prosba.launch(Galeria.zgody) }, "Ustawienia aplikacji",
                    { ctx.startActivity(android.content.Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.fromParts("package", ctx.packageName, null))) })
                st.pliki == null -> Box(Modifier.fillMaxSize(), Alignment.Center) { LoadingIndicator() }
                st.lista.isEmpty() -> Pusto(Icons.Default.DoneAll, "Nie ma nic nowego", "Wszystkie zdjęcia z tego okresu są już wysłane albo pomijają je filtry.")
                else -> LazyVerticalGrid(GridCells.Adaptive(104.dp), Modifier.fillMaxSize(), contentPadding = PaddingValues(12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(st.lista, { it.uri }) { p -> Kafelek(p, p.klucz !in st.odznaczone) { vm.zaznacz(p) } }
                }
            }
        }
    }
}

@Composable private fun Filtr(wl: Boolean, t: String, klik: () -> Unit) = FilterChip(wl, klik, { Text(t) }, leadingIcon = if (wl) { { Icon(Icons.Default.Check, null, Modifier.size(18.dp)) } } else null, shape = CircleShape)
private val CircleShape = androidx.compose.foundation.shape.CircleShape

@Composable
private fun Kafelek(p: Plik, wybrany: Boolean, klik: () -> Unit) = Box(Modifier.aspectRatio(1f).clip(MaterialTheme.shapes.small).background(MaterialTheme.colorScheme.surfaceContainerHighest).clickable(role = Role.Checkbox, onClick = klik)
    .semantics { contentDescription = (if (p.film) "Film " else "Zdjęcie ") + p.nazwa; selected = wybrany }) {
    AsyncImage(p.uri, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop, alpha = if (wybrany) 1f else .4f)
    if (p.film) Icon(Icons.Default.Videocam, null, Modifier.align(Alignment.BottomStart).padding(6.dp).clip(CircleShape).background(Color.Black.copy(alpha = .55f)).padding(4.dp).size(16.dp), Color.White)
    Box(Modifier.align(Alignment.TopEnd).padding(6.dp).size(24.dp).clip(CircleShape).background(if (wybrany) MaterialTheme.colorScheme.primary else Color.Black.copy(alpha = .4f)), Alignment.Center) { if (wybrany) Icon(Icons.Default.Check, null, Modifier.size(16.dp), MaterialTheme.colorScheme.onPrimary) }
}
