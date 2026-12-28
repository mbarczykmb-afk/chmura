package pl.katalogator.madera.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import pl.katalogator.madera.*
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

typealias ZapisWycieczki = (id: String, w: Wycieczka?, uloz: String?) -> Unit
val LocalZapisWycieczki = staticCompositionLocalOf<ZapisWycieczki> { { _, _, _ -> } }

private val KOLORY = listOf(0xFF7C3AED, 0xFF0E7490, 0xFFC2410C, 0xFF15803D, 0xFFBE185D, 0xFF1D4ED8, 0xFFA16207, 0xFF475569).map(::Color)
private fun kolorDnia(i: Int) = KOLORY[i % KOLORY.size]
private val DNI = listOf("pon.", "wt.", "śr.", "czw.", "pt.", "sob.", "niedz.")
fun dzien(d: String) = LocalDate.parse(d).let { "${DNI[it.dayOfWeek.value - 1]} ${data(d).substringBeforeLast(' ')}" }
private fun ikonaMiejsca(t: String) = when (t) { "lotnisko" -> Icons.Default.Flight; "hotel" -> Icons.Default.Hotel; else -> Icons.Default.Place }
/** Pinezka w Mapach Google. */
fun pinezka(ctx: android.content.Context, p: Punkt) = otworz(ctx, "https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lon}")

/** Zakładka planowania: jeden dzień z propozycjami albo cała wycieczka. */
@Composable
fun EkranPlanow(st: Stan, zapisz: ZapisWycieczki, otworz: (String) -> Unit, jeden: @Composable () -> Unit) {
    var cale by rememberSaveable { mutableStateOf(st.aktywne.isNotEmpty()) }
    Column(Modifier.fillMaxSize()) {
        Przelacznik(listOf(false to "Jeden dzień", true to "Wycieczki"), cale, Modifier.fillMaxWidth().padding(16.dp, 4.dp)) { cale = it }
        if (cale) ListaWycieczek(st, zapisz, otworz) else jeden()
    }
}

