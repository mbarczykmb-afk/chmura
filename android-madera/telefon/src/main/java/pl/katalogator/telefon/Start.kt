package pl.katalogator.telefon

import androidx.compose.foundation.Image
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import pl.katalogator.madera.MADERA
import pl.katalogator.madera.MAJORKA
import pl.katalogator.madera.Wyspa
import pl.katalogator.madera.ui.Panorama
import pl.katalogator.madera.ui.uginanie
import pl.katalogator.madera.ui.wjazd

private val Marka = listOf(Color(0xFFC2410C), Color(0xFFA3245A), Color(0xFF6D28D9))      // ogień i fiolet z ikony

@Composable
fun Logo(rozmiar: Dp = 60.dp) = Image(painterResource(R.drawable.logo), null, Modifier.size(rozmiar))

@Composable
private fun Kafel(tytul: String, opis: String, nr: Int, modifier: Modifier, klik: () -> Unit, duzy: Boolean = false, tresc: Color = Color.White, ikona: ImageVector? = null, tlo: @Composable BoxScope.() -> Unit) {
    val i = remember { MutableInteractionSource() }
    Box(modifier.wjazd(nr).uginanie(i).clip(MaterialTheme.shapes.extraLarge).clickable(i, LocalIndication.current, role = Role.Button, onClick = klik).semantics(mergeDescendants = true) {}) {
        tlo()
        if (ikona != null) Icon(ikona, null, Modifier.padding(20.dp).size(if (duzy) 40.dp else 30.dp), tresc)
        Column(Modifier.align(Alignment.BottomStart).padding(20.dp, 18.dp)) {
            Text(tytul, color = tresc, style = if (duzy) MaterialTheme.typography.headlineMedium else MaterialTheme.typography.titleLarge)
            Text(opis, Modifier.padding(top = 2.dp), color = tresc, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

/** Pierwszy ekran: co chcesz robić? Wyspy działają także bez komputera i bez zasięgu. */
@Composable
fun EkranStartowy(st: Stan, przejdz: (Zakladka) -> Unit, wyspa: (Wyspa) -> Unit, ustawienia: () -> Unit, vm: AppVM? = null, ogladaj: (List<DoObejrzenia>, Int) -> Unit = { _, _ -> }, otworzWyprawe: (Wyprawa) -> Unit = {}) = BoxWithConstraints(Modifier.fillMaxSize()) {
    val szeroko = maxWidth >= 600.dp; val odstep = Arrangement.spacedBy(12.dp); val b = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).statusBarsPadding().navigationBarsPadding().padding(16.dp), verticalArrangement = odstep, horizontalAlignment = Alignment.CenterHorizontally) {
        Column(Modifier.widthIn(max = 920.dp), verticalArrangement = odstep) {
            Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Logo(); Column(Modifier.weight(1f).padding(start = 14.dp)) {
                    Text("Katalogator", Modifier.semantics { heading() }, style = MaterialTheme.typography.headlineMedium)
                    Text(if (!st.polaczony) "Co chcesz dziś zrobić?" else "Połączono" + st.droga?.let { ": $it" }.orEmpty(), color = b.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
                }
                IconButton(ustawienia, shapes = IconButtonDefaults.shapes()) { Icon(Icons.Default.Settings, "Połączenie i ustawienia") }
            }
            if (!st.polaczony) Surface(ustawienia, Modifier.fillMaxWidth(), shape = MaterialTheme.shapes.large, color = b.secondaryContainer) {
                Row(Modifier.padding(18.dp, 14.dp), verticalAlignment = Alignment.CenterVertically) { Icon(Icons.Default.Computer, null); Text("Połącz z komputerem, żeby zobaczyć zdjęcia i podróże", Modifier.weight(1f).padding(horizontal = 14.dp), style = MaterialTheme.typography.titleSmall); Icon(Icons.Default.ChevronRight, null) } }
            val przegladarka = @Composable { m: Modifier -> Kafel("Przeglądarka", "Wszystkie zdjęcia z komputera", 0, m, { przejdz(Zakladka.PRZEGLADARKA) }, true, ikona = Icons.Default.PhotoLibrary) { Box(Modifier.matchParentSize().background(Brush.linearGradient(Marka))) } }
            val podroze = @Composable { m: Modifier -> Kafel("Podróże", "Wyprawy na mapie", 1, m, { przejdz(Zakladka.PODROZE) }, tresc = b.onPrimaryContainer, ikona = Icons.Default.TravelExplore) { Box(Modifier.matchParentSize().background(b.primaryContainer)) } }
            val wycieczki = @Composable { m: Modifier -> Kafel("Wycieczki", "Trasa na spacer, bieg i rower", 3, m, { przejdz(Zakladka.WYCIECZKI) }, tresc = b.onSecondaryContainer, ikona = Icons.Default.Route) { Box(Modifier.matchParentSize().background(b.secondaryContainer)) } }
            val dograj = @Composable { m: Modifier -> Kafel("Dograj", "Nowe zdjęcia", 2, m, { przejdz(Zakladka.DOGRAJ) }, tresc = b.onTertiaryContainer, ikona = Icons.Default.Bolt) { Box(Modifier.matchParentSize().background(b.tertiaryContainer)) } }
            val kafelWyspy = @Composable { w: Wyspa, nr: Int, m: Modifier -> Kafel(w.aplikacja, "Trasy, miejsca i plan dnia", nr, m, { wyspa(w) }) { Panorama({ 0f }, Modifier.matchParentSize(), w, zywa = false) } }
            if (szeroko) {
                Row(horizontalArrangement = odstep) { przegladarka(Modifier.weight(2f).height(210.dp)); podroze(Modifier.weight(1f).height(210.dp)); dograj(Modifier.weight(1f).height(210.dp)) }
                Row(horizontalArrangement = odstep) { wycieczki(Modifier.weight(1f).height(190.dp)); kafelWyspy(MADERA, 3, Modifier.weight(1f).height(190.dp)); kafelWyspy(MAJORKA, 4, Modifier.weight(1f).height(190.dp)) }
            } else {
                przegladarka(Modifier.fillMaxWidth().heightIn(min = 176.dp))
                Row(Modifier.height(IntrinsicSize.Min), horizontalArrangement = odstep) { podroze(Modifier.weight(1f).heightIn(min = 148.dp).fillMaxHeight()); dograj(Modifier.weight(1f).heightIn(min = 148.dp).fillMaxHeight()) }
                wycieczki(Modifier.fillMaxWidth().heightIn(min = 132.dp)); kafelWyspy(MADERA, 3, Modifier.fillMaxWidth().height(148.dp)); kafelWyspy(MAJORKA, 4, Modifier.fillMaxWidth().height(148.dp))
            }
            if (st.wyprawy.isNotEmpty()) PasekZdjec("Podróże w telefonie", st.wyprawy.map { val o = vm?.okladkaWyprawy(it); DoObejrzenia(o, o, "${it.tytul}\n${it.kiedy}") }) { otworzWyprawe(st.wyprawy[it]) }
            if (st.wspomnienia.isNotEmpty()) { val l = st.wspomnienia.map { DoObejrzenia(vm?.male(it), vm?.duze(it), latTemu(it.rok), it.id) }; PasekZdjec("Tego dnia", l) { ogladaj(l, it) } }
            if (st.ulubione.isNotEmpty()) { val l = st.ulubione.map { val f = vm?.zTelefonu(it); DoObejrzenia(f, f, it.data?.let { d -> pl.katalogator.madera.ui.data(d) } ?: it.nazwa, it.id.takeIf { st.polaczony }) }; PasekZdjec("Ulubione w telefonie", l, if (st.polaczony) "Odśwież" else null, { vm?.zapiszUlubione() }) { ogladaj(l, it) } }
            else if (st.polaczony) TextButton({ vm?.zapiszUlubione() }) { Icon(Icons.Default.DownloadForOffline, null); Spacer(Modifier.width(8.dp)); Text("Zapisz ulubione zdjęcia w telefonie, bez internetu") }
        }
    }
}
