package pl.katalogator.madera.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import pl.katalogator.madera.*
import java.text.Normalizer

private fun prosty(t: String) = Normalizer.normalize(t.lowercase(), Normalizer.Form.NFD).replace(Regex("\\p{M}"), "").replace('ł', 'l')
fun pasuje(q: String, vararg t: String): Boolean = prosty(t.joinToString(" ")).let { c -> prosty(q).split(' ').filter { it.isNotBlank() }.all { it in c } }

enum class Filtr(val nazwa: String) { OTWARTE("Otwarte"), WSZYSTKIE("Wszystkie"), DO_PRZEJSCIA("Do przejścia"), LATWE("Łatwe"), KROTKIE("Do 2 godzin"), BEZPLATNE("Bezpłatne"), ZAMKNIETE("Zamknięte"), INNE("Bez numeru PR") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranSzlaki(st: Stan, klient: Klient, otworz: (String) -> Unit, ustawienia: () -> Unit, odswiez: () -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    var f by rememberSaveable { mutableStateOf(Filtr.OTWARTE) }
    var mapa by rememberSaveable { mutableStateOf(false) }
    val lista = remember(st, q, f) {
        (if (f == Filtr.INNE) st.inne else st.pr).filter { s ->
            when (f) {
                Filtr.OTWARTE -> s.otwarty; Filtr.ZAMKNIETE -> !s.otwarty; Filtr.BEZPLATNE -> !s.platny && s.otwarty; Filtr.LATWE -> s.trudnosc == 1; Filtr.KROTKIE -> s.czasMin in 1..120
                Filtr.DO_PRZEJSCIA -> s.otwarty && st.przejscia[s.id]?.zaliczony != true; else -> true
            } && (q.isBlank() || pasuje(q, s.ref, s.nazwa, s.start, s.meta))
        }
    }
    // nagłówek z panoramą zwija się razem z przewijaniem listy
    val gest = LocalDensity.current; val pasek = with(gest) { WindowInsets.statusBars.getTop(this).toDp() }
    val zakres = with(gest) { 104.dp.toPx() }; var zwiniete by rememberSaveable { mutableFloatStateOf(0f) }
    val zwijanie = remember(zakres) { object : NestedScrollConnection {
        override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset { if (available.y >= 0) return Offset.Zero; val b = zwiniete; zwiniete = (b - available.y).coerceIn(0f, zakres); return Offset(0f, b - zwiniete) }
        override fun onPostScroll(consumed: Offset, available: Offset, source: NestedScrollSource): Offset { if (available.y <= 0) return Offset.Zero; val b = zwiniete; zwiniete = (b - available.y).coerceIn(0f, zakres); return Offset(0f, b - zwiniete) }
    } }
    val pr = st.pr.filter { !it.portoSanto }; val zaliczone = pr.count { st.przejscia[it.id]?.zaliczony == true }
    Column(Modifier.fillMaxSize().nestedScroll(zwijanie)) {
        val z = zwiniete / zakres
        Box(Modifier.fillMaxWidth().height(pasek + 64.dp + with(gest) { (zakres - zwiniete).toDp() }).clipToBounds()) {
            Panorama(st.pr, { zwiniete / zakres }, Modifier.fillMaxSize())
            Row(Modifier.statusBarsPadding().fillMaxWidth().height(64.dp).padding(start = 18.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Szlaki Madery", Modifier.weight(1f), color = Color.White, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                IconButton(ustawienia) { Icon(if (st.polaczony) Icons.Default.CloudDone else Icons.Default.CloudOff, "Połączenie z Katalogatorem", tint = Color.White) }
            }
            if (st.gotowe) Row(Modifier.align(Alignment.BottomStart).padding(18.dp, 10.dp).graphicsLayer { alpha = (1 - z * 2).coerceIn(0f, 1f) }, verticalAlignment = Alignment.CenterVertically) {
                Pierscien(zaliczone, pr.size, 78.dp, kolor = Color(0xFF8CE8B4), tlo = Color.White.copy(alpha = .28f), napis = Color.White); Spacer(Modifier.width(12.dp))
                Column { Text(if (zaliczone == 0) "Pierwszy szlak czeka" else "${liczba(zaliczone, "szlak przebyty", "szlaki przebyte", "szlaków przebytych")}", color = Color.White, fontWeight = FontWeight.Bold)
                    Text("${st.pr.count { it.otwarty }} otwartych, ${st.pr.count { !it.otwarty }} zamkniętych", color = Color.White, style = MaterialTheme.typography.bodyMedium) }
            }
        }
        Column(Modifier.background(MaterialTheme.colorScheme.surface).padding(bottom = 4.dp)) {
            OutlinedTextField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp), placeholder = { Text("Szukaj szlaku lub miejsca") }, singleLine = true,
                leadingIcon = { Icon(Icons.Default.Search, null) }, trailingIcon = { if (q.isNotEmpty()) IconButton({ q = "" }) { Icon(Icons.Default.Close, "Wyczyść") } }, shape = RoundedCornerShape(28.dp))
            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(Filtr.entries) { x -> FilterChip(f == x, { f = x }, { Text(x.nazwa) }) }
            }
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(liczba(lista.size, "szlak", "szlaki", "szlaków"), style = MaterialTheme.typography.titleSmall)
                    Text("Status IFCN: ${st.statusZ}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                IconButton(odswiez) { Icon(Icons.Default.Refresh, "Odśwież status szlaków") }
                IconButton({ mapa = !mapa }) { Icon(if (mapa) Icons.AutoMirrored.Filled.List else Icons.Default.Map, if (mapa) "Lista" else "Mapa") }
            }
        }
        if (mapa) {
            val linie = remember(lista, st.przejscia) { lista.map { Linia(it.id, it.punkty, kolorSzlaku(it, st.przejscia[it.id])) } }
            Box(Modifier.fillMaxSize()) {
                Mapa(Modifier.fillMaxSize(), linie, naLinie = otworz)
                Legenda(Modifier.align(Alignment.TopStart).padding(10.dp), f == Filtr.INNE)
            }
        } else if (lista.isEmpty()) Pusto(Icons.Default.Hiking, "Brak szlaków", "Zmień filtr albo wyszukiwane słowo.")
        else LazyColumn(contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            itemsIndexed(lista, key = { _, s -> s.id }) { i, s -> val o = st.okladki[s.id]; KartaSzlaku(s, st.przejscia[s.id], o, o?.let { klient.miniatura(it.id) }, Modifier.wjazd(i).animateItem()) { otworz(s.id) } }
        }
    }
}