@Composable
private fun ListaWycieczek(st: Stan, zapisz: ZapisWycieczki, otworz: (String) -> Unit) {
    var nowa by rememberSaveable { mutableStateOf(false) }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 28.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        if (st.aktywne.isEmpty()) item { Text("Zaplanuj cały wyjazd: lotnisko, hotel, Twoje miejsca i trasy na każdy dzień. Plan jest wspólny z Katalogatorem na komputerze.", Modifier.padding(vertical = 8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        items(st.aktywne, key = { it.first }) { (id, w) ->
            Card({ otworz(id) }, Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large, colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainerLow)) {
                Column(Modifier.padding(20.dp)) { Text(w.nazwa, style = MaterialTheme.typography.headlineSmall); Text("${data(w.od)} – ${data(w.`do`)}", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    val n = w.dni.count { it.przystanki.isNotEmpty() }; LinearProgressIndicator({ n / w.dni.size.coerceAtLeast(1).toFloat() }, Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 6.dp)); Text("Zaplanowane dni: $n z ${w.dni.size}", style = MaterialTheme.typography.labelLarge); Zamkniete(st, w) } }
        }
        item { Button({ nowa = true }, Modifier.fillMaxWidth().heightIn(min = 56.dp)) { Icon(Icons.Default.Add, null); Spacer(Modifier.width(8.dp)); Text("Nowa wycieczka") } }
    }
    if (nowa) NowaWycieczka({ nowa = false }) { n, a, b -> nowa = false; val id = "w" + System.currentTimeMillis().toString(36)
        zapisz(id, Wycieczka(n, a, b, miejsca = WYSPA.hotel?.let { h -> WYSPA.bazy.getValue(h).let { listOf(MiejsceWyc("hotel", "hotel", h, it.lat, it.lon)) } }.orEmpty()), null); otworz(id) }
}

@Composable
private fun NowaWycieczka(zamknij: () -> Unit, gotowe: (String, String, String) -> Unit) {
    var n by rememberSaveable { mutableStateOf("") }; val z = rememberDateRangePickerState(); fun d(ms: Long) = "${Instant.ofEpochMilli(ms).atZone(ZoneOffset.UTC).toLocalDate()}"
    val a = z.selectedStartDateMillis; val b = z.selectedEndDateMillis
    DatePickerDialog(zamknij, { TextButton({ gotowe(n, d(a!!), d(b!!)) }, enabled = a != null && b != null && b - a <= 30L * 86_400_000) { Text("Utwórz") } }, dismissButton = { TextButton(zamknij) { Text("Anuluj") } }) {
        OutlinedTextField(n, { n = it.take(80) }, Modifier.fillMaxWidth().padding(24.dp, 16.dp, 24.dp, 0.dp), label = { Text("Nazwa (opcjonalnie)") }, singleLine = true)
        DateRangePicker(z, Modifier.weight(1f), title = { Text("Kiedy jedziesz?", Modifier.padding(24.dp, 12.dp, 24.dp, 0.dp)) }, showModeToggle = false)
    }
}

@Composable
fun EkranWycieczki(st: Stan, id: String, zapisz: ZapisWycieczki, szukaj: suspend (String) -> Result<List<Polozenie.Wynik>>, otworzEtap: (Etap) -> Unit, wroc: () -> Unit) {
    val w = st.wycieczki[id]?.v ?: return LaunchedEffect(Unit) { wroc() }
    val ctx = LocalContext.current; var otwarty by rememberSaveable { mutableStateOf("") }; var dodaj by rememberSaveable { mutableStateOf(false) }; var menu by remember { mutableStateOf(false) }; var usun by remember { mutableStateOf(false) }
    val pinezki = remember(w, otwarty) { w.miejsca.map { Pinezka("m${it.id}", it.punkt, Color(0xFF111827).toArgb(), when (it.typ) { "lotnisko" -> "L"; "hotel" -> "H"; else -> "•" }) } +
        w.dni.flatMapIndexed { i, d -> if (otwarty.isNotEmpty() && otwarty != d.data) emptyList() else d.plan?.etapy.orEmpty().mapIndexed { n, e -> Pinezka("${d.data}$n", e.punkt, kolorDnia(i).toArgb(), "${n + 1}") } } }
    val linie = remember(w, otwarty, st.pr) { w.dni.flatMapIndexed { i, d -> if (otwarty.isNotEmpty() && otwarty != d.data) emptyList() else d.przystanki.filter { it.rodzaj == "szlak" }.mapNotNull { st.szlak(it.id) }.map { Linia("${d.data}${it.id}", it.punkty, kolorDnia(i).toArgb()) } } }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
        TopAppBar({ Text(w.nazwa, Modifier.semantics { heading() }, maxLines = 1) }, navigationIcon = { IconButton(wroc) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } }, colors = belka(), actions = {
            PrzyciskStartu(); IconButton({ menu = true }) { Icon(Icons.Default.MoreVert, "Więcej") }
            DropdownMenu(menu, { menu = false }) { DropdownMenuItem({ Text("Usuń wycieczkę") }, { menu = false; usun = true }, leadingIcon = { Icon(Icons.Default.Delete, null) }) } })
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 32.dp)) {
            item { Mapa(Modifier.fillMaxWidth().height(250.dp), linie, pinezki, obszar = pinezki.map { it.punkt }, kluczObszaru = "$id${pinezki.size}$otwarty") }
            item { Column(Modifier.padding(horizontal = 16.dp)) {
                Text("${data(w.od)} – ${data(w.`do`)}", Modifier.padding(top = 12.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
                Zamkniete(st, w); ZgodaNaOstrzezenia(w)
                Naglowek("Lotnisko, hotel i Twoje miejsca")
                for (m in w.miejsca) Row(Modifier.fillMaxWidth().heightIn(min = 52.dp), verticalAlignment = Alignment.CenterVertically) { Icon(ikonaMiejsca(m.typ), null, tint = MaterialTheme.colorScheme.primary); Text(m.nazwa, Modifier.weight(1f).padding(horizontal = 14.dp), style = MaterialTheme.typography.titleMedium)
                    IconButton({ pinezka(ctx, m.punkt) }) { Icon(Icons.Default.Map, "Pinezka w Mapach Google: ${m.nazwa}") }; if (m.typ != "lotnisko") IconButton({ zapisz(id, w.copy(miejsca = w.miejsca - m), null) }) { Icon(Icons.Default.Close, "Usuń ${m.nazwa}") } }
                OutlinedButton({ dodaj = true }, Modifier.fillMaxWidth().padding(top = 4.dp)) { Icon(Icons.Default.AddLocationAlt, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text(if (w.miejsca.none { it.typ == "hotel" }) "Dodaj hotel" else "Dodaj miejsce") }
                Naglowek("Dni")
                Button({ zapisz(id, w, "") }, Modifier.fillMaxWidth().heightIn(min = 52.dp), enabled = !st.planTrwa && w.dni.any { it.przystanki.isEmpty() && !w.lotniskowy(it) }) { if (st.planTrwa) LoadingIndicator(Modifier.size(28.dp)) else Icon(Icons.Default.Route, null); Spacer(Modifier.width(8.dp)); Text(if (st.planTrwa) "Układam…" else "Ułóż wolne dni za mnie") }
                Text("Czas, trudność i rodzaj tras bierze z ustawień „Jeden dzień”: ${st.prefs.godzin} h, ${listOf("łatwe", "do średnich", "wszystkie")[(st.prefs.trudnosc - 1).coerceIn(0, 2)]}.", Modifier.padding(top = 6.dp, bottom = 8.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            } }
            itemsIndexed(w.dni, key = { _, d -> d.data }) { i, d -> KartaDnia(st, w, d, i, otwarty == d.data, { otwarty = if (otwarty == d.data) "" else d.data }, { f -> zapisz(id, w.zmien(d.data, f), null) }, { zapisz(id, w, d.data) }, otworzEtap) }
        }
    }
    if (dodaj) DodajMiejsce(if (w.miejsca.none { it.typ == "hotel" }) "hotel" else "inne", szukaj, { dodaj = false }) { t, n, p -> dodaj = false
        val m = MiejsceWyc("m" + System.currentTimeMillis().toString(36), t, n, p.lat, p.lon); val pierwszy = t == "hotel" && w.miejsca.none { it.typ == "hotel" }
        zapisz(id, w.copy(miejsca = w.miejsca + m, dni = if (pierwszy) w.dni.map { it.copy(skad = "", dokad = "") } else w.dni), null) }
    if (usun) AlertDialog({ usun = false }, { TextButton({ usun = false; zapisz(id, null, null); wroc() }) { Text("Usuń") } }, dismissButton = { TextButton({ usun = false }) { Text("Anuluj") } }, title = { Text("Usunąć wycieczkę?") }, text = { Text("Zniknie też z komputera po synchronizacji.") })
}

/** Szlaki z planu, które IFCN zamknął od czasu planowania. */
@Composable
private fun Zamkniete(st: Stan, w: Wycieczka) { val z = remember(st.pr, w) { st.zamkniete(w) }; if (z.isEmpty()) return; val k = LocalZnaczenia.current.stop
    Surface(Modifier.fillMaxWidth().padding(top = 12.dp), MaterialTheme.shapes.medium, k.tlo, k.tresc) { Row(Modifier.padding(14.dp)) { Icon(Icons.Default.Block, null); Column(Modifier.padding(start = 12.dp)) { Text("Zamknięte szlaki w planie", style = MaterialTheme.typography.titleSmall); for ((d, s) in z) Text("${dzien(d)}: ${s.ref} ${s.nazwa}"); Text("Zamień je przed wyjazdem.", style = MaterialTheme.typography.bodySmall) } } } }

@Composable
private fun ZgodaNaOstrzezenia(w: Wycieczka) { val ctx = LocalContext.current; if (!WYSPA.ifcn || android.os.Build.VERSION.SDK_INT < 33 || w.`do` < "${LocalDate.now()}") return; val p = "android.permission.POST_NOTIFICATIONS"
    var ma by remember { mutableStateOf(androidx.core.content.ContextCompat.checkSelfPermission(ctx, p) == android.content.pm.PackageManager.PERMISSION_GRANTED) }; val prosba = androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.RequestPermission()) { ma = it }
    if (!ma) TextButton({ prosba.launch(p) }) { Icon(Icons.Default.NotificationsActive, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text("Powiadom mnie, gdy szlak z planu zostanie zamknięty") } }

@Composable
private fun KartaDnia(st: Stan, w: Wycieczka, d: DzienWyc, i: Int, otwarta: Boolean, przelacz: () -> Unit, zmien: ((DzienWyc) -> DzienWyc) -> Unit, uloz: () -> Unit, otworzEtap: (Etap) -> Unit) {
    val ctx = LocalContext.current; val p = d.plan; val k = kolorDnia(i); var godzina by remember { mutableStateOf(false) }; var dopisz by remember { mutableStateOf(false) }
    fun przesun(e: Etap, o: Int) = zmien { x -> val l = x.przystanki.toMutableList(); val a = l.indexOfFirst { it.id == e.id }; val b = a + o; if (a >= 0 && b in l.indices) l.add(b, l.removeAt(a)); x.copy(przystanki = l) }
    Card(Modifier.fillMaxWidth().padding(16.dp, 6.dp), shape = MaterialTheme.shapes.large, colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainerLow)) {
        Row(Modifier.fillMaxWidth().clickable(onClickLabel = if (otwarta) "Zwiń" else "Rozwiń", onClick = przelacz).padding(16.dp, 14.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(44.dp).clip(MaterialTheme.shapes.medium).background(k), Alignment.Center) { Text("${i + 1}", color = Color.White, style = MaterialTheme.typography.titleMedium) }
            Column(Modifier.weight(1f).padding(horizontal = 14.dp)) { Text(dzien(d.data), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant); Text(p?.tytul ?: if (i == 0) "Przylot" else if (i == w.dni.lastIndex) "Odlot" else "Wolny dzień", style = MaterialTheme.typography.titleMedium)
                if (p != null) Text(listOf("${Planer.godzina(d.wyjazd)}–${Planer.godzina(p.powrot)}", p.pogoda).filter { it.isNotEmpty() }.joinToString(" · "), style = MaterialTheme.typography.bodySmall.liczby) }
            Icon(if (otwarta) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null)
        }
        AnimatedVisibility(otwarta) { Column(Modifier.padding(16.dp, 0.dp, 16.dp, 16.dp)) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) { AssistChip({ godzina = true }, { Text("Wyjazd ${Planer.godzina(d.wyjazd)}") }, leadingIcon = { Icon(Icons.Default.Schedule, null, Modifier.size(18.dp)) })
                WyborMiejsca("Z", w, d.skad) { m -> zmien { it.copy(skad = m) } }; WyborMiejsca("Do", w, d.dokad) { m -> zmien { it.copy(dokad = m) } } }
            for ((n, e) in p?.etapy.orEmpty().withIndex()) {
                if (e.dojazdMin > 0) Dojazd(e.dojazdMin, e.dojazdKm)
                Os(if (e.szlak) Icons.Default.Hiking else Icons.Default.Place, k, "${Planer.godzina(e.przyjazd)}  ${e.nazwa}", (if (e.szlak && st.szlak(e.id)?.otwarty == false) "ZAMKNIĘTY · " else "") + czas(e.trwa) + if (e.powrotNaStart > 0) " · potem ok. ${czas(e.powrotNaStart)} na powrót do auta" else "", true, { otworzEtap(e) }, { nawiguj(ctx, e.punkt) }) {
                    Row { IconButton({ pinezka(ctx, e.punkt) }) { Icon(Icons.Default.Map, "Pinezka w Mapach Google: ${e.nazwa}") }; IconButton({ przesun(e, -1) }, enabled = n > 0) { Icon(Icons.Default.ArrowUpward, "Wcześniej: ${e.nazwa}") }
                        IconButton({ przesun(e, 1) }, enabled = n < p!!.etapy.lastIndex) { Icon(Icons.Default.ArrowDownward, "Później: ${e.nazwa}") }; IconButton({ zmien { x -> x.copy(przystanki = x.przystanki.filter { it.id != e.id }) } }) { Icon(Icons.Default.Close, "Usuń z dnia: ${e.nazwa}") } } }
            }
            if (p != null) { if (p.powrotDojazd > 0) Dojazd(p.powrotDojazd, 0); Text("${Planer.godzina(p.powrot)}  ${p.dokad?.nazwa.orEmpty()}", Modifier.padding(bottom = 8.dp), style = MaterialTheme.typography.titleSmall)
                for (o in p.ostrzezenia) Row(Modifier.padding(bottom = 8.dp)) { Icon(Icons.Default.Warning, null, Modifier.size(18.dp), MaterialTheme.colorScheme.tertiary); Spacer(Modifier.width(8.dp)); Text(o, style = MaterialTheme.typography.bodyMedium) }
                if (p.kosztOsoba > 0) Text("Opłaty za szlaki: ${zl(p.kosztOsoba * w.osob)} (${liczba(w.osob, "osoba", "osoby", "osób")})", Modifier.padding(bottom = 8.dp), style = MaterialTheme.typography.bodyMedium)
                Button({ otworz(ctx, trasaGoogle(p)) }, Modifier.fillMaxWidth()) { Icon(Icons.Default.Directions, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Cała trasa w Mapach Google") } }
            Row(Modifier.padding(top = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) { OutlinedButton({ dopisz = true }, Modifier.weight(1f)) { Text("Dodaj punkt") }; OutlinedButton(uloz, Modifier.weight(1f), enabled = !st.planTrwa) { Text(if (p == null) "Ułóż ten dzień" else "Ułóż inaczej") } }
        } }
    }
    if (godzina) { val z = rememberTimePickerState(d.wyjazd / 60, d.wyjazd % 60, true); AlertDialog({ godzina = false }, { TextButton({ godzina = false; zmien { it.copy(wyjazd = z.hour * 60 + z.minute) } }) { Text("Zapisz") } }, dismissButton = { TextButton({ godzina = false }) { Text("Anuluj") } }, text = { TimePicker(z) }) }
    if (dopisz) DodajPunkt(st, w, { dopisz = false }) { x -> dopisz = false; zmien { y -> if (y.przystanki.any { it.id == x.id }) y else y.copy(przystanki = y.przystanki + x) } }
}

@Composable
private fun WyborMiejsca(opis: String, w: Wycieczka, id: String, zmien: (String) -> Unit) { var o by remember { mutableStateOf(false) }
    Box { val m = w.miejsce(id); AssistChip({ o = true }, { Text("$opis: ${m?.nazwa.orEmpty()}", maxLines = 1) }, leadingIcon = { Icon(ikonaMiejsca(m?.typ.orEmpty()), null, Modifier.size(18.dp)) })
        DropdownMenu(o, { o = false }) { for (x in w.miejsca) DropdownMenuItem({ Text(x.nazwa) }, { o = false; zmien(x.id) }, leadingIcon = { Icon(ikonaMiejsca(x.typ), null) }) } } }

@Composable
private fun DodajPunkt(st: Stan, w: Wycieczka, zamknij: () -> Unit, wybierz: (PrzystanekDnia) -> Unit) {
    var q by remember { mutableStateOf("") }
    val wsz = remember(st, w) { w.miejsca.filter { it.typ == "inne" }.map { PrzystanekDnia("wlasne", it.id) to it.nazwa } + st.pr.filter { it.otwarty }.map { PrzystanekDnia("szlak", it.id) to "${it.ref} ${it.nazwa}" } + st.ciekawe.map { PrzystanekDnia("miejsce", it.id) to it.nazwa } +
        st.inne.map { PrzystanekDnia("szlak", it.id) to it.nazwa } + st.przewodnik.miejsca.filter { it.punkt != null }.map { PrzystanekDnia("miejsce", "${it.id}") to it.nazwa } }
    val l = remember(q, wsz) { wsz.filter { q.isBlank() || pasuje(q, it.second) }.take(60) }
    AlertDialog(zamknij, { TextButton(zamknij) { Text("Zamknij") } }, title = { Text("Dodaj punkt") }, text = { Column { OutlinedTextField(q, { q = it }, Modifier.fillMaxWidth(), placeholder = { Text("Szlak albo miejsce") }, singleLine = true, leadingIcon = { Icon(Icons.Default.Search, null) })
        LazyColumn(Modifier.heightIn(max = 380.dp)) { items(l) { (x, n) -> Row(Modifier.fillMaxWidth().clickable { wybierz(x) }.heightIn(min = 48.dp).padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) { Icon(if (x.rodzaj == "szlak") Icons.Default.Hiking else Icons.Default.Place, null, Modifier.size(20.dp), MaterialTheme.colorScheme.primary); Text(n, Modifier.padding(start = 12.dp)) } } } } })
}

@Composable
private fun DodajMiejsce(typ0: String, szukaj: suspend (String) -> Result<List<Polozenie.Wynik>>, zamknij: () -> Unit, gotowe: (String, String, Punkt) -> Unit) {
    var typ by rememberSaveable { mutableStateOf(typ0) }; var q by rememberSaveable { mutableStateOf("") }; var wyniki by remember { mutableStateOf<List<Polozenie.Wynik>?>(null) }; var blad by remember { mutableStateOf<String?>(null) }; var trwa by remember { mutableStateOf(false) }; val zakres = rememberCoroutineScope()
    val start = { if (q.trim().length > 2 && !trwa) { trwa = true; blad = null; zakres.launch { szukaj(q).onSuccess { wyniki = it }.onFailure { blad = it.message ?: "Nie udało się wyszukać miejsca." }; trwa = false } } }
    AlertDialog(zamknij, { TextButton({ start() }, enabled = q.trim().length > 2 && !trwa) { Text("Szukaj") } }, dismissButton = { TextButton(zamknij) { Text("Anuluj") } }, title = { Text("Dodaj miejsce") }, text = { Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { for ((k, n) in listOf("hotel" to "Hotel", "inne" to "Inne", "lotnisko" to "Lotnisko")) Filtrujacy(typ == k, { typ = k }, n) }
        OutlinedTextField(q, { q = it.take(2000) }, Modifier.fillMaxWidth(), label = { Text("Nazwa, link albo współrzędne") }, supportingText = { Text("Najpewniej: Mapy Google → Udostępnij → Kopiuj link") }, maxLines = 3, keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search), keyboardActions = KeyboardActions(onSearch = { start() }))
        if (trwa) LinearWavyProgressIndicator(Modifier.fillMaxWidth()); blad?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        wyniki?.let { l -> if (l.isEmpty()) Text("Nic nie znaleziono. Wklej link z Map Google."); for (x in l) Surface({ gotowe(typ, x.nazwa.ifEmpty { when (typ) { "hotel" -> "Hotel"; "lotnisko" -> "Lotnisko"; else -> "Moje miejsce" } }, x.punkt) }, Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp), color = MaterialTheme.colorScheme.secondaryContainer) { Column(Modifier.padding(14.dp)) { Text(x.nazwa.ifEmpty { "Dodaj to miejsce" }, style = MaterialTheme.typography.titleSmall); Text(x.adres, style = MaterialTheme.typography.bodySmall) } } }
    } })
}

/** „Dodaj do planu” przy szlaku, miejscu i propozycji dnia. Bez przyszłej wycieczki przycisku nie ma. */
@Composable
fun DodajDoPlanu(st: Stan, p: List<PrzystanekDnia>, modifier: Modifier = Modifier) {
    val l = st.aktywne.filter { it.second.`do` >= "${LocalDate.now()}" }; if (l.isEmpty()) return
    var o by remember { mutableStateOf(false) }; val zapisz = LocalZapisWycieczki.current
    OutlinedButton({ o = true }, modifier) { Icon(Icons.Default.EventAvailable, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Do planu", maxLines = 1) }
    if (o) AlertDialog({ o = false }, { TextButton({ o = false }) { Text("Anuluj") } }, title = { Text("Na który dzień?") }, text = { Column(Modifier.verticalScroll(rememberScrollState())) { for ((id, w) in l) { Text(w.nazwa, Modifier.padding(top = 8.dp), style = MaterialTheme.typography.titleSmall)
        for (d in w.dni) Row(Modifier.fillMaxWidth().clickable { o = false; zapisz(id, w.zDniem(d.data, p), null) }.heightIn(min = 48.dp).padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) { Text(dzien(d.data), Modifier.width(110.dp)); Text(d.plan?.tytul ?: "wolny dzień", color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1) } } } })
}
