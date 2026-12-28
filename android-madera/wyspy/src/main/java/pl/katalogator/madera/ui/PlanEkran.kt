package pl.katalogator.madera.ui

import androidx.compose.animation.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import pl.katalogator.madera.*
import java.time.DayOfWeek
import java.time.LocalDate
import kotlin.math.roundToInt

fun zl(v: Double): String = if (v % 1.0 == 0.0) "${v.toInt()} €" else String.format(java.util.Locale("pl"), "%.2f €", v)
private val DNI = mapOf(DayOfWeek.MONDAY to "pon.", DayOfWeek.TUESDAY to "wt.", DayOfWeek.WEDNESDAY to "śr.", DayOfWeek.THURSDAY to "czw.", DayOfWeek.FRIDAY to "pt.", DayOfWeek.SATURDAY to "sob.", DayOfWeek.SUNDAY to "niedz.")
private fun dzien(d: LocalDate, dzis: LocalDate) = when (d) { dzis -> "Dziś"; dzis.plusDays(1) -> "Jutro"; else -> "${DNI[d.dayOfWeek]} ${d.dayOfMonth}.${"%02d".format(d.monthValue)}" }

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun EkranPlan(st: Stan, zmien: (Preferencje) -> Unit, planuj: (Boolean) -> Unit, zapiszKlucz: (String) -> Unit, otworz: (Etap) -> Unit) {
    val p = st.prefs; val dzis = LocalDate.now(); var kluczOkno by rememberSaveable { mutableStateOf(false) }; var wiecej by rememberSaveable { mutableStateOf(false) }
    val lista = rememberLazyListState(); var liczyl by remember { mutableStateOf(false) }
    LaunchedEffect(st.planTrwa) { if (liczyl && !st.planTrwa && st.planBlad == null && st.plany.isNotEmpty()) lista.animateScrollToItem(1); liczyl = st.planTrwa }   // gotowy plan jest pod ustawieniami
    LazyColumn(Modifier.fillMaxSize(), lista, contentPadding = PaddingValues(bottom = 28.dp)) {
        item {
            LazyRow(contentPadding = PaddingValues(16.dp, 10.dp, 16.dp, 2.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items((0..9).map { dzis.plusDays(it.toLong()) }) { d -> Filtrujacy(p.data == "$d", { zmien(p.copy(data = "$d")) }, dzien(d, dzis)) }
            }
            LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                item { Text("Nocleg:", Modifier.padding(top = 14.dp), style = MaterialTheme.typography.labelLarge) }
                items(Planer.BAZY.keys.toList()) { b -> Filtrujacy(p.baza == b, { zmien(p.copy(baza = b)) }, b) }
            }
            Column(Modifier.padding(horizontal = 16.dp)) {
                Suwak("Wyjazd", Planer.godzina(p.wyjazd), p.wyjazd / 30f, 10f..26f, 15) { zmien(p.copy(wyjazd = it.roundToInt() * 30)) }
                Suwak("Czas na wycieczkę", "${p.godzin} h", p.godzin.toFloat(), 3f..13f, 9) { zmien(p.copy(godzin = it.roundToInt())) }
                if (WYSPA.rodzaje) Przelacznik(listOf("" to "Wszystko", "pieszy" to "Pieszo", "trail" to "Trail"), p.rodzaj, Modifier.fillMaxWidth().padding(vertical = 8.dp)) { zmien(p.copy(rodzaj = it)) }
                Text("Trudność", Modifier.padding(top = 8.dp), style = MaterialTheme.typography.labelLarge)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(1 to "Łatwe", 2 to "Do średnich", 3 to "Wszystkie").forEach { (t, n) -> Filtrujacy(p.trudnosc == t, { zmien(p.copy(trudnosc = t)) }, n) }
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Filtrujacy(p.tylkoNowe, { zmien(p.copy(tylkoNowe = !p.tylkoNowe)) }, "Tylko nieprzebyte")
                    Filtrujacy(p.bezplatne, { zmien(p.copy(bezplatne = !p.bezplatne)) }, "Tylko bezpłatne")
                    Filtrujacy(p.przystanki, { zmien(p.copy(przystanki = !p.przystanki)) }, "Widoki i jedzenie")
                }
                if (WYSPA.ifcn) Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Osoby powyżej 12 lat (spoza Madery)", Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    IconButton({ zmien(p.copy(osob = (p.osob - 1).coerceAtLeast(1))) }) { Icon(Icons.Default.RemoveCircleOutline, "Mniej osób") }
                    Text("${p.osob}", fontWeight = FontWeight.Bold); IconButton({ zmien(p.copy(osob = (p.osob + 1).coerceAtMost(12))) }) { Icon(Icons.Default.AddCircleOutline, "Więcej osób") }
                }
                var z by rememberSaveable { mutableStateOf(p.zyczenia) }
                OutlinedTextField(z, { z = it.take(500); zmien(p.copy(zyczenia = z)) }, Modifier.fillMaxWidth(), placeholder = { Text("Życzenia dla AI, np. ${if (WYSPA.ifcn) "wodospady, bez tuneli" else "plaża po trasie, bez stromych zejść"}, kawa z widokiem") }, minLines = 1, maxLines = 3, shape = RoundedCornerShape(16.dp))
                Spacer(Modifier.height(12.dp))
                Button({ if (st.maKluczAI) planuj(true) else kluczOkno = true }, Modifier.fillMaxWidth().height(54.dp), enabled = !st.planTrwa, shape = RoundedCornerShape(16.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = Color.Transparent, disabledContainerColor = MaterialTheme.colorScheme.surfaceVariant), contentPadding = PaddingValues()) {
                    Box(Modifier.fillMaxSize().then(if (st.planTrwa) Modifier else Modifier.background(Brush.horizontalGradient(listOf(Zielen, Blekit)))), Alignment.Center) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            if (st.planTrwa) LoadingIndicator(Modifier.size(32.dp)) else Icon(Icons.Default.AutoAwesome, null, tint = Color.White)
                            Spacer(Modifier.width(10.dp)); Text(st.planEtap ?: "Zaplanuj z AI", color = if (st.planTrwa) MaterialTheme.colorScheme.onSurfaceVariant else Color.White, fontWeight = FontWeight.Bold)
                        }
                    }
                }
                Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                    TextButton({ planuj(false) }, enabled = !st.planTrwa) { Text("Szybki plan bez AI") }
                    TextButton({ kluczOkno = !kluczOkno }) { Icon(Icons.Default.Key, null, Modifier.size(18.dp)); Spacer(Modifier.width(4.dp)); Text(if (st.maKluczAI) "Klucz AI" else "Włącz darmowe AI") }
                }
                AnimatedVisibility(kluczOkno) { PanelKlucza(st.maKluczAI, { kluczOkno = false }) { zapiszKlucz(it); kluczOkno = false } }
                st.planBlad?.let { Surface(Modifier.fillMaxWidth(), RoundedCornerShape(12.dp), MaterialTheme.colorScheme.errorContainer) { Text(it, Modifier.padding(12.dp), color = MaterialTheme.colorScheme.onErrorContainer) } }
            }
        }
        if (st.plany.isEmpty() && !st.planTrwa) item { Text("Wybierz dzień i nocleg, a aplikacja ułoży trasę z dojazdami, parkingami, prognozą i ciekawymi miejscami po drodze. Bez AI też działa.", Modifier.padding(20.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) }
        itemsIndexed(st.plany, key = { i, x -> "$i${x.tytul}${x.zrodlo}" }) { i, x -> KartaPlanu(x, st, Modifier.padding(16.dp, 10.dp).wjazd(i), i == 0, otworz) }
        if (st.plany.isNotEmpty()) item {
            TextButton({ wiecej = !wiecej }, Modifier.padding(horizontal = 8.dp)) { Text("Skąd te dane?") }
            AnimatedVisibility(wiecej) { Text("Dojazdy to szacunek z odległości, bez korków; sprawdź je w nawigacji. Czasy marszu są orientacyjne. Prognoza: Open-Meteo (CC BY 4.0). ${if (WYSPA.ifcn) "Ceny: taksy IFCN ${Cennik.ROK}, stan z ${data(Cennik.STAN)}. " else ""}" +
                "AI wybiera tylko z listy otwartych szlaków i miejsc z Twojego przewodnika, a godziny i koszty liczy aplikacja.", Modifier.padding(20.dp, 0.dp), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
    }
}


@Composable
private fun Suwak(n: String, w: String, v: Float, zakres: ClosedFloatingPointRange<Float>, kroki: Int, zmiana: (Float) -> Unit) = Row(verticalAlignment = Alignment.CenterVertically) {
    Column(Modifier.width(118.dp)) { Text(n, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant); Text(w, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold) }
    Slider(v, zmiana, Modifier.weight(1f), valueRange = zakres, steps = kroki)
}

@Composable
private fun PanelKlucza(jest: Boolean, zamknij: () -> Unit, zapisz: (String) -> Unit) {
    var k by remember { mutableStateOf("") }; val ctx = LocalContext.current
    Surface(Modifier.fillMaxWidth().padding(bottom = 10.dp), RoundedCornerShape(16.dp), MaterialTheme.colorScheme.surfaceContainer, shadowElevation = 2.dp) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Default.AutoAwesome, null, tint = MaterialTheme.colorScheme.primary); Spacer(Modifier.width(8.dp)); Text("Darmowe AI od Google", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
                IconButton(zamknij) { Icon(Icons.Default.Close, "Zamknij") } }
            Text("1. Otwórz Google AI Studio i zaloguj się kontem Google.\n2. Utwórz klucz API. Nie włączaj płatności, wtedy korzystanie jest darmowe, z dziennym limitem.\n3. Skopiuj klucz i wklej go tutaj.")
            OutlinedButton({ otworz(ctx, "https://aistudio.google.com/apikey") }) { Icon(Icons.Default.OpenInNew, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Otwórz AI Studio") }
            OutlinedTextField(k, { k = it }, Modifier.fillMaxWidth(), label = { Text(if (jest) "Nowy klucz API" else "Klucz API") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { Button({ zapisz(k.trim()) }, enabled = k.trim().length > 20) { Text("Zapisz klucz") }; if (jest) TextButton({ zapisz("") }) { Text("Usuń klucz") } }
            Text("Klucz zostaje w tym telefonie. Google dostaje listę szlaków z oznaczeniem przebytych, nazwy miejsc z przewodnika, miejscowość noclegu i Twoje życzenia, a w darmowym planie może użyć tych danych do ulepszania usług. Zdjęć, śladów GPS ani opisów z przewodnika aplikacja nie wysyła.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun KartaPlanu(x: PlanDnia, st: Stan, m: Modifier, rozwin: Boolean, otworz: (Etap) -> Unit) {
    var otwarta by rememberSaveable { mutableStateOf(rozwin) }; val ctx = LocalContext.current; val p = x.prefs
    Card(m.fillMaxWidth().animateContentSize(), shape = MaterialTheme.shapes.large, colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainerLow)) {
        Column(Modifier.fillMaxWidth().clickable { otwarta = !otwarta }.background(Brush.linearGradient(if (x.zrodlo.startsWith("AI")) listOf(Ciemna, Blekit) else listOf(Ciemna, Zielen))).padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(if (x.zrodlo.startsWith("AI")) Icons.Default.AutoAwesome else Icons.Default.Route, null, Modifier.size(16.dp), Color.White); Spacer(Modifier.width(6.dp))
                Text(x.zrodlo + if (p.data.isNotEmpty()) " · ${data(p.data)}" else "", Modifier.weight(1f), color = Color.White.copy(alpha = .85f), style = MaterialTheme.typography.labelMedium)
                Icon(if (otwarta) Icons.Default.ExpandLess else Icons.Default.ExpandMore, if (otwarta) "Zwiń" else "Rozwiń", tint = Color.White)
            }
            Text(x.tytul, color = Color.White, style = MaterialTheme.typography.headlineSmall)
            Text("${Planer.godzina(p.wyjazd)}–${Planer.godzina(x.powrot)}  ·  " + (if (!WYSPA.ifcn) "szczegóły wstępu przy trasach" else if (x.kosztOsoba == 0.0) "bez opłat za szlaki" else "opłaty za szlaki: ${zl(x.kosztOsoba * p.osob)} (${liczba(p.osob, "osoba", "osoby", "osób")})"), color = Color.White, fontWeight = FontWeight.Medium)
            if (x.pogoda.isNotEmpty()) Text(x.pogoda.replaceFirstChar { it.uppercase() }, color = Color.White.copy(alpha = .9f), style = MaterialTheme.typography.bodySmall)
        }
        if (otwarta) Column(Modifier.padding(16.dp)) {
            if (x.opis.isNotEmpty()) Text(x.opis, Modifier.padding(bottom = 10.dp))
            for (o in x.ostrzezenia) Row(Modifier.padding(bottom = 8.dp)) { Icon(Icons.Default.Warning, null, Modifier.size(18.dp), MaterialTheme.colorScheme.tertiary); Spacer(Modifier.width(8.dp)); Text(o, style = MaterialTheme.typography.bodyMedium) }
            Os(Icons.Default.Hotel, Zielen, "${Planer.godzina(p.wyjazd)}  ${p.baza}", "Wyjazd", false)
            for (e in x.etapy) {
                if (e.dojazdMin > 0) Dojazd(e.dojazdMin, e.dojazdKm)
                val s = if (e.szlak) st.szlak(e.id) else null; val cie = st.ciekawe.find { it.id == e.id }; val k = if (s == null && cie == null) Kategoria.z(st.przewodnik.miejsca.find { "${it.id}" == e.id }?.kategoria ?: "") else null
                val park = s?.parkingi?.firstOrNull()
                Os(if (cie != null) ikona(Dzial.z(cie.kategoria)) else if (k == null) Icons.Default.Hiking else ikona(k), if (cie != null) Bursztyn else if (k == null) Zielen else kolor(k), "${Planer.godzina(e.przyjazd)}  ${s?.ref?.plus(" ").orEmpty()}${e.nazwa}",
                    listOfNotNull(czas(e.trwa) + if (e.szlak) " z przygotowaniem" else "", s?.let { km(it.kmRazem) }, s?.takeIf { WYSPA.ifcn }?.let { if (it.platny) zl(Cennik.cena(it)) else "bezpłatny" }, if (e.powrotNaStart > 0) "potem ok. ${czas(e.powrotNaStart)} na powrót do auta" else null).joinToString(" · "), true,
                    { otworz(e) }, { nawiguj(ctx, e.punkt) }) {
                    if (park != null) Text("Parking: ${park.adres.ifEmpty { kodPlus(park.punkt) }}", style = MaterialTheme.typography.bodySmall)
                    if (e.uwaga.isNotEmpty()) Text(e.uwaga, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            if (x.powrotDojazd > 0) Dojazd(x.powrotDojazd, 0)
            Os(Icons.Default.Hotel, Zielen, "${Planer.godzina(x.powrot)}  ${p.baza}", "Powrót", false)
            for (r in x.rady) Row(Modifier.padding(top = 8.dp)) { Icon(Icons.Default.Lightbulb, null, Modifier.size(18.dp), MaterialTheme.colorScheme.primary); Spacer(Modifier.width(8.dp)); Text(r, style = MaterialTheme.typography.bodyMedium) }
            Row(Modifier.padding(top = 14.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button({ otworz(ctx, trasaGoogle(x)) }, Modifier.weight(1f)) { Icon(Icons.Default.Directions, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Cała trasa") }
                DodajDoPlanu(st, x.etapy.map { PrzystanekDnia(it.rodzaj, it.id, it.uwaga) }, Modifier.weight(1f))
                if (x.kosztOsoba > 0) OutlinedButton({ otworz(ctx, Cennik.REZERWACJA) }, Modifier.weight(1f)) { Text("Zarezerwuj") }
            }
        }
    }
}

/** Cała trasa samochodem w Mapach Google: nocleg → kolejne punkty → nocleg. */
fun trasaGoogle(x: PlanDnia): String {
    fun w(p: Punkt) = "${p.lat},${p.lon}"
    val dom = w(Planer.BAZY[x.prefs.baza] ?: Planer.BAZY.values.first()); val a = x.skad?.let { w(it.punkt) } ?: dom; val b = x.dokad?.let { w(it.punkt) } ?: dom
    return "https://www.google.com/maps/dir/?api=1&origin=$a&destination=$b&waypoints=${x.etapy.map { w(it.punkt) }.distinct().joinToString("%7C")}&travelmode=driving"
}

@Composable
internal fun Dojazd(min: Int, km: Int) = Row(Modifier.height(30.dp), verticalAlignment = Alignment.CenterVertically) {
    Box(Modifier.width(36.dp).fillMaxHeight(), Alignment.Center) { Box(Modifier.width(2.dp).fillMaxHeight().background(MaterialTheme.colorScheme.outlineVariant)) }
    Icon(Icons.Default.DirectionsCar, null, Modifier.size(16.dp), MaterialTheme.colorScheme.onSurfaceVariant); Spacer(Modifier.width(6.dp))
    Text("ok. ${czas(min)}" + if (km > 0) ", $km km" else "", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
internal fun Os(i: androidx.compose.ui.graphics.vector.ImageVector, k: Color, t: String, o: String, akcje: Boolean, klik: () -> Unit = {}, jedz: () -> Unit = {}, reszta: @Composable ColumnScope.() -> Unit = {}) =
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).then(if (akcje) Modifier.clickable(onClick = klik) else Modifier).padding(vertical = 4.dp)) {
        Box(Modifier.size(36.dp).clip(CircleShape).background(k), Alignment.Center) { Icon(i, null, Modifier.size(20.dp), Color.White) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) { Text(t, fontWeight = FontWeight.SemiBold); Text(o, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant); reszta() }
        if (akcje) IconButton(jedz) { Icon(Icons.Default.Directions, "Nawiguj: $t", tint = MaterialTheme.colorScheme.primary) }
    }