@Composable
private fun Legenda(modifier: Modifier, inne: Boolean) = Surface(modifier, RoundedCornerShape(10.dp), MaterialTheme.colorScheme.surfaceContainer.copy(alpha = .93f), shadowElevation = 2.dp) {
    Column(Modifier.padding(10.dp, 7.dp)) {
        for ((k, t) in (if (inne) listOf(Color(0xFF7A6A4F) to "bez numeru PR") else listOf(Zielen to "otwarty", Czerwien to "zamknięty")) + (Blekit to "przebyty"))
            Row(verticalAlignment = Alignment.CenterVertically) { Box(Modifier.size(18.dp, 5.dp).clip(RoundedCornerShape(3.dp)).background(k)); Spacer(Modifier.width(7.dp)); Text(t, fontSize = 12.sp) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranSzlaku(st: Stan, id: String, klient: Klient, wroc: () -> Unit, oznacz: (String, Boolean?) -> Unit, zdjecie: (List<Zdjecie>, Int) -> Unit) {
    val s = st.szlak(id) ?: return
    val p = st.przejscia[id]; val ctx = LocalContext.current
    val zdj = remember(st.zdjecia, st.filmy, id) { Dopasowanie.przySzlaku(s, st.widoczne) }
    var pelna by rememberSaveable { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    val start = s.punkty.firstOrNull()?.firstOrNull(); val koniec = s.punkty.lastOrNull()?.lastOrNull()
    val linie = remember(s, p) { listOf(Linia(s.id, s.punkty, kolorSzlaku(s, p), 5.5f)) }
    val pinezki = remember(s) {
        listOfNotNull(start?.let { Pinezka("start", it, android.graphics.Color.rgb(31, 107, 69), "S") },
            koniec?.takeIf { start == null || odleglosc(it, start) > 100 }?.let { Pinezka("meta", it, android.graphics.Color.rgb(198, 55, 44), "M") })
    }
    val mapa: @Composable (Modifier, Boolean) -> Unit = { m, z ->
        Mapa(m, linie, pinezki, if (z) zdj else emptyList(), { klient.miniatura(it.id) }, s.punkty.flatten(), s.id to z, rysujLinie = !z, naZdjecia = { l -> zdjecie(l, 0) })
    }
    if (pelna) {
        androidx.activity.compose.BackHandler { pelna = false }
        Box(Modifier.fillMaxSize()) {
            mapa(Modifier.fillMaxSize(), true)
            FilledIconButton({ pelna = false }, Modifier.statusBarsPadding().padding(12.dp)) { Icon(Icons.Default.FullscreenExit, "Zmniejsz mapę") }
        }
        return
    }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
        TopAppBar({ Text(if (s.pr) s.ref else "Szlak") }, navigationIcon = { IconButton(wroc) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } },
            colors = belka(), actions = {
                IconButton({ menu = true }) { Icon(Icons.Default.MoreVert, "Więcej") }
                DropdownMenu(menu, { menu = false }) {
                    DropdownMenuItem({ Text("Oznacz jako przebyty") }, { menu = false; oznacz(id, true) })
                    DropdownMenuItem({ Text("Oznacz jako nieprzebyty") }, { menu = false; oznacz(id, false) })
                    DropdownMenuItem({ Text("Rozpoznaj automatycznie") }, { menu = false; oznacz(id, null) })
                }
            })
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
            Box(Modifier.fillMaxWidth().height(290.dp)) {
                mapa(Modifier.fillMaxSize(), false)
                FilledTonalButton({ pelna = true }, Modifier.align(Alignment.BottomCenter).padding(12.dp)) { Icon(Icons.Default.Fullscreen, null); Spacer(Modifier.width(6.dp)); Text("Powiększ mapę") }
            }
            Column(Modifier.padding(horizontal = 18.dp)) {
                Spacer(Modifier.height(16.dp))
                Text(s.nazwa, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                if (s.start.isNotEmpty()) Text("${s.start} → ${s.meta}", style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) { if (s.pr) { StanSzlaku(s); Oplata(s) }; OznaczeniePrzejscia(p) }
                if (s.pr && (!s.otwarty || s.uwaga.isNotEmpty())) Ostrzezenie(s, st.statusZ)
                Row(Modifier.fillMaxWidth().padding(top = 14.dp), Arrangement.spacedBy(10.dp)) {
                    val w = Modifier.weight(1f)
                    Parametr(Icons.Default.Straighten, km(s.kmRazem), if (s.tamIzPowrotem) "tam i z powrotem" else "w jedną stronę", w)
                    if (s.czasMin > 0) Parametr(Icons.Default.Schedule, czas(s.czasMin), "czas przejścia", w)
                    if (s.trudnosc > 0) Parametr(Icons.Default.Terrain, trudnosc(s.trudnosc), "trudność", w)
                    else if (s.profil.isNotEmpty()) Parametr(Icons.Default.Terrain, "${s.profil.maxOf { it[1] }} m", "najwyżej", w)
                }
                Row(Modifier.fillMaxWidth().padding(top = 14.dp), Arrangement.spacedBy(10.dp)) {
                    val cel = s.parkingi.firstOrNull()?.punkt ?: start
                    if (cel != null) Button({ nawiguj(ctx, cel) }, Modifier.weight(1f)) { Icon(Icons.Default.Directions, null); Spacer(Modifier.width(6.dp)); Text(if (s.parkingi.isNotEmpty()) "Dojazd na parking" else "Dojazd na start") }
                }
                Parkingi(s, start)
                if (s.pr) KartaOplaty(s)
                if (s.opis.isNotEmpty()) { Naglowek("O szlaku"); SelectionContainer { Text(s.opis, style = MaterialTheme.typography.bodyLarge, lineHeight = 25.sp) } }
                if (s.rady.isNotEmpty()) Surface(Modifier.fillMaxWidth().padding(top = 14.dp), RoundedCornerShape(12.dp), MaterialTheme.colorScheme.primaryContainer) {
                    Row(Modifier.padding(14.dp)) { Icon(Icons.Default.Lightbulb, null, tint = MaterialTheme.colorScheme.onPrimaryContainer); Spacer(Modifier.width(10.dp)); Text(s.rady, color = MaterialTheme.colorScheme.onPrimaryContainer) }
                }
                if (s.profil.size > 2) { Naglowek("Profil wysokości"); Profil(s) }
                Naglowek("Twoje przejścia"); MojePrzejscia(p, st.polaczony) { oznacz(id, true) }
            }
            if (zdj.isNotEmpty()) {
                Naglowek("Twoje zdjęcia z trasy (${zdj.size})", Modifier.padding(horizontal = 18.dp))
                LazyRow(contentPadding = PaddingValues(horizontal = 18.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    itemsIndexed(zdj.take(80)) { i, z -> AsyncImage(klient.miniatura(z.id), data(z.data), Modifier.size(120.dp).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceVariant).clickable { zdjecie(zdj, i) }, contentScale = ContentScale.Crop) }
                }
            }
            Text("Ślad: © autorzy OpenStreetMap (ODbL)" + if (s.pr) ". Status: IFCN, ${st.statusZ}." else "", Modifier.padding(18.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.navigationBarsPadding().height(12.dp))
        }
    }
}

@Composable
private fun Ostrzezenie(s: Szlak, z: String) = Surface(Modifier.fillMaxWidth().padding(top = 12.dp), RoundedCornerShape(12.dp), (if (s.otwarty) Bursztyn else Czerwien).copy(alpha = .13f)) {
    Row(Modifier.padding(12.dp)) {
        Icon(Icons.Default.Warning, null, tint = if (s.otwarty) Bursztyn else Czerwien); Spacer(Modifier.width(10.dp))
        Column {
            Text(if (s.otwarty) "Otwarty, ale są uwagi" else "Szlak zamknięty – nie wchodź", fontWeight = FontWeight.SemiBold)
            if (s.uwaga.isNotEmpty()) Text("Komunikat IFCN (po portugalsku): ${s.uwaga}", style = MaterialTheme.typography.bodyMedium)
            Text("Stan z $z. Przed wyjściem odśwież status na liście szlaków.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun Parkingi(s: Szlak, start: Punkt?) {
    val ctx = LocalContext.current; val schowek = LocalClipboardManager.current
    Naglowek("Parking")
    if (s.dojscie.isNotEmpty()) Text(s.dojscie, Modifier.padding(bottom = 8.dp))
    @Composable fun Wiersz(p: Parking, opis: String) = Surface(Modifier.fillMaxWidth().padding(bottom = 8.dp), RoundedCornerShape(12.dp), MaterialTheme.colorScheme.surfaceContainer) {
        Row(Modifier.clickable { nawiguj(ctx, p.punkt) }.padding(12.dp, 8.dp, 4.dp, 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(34.dp).clip(RoundedCornerShape(8.dp)).background(Blekit), Alignment.Center) { Text("P", color = Color.White, fontWeight = FontWeight.Black, fontSize = 20.sp) }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(p.adres.ifEmpty { p.nazwa }, fontWeight = FontWeight.SemiBold)
                Text(listOfNotNull(p.nazwa.takeIf { p.adres.isNotEmpty() }, opis, if (p.miejsc > 0) liczba(p.miejsc, "miejsce", "miejsca", "miejsc") else null, if (p.platny) "płatny" else null).joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(kodPlus(p.punkt), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
            }
            IconButton({ schowek.setText(androidx.compose.ui.text.AnnotatedString(listOf(p.adres, kodPlus(p.punkt)).filter { it.isNotEmpty() }.joinToString(", "))) }) { Icon(Icons.Default.ContentCopy, "Kopiuj adres parkingu", Modifier.size(20.dp)) }
        }
    }
    fun m(p: Parking, gdzie: String) = if (p.m >= 1000) "${km(p.m / 1000.0)} $gdzie" else "${p.m} m $gdzie"
    for (p in s.parkingi) Wiersz(p, m(p, "od startu"))
    if (s.parkingi.isEmpty() && start != null) Text("OpenStreetMap nie ma parkingu przy początku tego szlaku. Kod miejsca startu: ${kodPlus(start)}", Modifier.padding(bottom = 8.dp), color = MaterialTheme.colorScheme.onSurfaceVariant)
    if (s.parkingiMeta.isNotEmpty()) { Text("Przy końcu szlaku" + if (s.meta.isNotEmpty()) " (${s.meta})" else "", Modifier.padding(vertical = 6.dp), style = MaterialTheme.typography.labelLarge); for (p in s.parkingiMeta.take(2)) Wiersz(p, m(p, "od końca")) }
}

@Composable
private fun KartaOplaty(s: Szlak) {
    val ctx = LocalContext.current; Naglowek("Opłata")
    Surface(Modifier.fillMaxWidth(), RoundedCornerShape(14.dp), MaterialTheme.colorScheme.surfaceContainer) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (!s.platny) Text("Bez opłaty. Tym szlakiem zarządza ${s.zarzadca.ifEmpty { "inna instytucja" }}, a taksa dotyczy tylko szlaków IFCN.")
            else {
                Row(verticalAlignment = Alignment.CenterVertically) { Text(zl(Cennik.cena(s)), style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary); Spacer(Modifier.width(10.dp)); Text("za osobę powyżej 12 lat") }
                Text(when (s.ref) {
                    "PR 1" -> "Cała trasa do Pico Ruivo. Bilet obejmuje też PR 1.1, PR 1.2 i PR 1.3. Tylko do miradouro Pedra Rija i z powrotem: ${zl(Cennik.JEDEN)}."
                    "PR 1.1", "PR 1.2", "PR 1.3" -> "Jest w cenie biletu na PR 1 (${zl(Cennik.PR1)}), jeśli idziesz oboma szlakami."
                    else -> "Dwa lub więcej szlaków jednego dnia: razem ${zl(Cennik.DZIEN)}. Na 3 dni ${zl(Cennik.TRZY_DNI)}, na 7 dni ${zl(Cennik.TYDZIEN)} (bez PR 1). Portal sam wybiera najtańszą opcję."
                })
                Text("Dzieci do 12 lat i mieszkańcy Madery nie płacą, ale też muszą mieć rezerwację na konkretną godzinę.", style = MaterialTheme.typography.bodyMedium)
                Text("Taksy IFCN na ${Cennik.ROK}, stan z ${data(Cennik.STAN)}. Aktualną kwotę pokaże portal SIMplifica.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                OutlinedButton({ otworz(ctx, Cennik.REZERWACJA) }, Modifier.fillMaxWidth()) { Icon(Icons.Default.ConfirmationNumber, null); Spacer(Modifier.width(6.dp)); Text("Zarezerwuj w SIMplifica") }
            }
        }
    }
}

@Composable
private fun Parametr(i: androidx.compose.ui.graphics.vector.ImageVector, w: String, o: String, m: Modifier) = Surface(m, RoundedCornerShape(12.dp), MaterialTheme.colorScheme.surfaceContainer) {
    Column(Modifier.padding(10.dp, 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(i, null, tint = MaterialTheme.colorScheme.primary); Text(w, fontWeight = FontWeight.Bold, maxLines = 1); Text(o, fontSize = 11.sp, lineHeight = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

@Composable
private fun Profil(s: Szlak) {
    val lin = MaterialTheme.colorScheme.primary; val siatka = MaterialTheme.colorScheme.outlineVariant
    val lo = s.profil.minOf { it[1] }; val hi = s.profil.maxOf { it[1] }
    val rys by narysowanie(s.id, 1500, 250); var palec by remember { mutableStateOf<Float?>(null) }; val naj = MaterialTheme.colorScheme.onSurface
    val wsk = palec?.let { f -> val m = f * s.profil.last()[0]; s.profil.minBy { kotlin.math.abs(it[0] - m) } }
    Text(wsk?.let { "${km(Math.round(it[0] / 100.0) / 10.0)} od startu: ${it[1]} m n.p.m." } ?: "Przesuń palcem po wykresie, żeby odczytać wysokość", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    Row {
        Column(Modifier.height(120.dp).padding(end = 6.dp), Arrangement.SpaceBetween) { Text("$hi m", fontSize = 11.sp); Text("$lo m", fontSize = 11.sp) }
        Canvas(Modifier.weight(1f).height(120.dp).pointerInput(s.id) { detectHorizontalDragGestures({ palec = (it.x / size.width).coerceIn(0f, 1f) }, { palec = null }, { palec = null }) { c, _ -> c.consume(); palec = (c.position.x / size.width).coerceIn(0f, 1f) } }
            .pointerInput(s.id) { detectTapGestures { palec = (it.x / size.width).coerceIn(0f, 1f) } }) {
            val d = s.profil.last()[0].coerceAtLeast(1).toFloat(); val h = (hi - lo).coerceAtLeast(60).toFloat()
            fun o(q: List<Int>) = Offset(q[0] / d * size.width, size.height - 4 - (q[1] - lo) / h * (size.height - 8))
            for (i in 0..2) drawLine(siatka, Offset(0f, size.height * i / 2), Offset(size.width, size.height * i / 2))
            val l = Path(); s.profil.forEachIndexed { i, q -> val z = o(q); if (i == 0) l.moveTo(z.x, z.y) else l.lineTo(z.x, z.y) }
            val pole = Path().apply { addPath(l); lineTo(size.width, size.height); lineTo(0f, size.height); close() }
            clipRect(right = size.width * rys) { drawPath(pole, Brush.verticalGradient(listOf(lin.copy(alpha = .35f), lin.copy(alpha = .04f)))); drawPath(l, lin, style = Stroke(2.5.dp.toPx(), join = StrokeJoin.Round)) }
            wsk?.let { val z = o(it); drawLine(naj.copy(alpha = .5f), Offset(z.x, 0f), Offset(z.x, size.height), 1.dp.toPx()); drawCircle(Color.White, 7.dp.toPx(), z); drawCircle(Bursztyn, 5.dp.toPx(), z) }
        }
    }
    Text("Wysokości z modelu terenu. W wąwozach i tunelach są przybliżone, więc płaska lewada może wyglądać na pofalowaną.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
}

@Composable
private fun MojePrzejscia(p: Przejscie?, polaczony: Boolean, oznacz: () -> Unit) {
    val dni = p?.daty.orEmpty().joinToString(", ") { data(it) }
    val t = when (p?.dowod) {
        Dowod.SLAD -> "Przebyty: $dni. Ślad GPS pokrywa ${(p.pokrycie * 100).toInt()}% trasy."
        Dowod.RECZNIE -> "Oznaczony przez Ciebie jako przebyty."
        Dowod.CZESCIOWO -> "Ślad GPS pokrywa ${(p.pokrycie * 100).toInt()}% trasy ($dni)."
        Dowod.ZDJECIA -> "Prawdopodobnie przebyty: $dni. Zdjęcia z tego dnia leżą wzdłuż trasy, ale nie ma pełnego śladu GPS."
        Dowod.MARSZ -> "Prawdopodobnie przebyty: $dni. Oś czasu Google ma tu marsz o podobnej długości, bez śladu GPS."
        else -> if (polaczony) "Nie znalazłem tu Twojego śladu ani zdjęć." else "Połącz aplikację z Katalogatorem, żeby zobaczyć swoje przejścia."
    }
    Text(t, style = MaterialTheme.typography.bodyLarge)
    if (p?.zaliczony != true) TextButton(oznacz, contentPadding = PaddingValues(0.dp)) { Text("Oznacz jako przebyty") }
}
