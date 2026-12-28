package pl.katalogator.madera.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.DirectionsWalk
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import pl.katalogator.madera.*

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun belka() = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface)

// ---------------------------------------------------------------- przebyte
@Composable
fun EkranPrzebyte(st: Stan, klient: Klient, otworz: (String) -> Unit, ustawienia: () -> Unit) {
    var mapa by rememberSaveable { mutableStateOf(false) }
    val przebyte = remember(st) { (st.pr + st.inne).mapNotNull { s -> st.przejscia[s.id]?.takeIf { it.dowod != Dowod.BRAK }?.let { s to it } } }
    if (przebyte.isEmpty() && st.wyprawy.aktywnosci.isEmpty()) {
        Pusto(Icons.AutoMirrored.Filled.DirectionsWalk, "Tu pojawią się Twoje szlaki", if (st.polaczony) "Katalogator nie ma śladów GPS z ${WYSPA.dopelniacz}. W zakładce Podróże na komputerze pobierz ślady ze Stravy lub Intervals.icu. Szlaki możesz też oznaczać sam."
            else WYSPA.pierwszaWizyta.ifEmpty { "Połącz aplikację z Katalogatorem. Weźmie z zakładki Podróże Twoje ślady i zaznaczy przebyte szlaki." }, if (st.polaczony) null else "Połącz z Katalogatorem", ustawienia)
        return
    }
    val pewne = przebyte.filter { it.second.zaliczony }; val prOtw = st.pr.filter { !it.portoSanto }
    Column(Modifier.fillMaxSize()) {
        Surface(color = MaterialTheme.colorScheme.primaryContainer) {
            Row(Modifier.fillMaxWidth().padding(16.dp, 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Pierscien(pewne.count { it.first.pr && !it.first.portoSanto }, prOtw.size, 76.dp); Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text("${pewne.count { it.first.pr && !it.first.portoSanto }} z ${prOtw.size} ${if (WYSPA.ifcn) "szlaków PR ${WYSPA.naWyspie}" else "opisanych tras"}", fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onPrimaryContainer)
                    Text("${liczba(st.wyprawy.wyprawy.size, "wyjazd", "wyjazdy", "wyjazdów")} · ${km(Math.round(st.wyprawy.aktywnosci.sumOf { it.km } * 10) / 10.0)} ze śladem GPS", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onPrimaryContainer)
                }
                IconButton({ mapa = !mapa }) { Icon(if (mapa) Icons.AutoMirrored.Filled.List else Icons.Default.Map, if (mapa) "Lista" else "Mapa", tint = MaterialTheme.colorScheme.onPrimaryContainer) }
            }
        }
        if (mapa) {
            val linie = remember(st) {
                przebyte.map { (s, p) -> Linia(s.id, s.punkty, (if (p.zaliczony) Blekit else Color(0xFF8BA3B5)).toArgb(), 6f, !p.zaliczony) } +
                    st.wyprawy.aktywnosci.map { Linia("", listOf(it.punkty), Bursztyn.toArgb(), 2.5f) }
            }
            Mapa(Modifier.fillMaxSize(), linie, naLinie = { if (it.isNotEmpty()) otworz(it) })
            return
        }
        LazyColumn(contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            fun sekcja(t: String, l: List<Pair<Szlak, Przejscie>>) {
                if (l.isEmpty()) return
                item(key = t) { Naglowek("$t (${l.size})") }
                items(l, key = { it.first.id }) { (s, p) ->
                    val o = st.okladki[s.id]
                    Column { KartaSzlaku(s, p, o, o?.let { klient.miniatura(it.id) }) { otworz(s.id) }
                        if (p.daty.isNotEmpty()) Text(p.daty.take(4).joinToString(" · ") { data(it) }, Modifier.padding(start = 4.dp, top = 4.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                }
            }
            val wg = compareByDescending<Pair<Szlak, Przejscie>> { it.second.daty.firstOrNull() ?: "" }
            sekcja(if (WYSPA.ifcn) "Przebyte szlaki PR" else "Przebyte trasy", pewne.filter { it.first.pr }.sortedWith(wg))
            sekcja(if (WYSPA.ifcn) "Przebyte lewady i ścieżki bez numeru" else "Inne przebyte szlaki", pewne.filter { !it.first.pr }.sortedWith(wg))
            sekcja("Prawdopodobnie przebyte", przebyte.filter { it.second.prawdopodobny }.sortedWith(wg))
            sekcja("Przebyte częściowo", przebyte.filter { it.second.dowod == Dowod.CZESCIOWO }.sortedByDescending { it.second.pokrycie })
            item(key = "odznaki") { Odznaki(st) }
            for (w in st.wyprawy.wyprawy) {
                val a = st.wyprawy.aktywnosci.filter { it.data in w.od..w.`do` }
                if (a.isEmpty()) continue
                item(key = "w" + w.id) { Naglowek(w.tytul.ifEmpty { "Wyjazd" }) ; Text("${data(w.od)} – ${data(w.`do`)}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                items(a) { x -> ListItem({ Text(x.nazwa) }, supportingContent = { Text(data(x.data)) }, trailingContent = { Text(km(x.km), fontWeight = FontWeight.SemiBold) },
                    leadingContent = { Icon(Icons.Default.Route, null, tint = Bursztyn) }, colors = ListItemDefaults.colors(Color.Transparent)) }
            }
        }
    }
}

@Composable
private fun Odznaki(st: Stan) { val l = remember(st.linki, st.przebyte) { st.linki.odznaki.map { it to it.ile(st.przebyte) } }; if (l.isEmpty()) return; var opis by remember { mutableStateOf<String?>(null) }
    Column { Naglowek("Odznaki (${l.count { (o, n) -> n >= o.prog }} z ${l.size})")
        FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(12.dp), maxItemsInEachRow = 4) { for ((o, n) in l) { val ma = n >= o.prog
            Column(Modifier.width(78.dp).clip(MaterialTheme.shapes.medium).clickable(onClickLabel = "Pokaż opis") { opis = if (opis == o.id) null else o.id }.padding(vertical = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(58.dp), Alignment.Center) { if (!ma) CircularProgressIndicator({ n / o.prog.toFloat() }, Modifier.fillMaxSize(), strokeWidth = 3.dp)
                    Box(Modifier.size(if (ma) 58.dp else 46.dp).clip(if (ma) MaterialShapes.Cookie9Sided.toShape() else CircleShape).background(if (ma) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainerHigh), Alignment.Center) {
                        Icon(when (o.typ) { "wysokosc" -> Icons.Default.Landscape; "km" -> Icons.Default.Straighten; "trudne" -> Icons.Default.Terrain; "rower" -> Icons.Default.PedalBike; "zbior" -> Icons.Default.Star; else -> Icons.Default.Hiking }, null, Modifier.size(24.dp), if (ma) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant) } }
                Text(o.nazwa, Modifier.padding(top = 4.dp), style = MaterialTheme.typography.labelSmall, textAlign = androidx.compose.ui.text.style.TextAlign.Center, maxLines = 2) } } }
        l.find { it.first.id == opis }?.let { (o, n) -> Text("${o.nazwa}: ${o.opis}. " + if (n >= o.prog) "Zdobyta." else "Masz $n z ${o.prog}.", Modifier.padding(top = 10.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) } }
}

// ---------------------------------------------------------------- zdjęcia
/** Filtry na mapie zdjęć: wyprawy z Podróży, a dla zdjęć spoza nich (np. świeży wyjazd bez osi czasu) — miesiące. Od najnowszych. */
fun okresyZdjec(w: List<Wyprawa>, z: List<Zdjecie>): List<Triple<String, String, ClosedRange<String>>> {
    fun nazwa(d: String) = MIES[d.substring(5, 7).toInt() - 1] + " " + d.take(4)
    val poza = z.filter { x -> x.data.length >= 10 && w.none { x.data in it.od..it.`do` + "~" } }.groupBy { it.data.take(7) }.filterValues { it.size >= 5 }
    return (w.map { it.od to Triple(it.id, nazwa(it.od), (it.od..it.`do` + "~") as ClosedRange<String>) } + poza.keys.map { it to Triple(it, nazwa(it), (it..it + "~") as ClosedRange<String>) }).sortedByDescending { it.first }.map { it.second }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranZdjecia(st: Stan, klient: Klient, zdjecie: (List<Zdjecie>, Int) -> Unit, filmy: (Boolean) -> Unit, wybierz: (String) -> Unit, ustawienia: () -> Unit) {
    var grupa by remember { mutableStateOf<List<Zdjecie>?>(null) }
    if (st.zdjecia.isEmpty()) {
        Pusto(Icons.Default.PhotoLibrary, "Mapa Twoich zdjęć", if (st.polaczony) "Katalogator nie znalazł jeszcze zdjęć z GPS ${WYSPA.naWyspie}." else "Połącz aplikację z Katalogatorem, a zobaczysz tu wszystkie zdjęcia i filmy z ${WYSPA.dopelniacz}.", if (st.polaczony) null else "Połącz z Katalogatorem", ustawienia)
        return
    }
    val okresy = remember(st.zdjecia, st.wyprawy) { okresyZdjec(st.wyprawy.wyprawy, st.zdjecia) }
    val okres = st.okres.takeIf { o -> okresy.any { it.first == o } }.orEmpty()
    val ileFilmow = remember(st.zdjecia) { st.zdjecia.count { it.film } }
    val lista = remember(st.zdjecia, st.filmy, okres) { okresy.find { it.first == okres }?.let { o -> st.widoczne.filter { it.data in o.third } } ?: st.widoczne }
    Column(Modifier.fillMaxSize()) {
        LazyRow(contentPadding = PaddingValues(16.dp, 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            item { Filtrujacy(okres.isEmpty(), { wybierz("") }, "Wszystkie (${st.widoczne.size})") }
            if (ileFilmow > 0) item { Filtrujacy(st.filmy, { filmy(!st.filmy) }, "Filmy ($ileFilmow)", Icons.Default.VideocamOff) }
            items(okresy) { o -> Filtrujacy(okres == o.first, { wybierz(o.first) }, o.second) }
        }
        Mapa(Modifier.fillMaxSize(), zdjecia = lista, miniatura = { klient.miniatura(it.id) }, naZdjecia = { if (it.size == 1) zdjecie(it, 0) else grupa = it },
            obszar = remember(lista) { lista.map { Punkt(it.lat, it.lon) }.ifEmpty { CALA_WYSPA } }, kluczObszaru = okres)
    }
    grupa?.let { g ->
        ModalBottomSheet({ grupa = null }) {
            Text(liczba(g.size, "zdjęcie", "zdjęcia", "zdjęć"), Modifier.padding(16.dp, 0.dp, 16.dp, 8.dp), style = MaterialTheme.typography.titleMedium)
            LazyVerticalGrid(GridCells.Adaptive(104.dp), contentPadding = PaddingValues(8.dp), horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                itemsIndexed(g) { i, z ->
                    Box(Modifier.aspectRatio(1f).background(MaterialTheme.colorScheme.surfaceVariant).clickable { zdjecie(g, i) }) {
                        AsyncImage(klient.miniatura(z.id), data(z.data), if (z.film) Modifier.align(Alignment.Center).fillMaxSize(.6f) else Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                        if (z.film) Icon(Icons.Default.PlayCircle, "Film", Modifier.align(Alignment.Center), MaterialTheme.colorScheme.primary)
                    }
                }
            }
        }
    }
}
private val MIES = listOf("Styczeń", "Luty", "Marzec", "Kwiecień", "Maj", "Czerwiec", "Lipiec", "Sierpień", "Wrzesień", "Październik", "Listopad", "Grudzień")

@Composable
fun Podglad(zdj: List<Zdjecie>, od: Int, klient: Klient, zamknij: () -> Unit) {
    androidx.activity.compose.BackHandler(onBack = zamknij)
    var gdzie by rememberSaveable { mutableStateOf(false) }; val p = rememberPagerState(od.coerceIn(0, zdj.lastIndex)) { zdj.size }; val ctx = LocalContext.current
    Box(Modifier.fillMaxSize().background(Color.Black)) {
        HorizontalPager(p, Modifier.fillMaxSize()) { i ->
            var sk by remember { mutableFloatStateOf(1f) }; var dx by remember { mutableFloatStateOf(0f) }; var dy by remember { mutableFloatStateOf(0f) }
            val t = rememberTransformableState { z, prz, _ -> sk = (sk * z).coerceIn(1f, 6f); if (sk > 1f) { dx += prz.x; dy += prz.y } else { dx = 0f; dy = 0f } }
            Box(Modifier.fillMaxSize().transformable(t, canPan = { sk > 1f }), Alignment.Center) {
                AsyncImage(klient.miniatura(zdj[i].id), null, if (zdj[i].film) Modifier.size(220.dp) else Modifier.fillMaxSize(), contentScale = ContentScale.Fit)
                if (!zdj[i].film) AsyncImage(klient.podglad(zdj[i].id), data(zdj[i].data), Modifier.fillMaxSize().graphicsLayer(sk, sk, translationX = dx, translationY = dy), contentScale = ContentScale.Fit)
                else Column(Modifier.align(Alignment.Center).offset(y = 150.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Icon(Icons.Default.PlayCircle, null, Modifier.size(32.dp), Color.White); Text("Film – odtwórz go w Katalogatorze", color = Color.White, style = MaterialTheme.typography.bodySmall) }
            }
        }
        IconButton(zamknij, Modifier.statusBarsPadding().padding(8.dp)) { Icon(Icons.Default.Close, "Zamknij", tint = Color.White) }
        val z = zdj[p.currentPage]
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().background(Color(0x99000000)).navigationBarsPadding()) {
        if (gdzie) Mapa(Modifier.fillMaxWidth().height(260.dp), pinezki = listOf(Pinezka("z${z.id}", Punkt(z.lat, z.lon), Bursztyn.toArgb())), obszar = listOf(Punkt(z.lat, z.lon)), kluczObszaru = z.id)
        Row(Modifier.padding(16.dp, 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("${data(z.data)}  ${z.data.drop(11)}   ·   ${p.currentPage + 1} / ${zdj.size}", Modifier.weight(1f), color = Color.White)
            TextButton({ gdzie = !gdzie }) { Icon(Icons.Default.Place, null, Modifier.size(18.dp), Color.White); Spacer(Modifier.width(4.dp)); Text(if (gdzie) "Ukryj mapę" else "Gdzie to?", color = Color.White) }
            TextButton({ nawiguj(ctx, Punkt(z.lat, z.lon)) }) { Text("Jedź tam", color = Color.White) }
        } }
    }
}

// ---------------------------------------------------------------- Couple Away
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranPrzewodnik(st: Stan, otworz: (Int) -> Unit, ustawienia: () -> Unit) {
    var kat by rememberSaveable { mutableStateOf<String?>(null) }
    var region by rememberSaveable { mutableStateOf<String?>(null) }
    var q by rememberSaveable { mutableStateOf("") }
    var mapa by rememberSaveable { mutableStateOf(false) }
    val m = st.przewodnik.miejsca
    if (m.isEmpty()) {
        Pusto(Icons.AutoMirrored.Filled.MenuBook, if (WYSPA.ifcn) "Twój przewodnik Couple Away" else "Twój przewodnik PDF", if (!WYSPA.ifcn) "Masz przewodnik po Majorce w PDF z linkami do Google Maps? Katalogator w kolejnej wersji wczyta go tutaj tak samo jak przewodnik po Maderze. Na razie zajrzyj do ciekawych miejsc obok." else if (st.polaczony) "Na komputerze otwórz Katalogator → Podróże → Dane i zdjęcia → Aplikacja Madera, wczytaj plik PDF przewodnika i zsynchronizuj aplikację."
            else "Połącz aplikację z Katalogatorem. Miejsca, opisy i strony weźmie z Twojego pliku PDF.", if (st.polaczony) "Synchronizuj" else "Połącz z Katalogatorem", ustawienia)
        return
    }
    val ile = remember(m) { m.groupingBy { Kategoria.z(it.kategoria) }.eachCount() }
    val regiony = remember(m) { m.map { it.region }.filter { it.isNotEmpty() }.distinct().sorted() }
    val lista = remember(m, kat, region, q) { m.filter { (kat == null || Kategoria.z(it.kategoria).klucz == kat) && (region == null || it.region == region) && (q.isBlank() || pasuje(q, it.nazwa, it.region, it.opis)) }.sortedWith(compareBy({ !it.glowne }, { it.nazwa })) }
    Column(Modifier.fillMaxSize()) {
        OutlinedTextField(q, { q = it }, Modifier.fillMaxWidth().padding(16.dp, 8.dp), placeholder = { Text("Szukaj w przewodniku") }, singleLine = true, leadingIcon = { Icon(Icons.Default.Search, null) },
            trailingIcon = { if (q.isNotEmpty()) IconButton({ q = "" }) { Icon(Icons.Default.Close, "Wyczyść") } }, shape = RoundedCornerShape(28.dp))
        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            item { Filtrujacy(kat == null, { kat = null }, "Wszystko") }
            items(Kategoria.entries.filter { it in ile }) { k -> Filtrujacy(kat == k.klucz, { kat = if (kat == k.klucz) null else k.klucz }, "${k.nazwa} (${ile[k]})", ikona(k)) }
        }
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(liczba(lista.size, "miejsce", "miejsca", "miejsc"), style = MaterialTheme.typography.titleSmall); Spacer(Modifier.weight(1f))
            var menu by remember { mutableStateOf(false) }
            if (regiony.isNotEmpty()) Box {
                TextButton({ menu = true }) { Text(region ?: "Cała wyspa"); Icon(Icons.Default.ArrowDropDown, null) }
                DropdownMenu(menu, { menu = false }) { DropdownMenuItem({ Text("Cała wyspa") }, { region = null; menu = false }); regiony.forEach { r -> DropdownMenuItem({ Text(r) }, { region = r; menu = false }) } }
            }
            IconButton({ mapa = !mapa }) { Icon(if (mapa) Icons.AutoMirrored.Filled.List else Icons.Default.Map, if (mapa) "Lista" else "Mapa") }
        }
        if (mapa) {
            val pin = remember(lista) { lista.mapNotNull { x -> x.punkt?.let { Pinezka("${x.id}", it, kolor(Kategoria.z(x.kategoria)).toArgb(), Kategoria.z(x.kategoria).nazwa.take(1)) } } }
            Mapa(Modifier.fillMaxSize(), pinezki = pin, naPinezke = { otworz(it.toInt()) })
        } else LazyColumn(contentPadding = PaddingValues(bottom = 24.dp)) {
            items(lista, key = { it.id }) { x ->
                val k = Kategoria.z(x.kategoria)
                ListItem({ Text(x.nazwa, fontWeight = if (x.glowne) FontWeight.SemiBold else FontWeight.Normal, maxLines = 2, overflow = TextOverflow.Ellipsis) }, Modifier.clickable { otworz(x.id) },
                    supportingContent = { Text(listOfNotNull(x.region.ifEmpty { null }, "€".repeat(x.ceny).ifEmpty { null }, x.km.takeIf { it > 0 }?.let { km(it) }, x.czas.ifEmpty { null }).joinToString(" · ").ifEmpty { x.opis.take(80) }, maxLines = 1, overflow = TextOverflow.Ellipsis) },
                    leadingContent = { Box(Modifier.size(42.dp).clip(CircleShape).background(kolor(k)), Alignment.Center) { Icon(ikona(k), k.nazwa, tint = Color.White) } }, colors = ListItemDefaults.colors(Color.Transparent))
                HorizontalDivider(Modifier.padding(start = 72.dp), color = MaterialTheme.colorScheme.outlineVariant)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranMiejsca(st: Stan, id: Int, strona: (Int) -> Any?, morze: suspend (Punkt) -> Result<List<DzienMorza>>, wroc: () -> Unit) {
    val m = st.przewodnik.miejsca.find { it.id == id } ?: return; val ctx = LocalContext.current; val k = Kategoria.z(m.kategoria)
    var pelna by remember { mutableStateOf<Int?>(null) }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TopAppBar({ Text(k.nazwa) }, navigationIcon = { IconButton(wroc) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } }, colors = belka())
        LazyColumn(contentPadding = PaddingValues(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
                Text(m.nazwa, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                Text(listOfNotNull(m.region.ifEmpty { null }, "€".repeat(m.ceny).ifEmpty { null }, m.km.takeIf { it > 0 }?.let { km(it) }, m.czas.ifEmpty { null }, m.podejscie.takeIf { it > 0 }?.let { "podejście $it m" }).joinToString("  ·  "), color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            item { Button({ m.punkt?.let { nawiguj(ctx, it) } ?: otworz(ctx, m.url) }) { Icon(Icons.Default.Directions, null); Spacer(Modifier.width(6.dp)); Text(if (m.punkt != null) "Nawiguj" else "Otwórz w Google Maps") } }
            m.punkt?.let { p -> item { Column { PrzyMiejscu(m.nazwa, p, k == Kategoria.PLAZE, morze) } } }
            m.punkt?.let { p -> item { Mapa(Modifier.fillMaxWidth().height(200.dp).clip(RoundedCornerShape(14.dp)), pinezki = listOf(Pinezka("m", p, kolor(k).toArgb())), obszar = listOf(p), kluczObszaru = id) } }
            if (m.opis.isNotEmpty()) item { SelectionContainer { Text(m.opis, style = MaterialTheme.typography.bodyLarge, lineHeight = 25.sp) } }
            if (m.strony.isNotEmpty()) item { Naglowek("Strony przewodnika") }
            items(m.strony) { s -> AsyncImage(strona(s), "Strona $s przewodnika", Modifier.fillMaxWidth().heightIn(min = 200.dp).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceVariant).clickable { pelna = s }, contentScale = ContentScale.FillWidth) }
        }
    }
    pelna?.let { s ->
        androidx.compose.ui.window.Dialog({ pelna = null }, androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false)) {
            var sk by remember { mutableFloatStateOf(1f) }; var dx by remember { mutableFloatStateOf(0f) }; var dy by remember { mutableFloatStateOf(0f) }
            Box(Modifier.fillMaxSize().background(Color.Black).transformable(rememberTransformableState { z, p, _ -> sk = (sk * z).coerceIn(1f, 5f); if (sk > 1f) { dx += p.x; dy += p.y } else { dx = 0f; dy = 0f } })) {
                AsyncImage(strona(s), null, Modifier.fillMaxSize().graphicsLayer(sk, sk, translationX = dx, translationY = dy), contentScale = ContentScale.Fit)
                IconButton({ pelna = null }, Modifier.padding(8.dp)) { Icon(Icons.Default.Close, "Zamknij", tint = Color.White) }
            }
        }
    }
}

// ---------------------------------------------------------------- połączenie
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranPolaczenia(st: Stan, polaczenie: () -> Unit, synchronizuj: () -> Unit, strony: () -> Unit, kolory: (Boolean) -> Unit, mapa: (String) -> Unit, wroc: () -> Unit) {
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TopAppBar({ Text("Ustawienia", Modifier.semantics { heading() }) }, navigationIcon = { IconButton(wroc) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } }, colors = belka())
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp).widthIn(max = 560.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(if (st.polaczony) "Trasy, zdjęcia i przewodnik pochodzą z Katalogatora na komputerze. Oznaczenia szlaków i plan dnia są z nim wspólne." else "Szlaki, plan dnia i Odkryj działają od razu. Po połączeniu z komputerem dojdą Twoje trasy, zdjęcia i przewodnik.")
            if (st.polaczony) Button(synchronizuj, Modifier.fillMaxWidth().heightIn(min = 56.dp), enabled = st.trwa == null) { Icon(Icons.Default.Sync, null); Spacer(Modifier.width(8.dp)); Text("Synchronizuj teraz") }
            if (st.polaczony && st.przewodnik.miejsca.isNotEmpty()) FilledTonalButton(strony, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = st.trwa == null) { Icon(Icons.Default.Download, null); Spacer(Modifier.width(8.dp)); Text("Zapisz strony przewodnika w telefonie") }
            if (st.polaczony) TextButton(polaczenie) { Text("Połączenie z komputerem") } else Button(polaczenie, Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Text("Połącz z komputerem") }
            if (st.synchronizacja.isNotEmpty()) Text("Ostatnia synchronizacja: ${st.synchronizacja}${st.droga?.let { " ($it)" }.orEmpty()}\nWyjazdy: ${st.wyprawy.wyprawy.size} · ślady: ${st.wyprawy.aktywnosci.size} · zdjęcia: ${st.zdjecia.size} · miejsca z przewodnika: ${st.przewodnik.miejsca.size}", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text("Mapa na zapas", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium); val mb = ((MapaZapas.ZRODLA[WYSPA.klucz]?.bajty ?: 0) + 500_000) / 1_000_000
            Text(if (st.mapaZapas) "Mapa całej wyspy jest w telefonie. Bez zasięgu włączy się sama, a ręcznie wybierzesz ją przyciskiem warstw na mapie." else "Cała wyspa z ścieżkami i poziomicami do użycia bez zasięgu. Zajmie $mb MB, najlepiej pobierz przez Wi-Fi.", color = MaterialTheme.colorScheme.onSurfaceVariant)
            when { st.mapaPobiera != null -> Column { LinearWavyProgressIndicator({ st.mapaPobiera / 100f }, Modifier.fillMaxWidth()); Row(verticalAlignment = Alignment.CenterVertically) { Text("Pobieram mapę: ${st.mapaPobiera}%", Modifier.weight(1f)); TextButton({ mapa("przerwij") }) { Text("Przerwij") } } }
                st.mapaZapas -> TextButton({ mapa("usun") }) { Text("Usuń mapę z telefonu") }
                else -> FilledTonalButton({ mapa("pobierz") }, Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Icon(Icons.Default.Download, null); Spacer(Modifier.width(8.dp)); Text("Pobierz mapę ($mb MB)") } }
            if (android.os.Build.VERSION.SDK_INT >= 31) SegmentedListItem(checked = st.zTapety, onCheckedChange = kolory, shapes = ListItemDefaults.segmentedShapes(0, 1), colors = ListItemDefaults.segmentedColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
                supportingContent = { Text("Zamiast barw ${WYSPA.dopelniacz}") }, trailingContent = { Switch(st.zTapety, null) }) { Text("Kolory z tapety telefonu") }
            Text("Skąd dane z komputera", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleMedium)
            Text("Na komputerze: Podróże → Dane i zdjęcia → zaznacz „Udostępnij dane Madery i Majorki”. Tam też wczytasz przewodnik PDF.")
            Text("${WYSPA.zrodlo}. Mapa: OpenTopoMap (CC-BY-SA).${if (WYSPA.ifcn) " Status szlaków: IFCN." else ""}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.navigationBarsPadding())
        }
    }
}
