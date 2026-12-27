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

enum class Filtr(val nazwa: String) { OTWARTE("Otwarte"), WSZYSTKIE("Wszystkie"), DO_PRZEJSCIA("Do przejścia"), LATWE("Łatwe"), KROTKIE("Do 2 godzin"), ZAMKNIETE("Zamknięte"), INNE("Bez numeru PR") }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun EkranSzlaki(st: Stan, klient: Klient, otworz: (String) -> Unit, odswiez: () -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    var f by rememberSaveable { mutableStateOf(Filtr.OTWARTE) }
    var mapa by rememberSaveable { mutableStateOf(false) }
    val lista = remember(st, q, f) {
        (if (f == Filtr.INNE) st.inne else st.pr).filter { s ->
            when (f) {
                Filtr.OTWARTE -> s.otwarty; Filtr.ZAMKNIETE -> !s.otwarty; Filtr.LATWE -> s.trudnosc == 1; Filtr.KROTKIE -> s.czasMin in 1..120
                Filtr.DO_PRZEJSCIA -> s.otwarty && st.przejscia[s.id]?.zaliczony != true; else -> true
            } && (q.isBlank() || pasuje(q, s.ref, s.nazwa, s.start, s.meta))
        }
    }
    Column(Modifier.fillMaxSize()) {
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
            items(lista, key = { it.id }) { s -> val o = st.okladki[s.id]; KartaSzlaku(s, st.przejscia[s.id], o, o?.let { klient.miniatura(it.id) }) { otworz(s.id) } }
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
    val zdj = remember(st.zdjecia, id) { Dopasowanie.przySzlaku(s, st.zdjecia) }
    var pelna by rememberSaveable { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    val start = s.punkty.firstOrNull()?.firstOrNull(); val koniec = s.punkty.lastOrNull()?.lastOrNull()
    val linie = remember(s, p) { listOf(Linia(s.id, s.punkty, kolorSzlaku(s, p), 5.5f)) }
    val pinezki = remember(s) {
        listOfNotNull(start?.let { Pinezka("start", it, android.graphics.Color.rgb(31, 107, 69), "S") },
            koniec?.takeIf { start == null || odleglosc(it, start) > 100 }?.let { Pinezka("meta", it, android.graphics.Color.rgb(198, 55, 44), "M") })
    }
    val mapa: @Composable (Modifier, Boolean) -> Unit = { m, z ->
        Mapa(m, linie, pinezki, if (z) zdj else emptyList(), { klient.miniatura(it.id, it.film) }, s.punkty.flatten(), s.id to z, naZdjecia = { l -> zdjecie(l, 0) })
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
                Row(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) { if (s.pr) StanSzlaku(s); OznaczeniePrzejscia(p) }
                if (s.pr && (!s.otwarty || s.uwaga.isNotEmpty())) Ostrzezenie(s, st.statusZ)
                Row(Modifier.fillMaxWidth().padding(top = 14.dp), Arrangement.spacedBy(10.dp)) {
                    val w = Modifier.weight(1f)
                    Parametr(Icons.Default.Straighten, km(s.kmRazem), if (s.tamIzPowrotem) "tam i z powrotem" else "w jedną stronę", w)
                    if (s.czasMin > 0) Parametr(Icons.Default.Schedule, czas(s.czasMin), "czas przejścia", w)
                    if (s.trudnosc > 0) Parametr(Icons.Default.Terrain, trudnosc(s.trudnosc), "trudność", w)
                    else if (s.profil.isNotEmpty()) Parametr(Icons.Default.Terrain, "${s.profil.maxOf { it[1] }} m", "najwyżej", w)
                }
                Row(Modifier.fillMaxWidth().padding(top = 14.dp), Arrangement.spacedBy(10.dp)) {
                    if (start != null) Button({ nawiguj(ctx, start) }, Modifier.weight(1f)) { Icon(Icons.Default.Directions, null); Spacer(Modifier.width(6.dp)); Text("Dojazd na start") }
                    if (s.platny) OutlinedButton({ otworz(ctx, "https://simplifica.madeira.gov.pt/") }, Modifier.weight(1f)) { Text("Opłata i rezerwacja") }
                }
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
                    itemsIndexed(zdj.take(80)) { i, z -> AsyncImage(klient.miniatura(z.id, z.film), data(z.data), Modifier.size(120.dp).clip(RoundedCornerShape(10.dp)).background(MaterialTheme.colorScheme.surfaceVariant).clickable { zdjecie(zdj, i) }, contentScale = ContentScale.Crop) }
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
private fun Parametr(i: androidx.compose.ui.graphics.vector.ImageVector, w: String, o: String, m: Modifier) = Surface(m, RoundedCornerShape(12.dp), MaterialTheme.colorScheme.surfaceContainer) {
    Column(Modifier.padding(10.dp, 12.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(i, null, tint = MaterialTheme.colorScheme.primary); Text(w, fontWeight = FontWeight.Bold, maxLines = 1); Text(o, fontSize = 11.sp, lineHeight = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

@Composable
private fun Profil(s: Szlak) {
    val lin = MaterialTheme.colorScheme.primary; val siatka = MaterialTheme.colorScheme.outlineVariant
    val lo = s.profil.minOf { it[1] }; val hi = s.profil.maxOf { it[1] }
    Row {
        Column(Modifier.height(120.dp).padding(end = 6.dp), Arrangement.SpaceBetween) { Text("$hi m", fontSize = 11.sp); Text("$lo m", fontSize = 11.sp) }
        Canvas(Modifier.weight(1f).height(120.dp)) {
            val d = s.profil.last()[0].coerceAtLeast(1).toFloat(); val h = (hi - lo).coerceAtLeast(60).toFloat()
            fun o(q: List<Int>) = Offset(q[0] / d * size.width, size.height - 4 - (q[1] - lo) / h * (size.height - 8))
            for (i in 0..2) drawLine(siatka, Offset(0f, size.height * i / 2), Offset(size.width, size.height * i / 2))
            val l = Path(); s.profil.forEachIndexed { i, q -> val z = o(q); if (i == 0) l.moveTo(z.x, z.y) else l.lineTo(z.x, z.y) }
            val pole = Path().apply { addPath(l); lineTo(size.width, size.height); lineTo(0f, size.height); close() }
            drawPath(pole, Brush.verticalGradient(listOf(lin.copy(alpha = .35f), lin.copy(alpha = .04f)))); drawPath(l, lin, style = Stroke(2.5.dp.toPx(), join = StrokeJoin.Round))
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
