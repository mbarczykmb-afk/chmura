package pl.katalogator.madera.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import pl.katalogator.madera.*

fun ikona(d: Dzial): ImageVector = when (d) { Dzial.HISTORIA -> Icons.Default.AccountBalance; Dzial.PRZYRODA -> Icons.Default.Forest; Dzial.CIEKAWOSTKI -> Icons.Default.Lightbulb; Dzial.WIDOKI -> Icons.Default.Landscape; Dzial.PLAZE -> Icons.Default.BeachAccess; Dzial.MIASTECZKA -> Icons.Default.HolidayVillage }
@Composable private fun ksztalt(d: Dzial): Shape = when (d) { Dzial.HISTORIA -> MaterialShapes.Arch; Dzial.PRZYRODA -> MaterialShapes.Clover8Leaf; Dzial.CIEKAWOSTKI -> MaterialShapes.Cookie9Sided; Dzial.WIDOKI -> MaterialShapes.Gem; Dzial.PLAZE -> MaterialShapes.Sunny; Dzial.MIASTECZKA -> MaterialShapes.Pentagon }.toShape()
@Composable private fun para(d: Dzial): Para = MaterialTheme.colorScheme.let { c -> when (d) { Dzial.HISTORIA, Dzial.MIASTECZKA -> Para(c.tertiaryContainer, c.onTertiaryContainer); Dzial.PRZYRODA, Dzial.WIDOKI -> Para(c.primaryContainer, c.onPrimaryContainer); else -> Para(c.secondaryContainer, c.onSecondaryContainer) } }

@Composable
private fun Znaczek(d: Dzial, bok: Int = 56) { val p = para(d); Box(Modifier.size(bok.dp).clip(ksztalt(d)).background(p.tlo), Alignment.Center) { Icon(ikona(d), null, Modifier.size((bok * .46f).dp), p.tresc) } }

/** Historia, przyroda i ciekawostki wbudowane w aplikację, a obok przewodnik użytkownika. */
@Composable
fun EkranOdkryj(st: Stan, otworz: (String) -> Unit, przewodnik: @Composable () -> Unit) {
    var moj by rememberSaveable { mutableStateOf(false) }; var dzial by rememberSaveable { mutableStateOf<Dzial?>(null) }; var mapa by rememberSaveable { mutableStateOf(false) }
    val lista = remember(st.ciekawe, dzial) { st.ciekawe.filter { dzial == null || it.kategoria == dzial!!.klucz } }
    Column(Modifier.fillMaxSize()) {
        Przelacznik(listOf(false to "Ciekawe miejsca", true to WYSPA.przewodnik), moj, Modifier.fillMaxWidth().padding(16.dp, 4.dp, 16.dp, 8.dp)) { moj = it }
        if (moj) { przewodnik(); return@Column }
        LazyRow(contentPadding = PaddingValues(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            item { Filtrujacy(dzial == null, { dzial = null }, "Wszystko") }
            items(Dzial.entries, key = { it.klucz }) { d -> Filtrujacy(dzial == d, { dzial = if (dzial == d) null else d }, d.nazwa, ikona(d)) }
        }
        Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(liczba(lista.size, "miejsce", "miejsca", "miejsc"), Modifier.weight(1f), style = MaterialTheme.typography.titleSmall)
            IconButton({ mapa = !mapa }, shapes = IconButtonDefaults.shapes()) { Icon(if (mapa) Icons.AutoMirrored.Filled.List else Icons.Default.Map, if (mapa) "Lista" else "Mapa") }
        }
        if (mapa) {
            val pin = remember(lista) { lista.map { Pinezka(it.id, it.punkt, (when (Dzial.z(it.kategoria)) { Dzial.HISTORIA, Dzial.MIASTECZKA -> Bursztyn; Dzial.PLAZE -> Blekit; else -> Zielen }).toArgb(), Dzial.z(it.kategoria).nazwa.take(1)) } }
            Mapa(Modifier.fillMaxSize(), pinezki = pin, naPinezke = otworz)
        } else LazyVerticalGrid(GridCells.Adaptive(340.dp), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 24.dp), verticalArrangement = Arrangement.spacedBy(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            itemsIndexed(lista, key = { _, x -> x.id }) { i, x -> val d = Dzial.z(x.kategoria)
                Surface({ otworz(x.id) }, Modifier.fillMaxWidth().wjazd(i).animateItem(), shape = MaterialTheme.shapes.large, color = MaterialTheme.colorScheme.surfaceContainerLow) {
                    Row(Modifier.padding(16.dp)) { Znaczek(d); Spacer(Modifier.width(16.dp))
                        Column(Modifier.weight(1f)) { Text(x.nazwa, style = MaterialTheme.typography.titleLarge); Text(d.nazwa, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                            Text(x.opis.substringBefore(". ") + if (". " in x.opis) "." else "", Modifier.padding(top = 4.dp), color = MaterialTheme.colorScheme.onSurfaceVariant) } }
                }
            }
        }
    }
}

@Composable
fun EkranCiekawe(st: Stan, id: String, szlak: (String) -> Unit, miejsce: (String) -> Unit, wroc: () -> Unit) {
    val x = st.ciekawe.find { it.id == id } ?: return; val d = Dzial.z(x.kategoria); val ctx = LocalContext.current
    val obok = remember(id) { st.ciekawe.filter { it.id != id }.minByOrNull { odleglosc(it.punkt, x.punkt) } }
    val trasy = remember(id, st.pr) { st.pr.map { s -> s to (s.punkty.flatten().minOfOrNull { odleglosc(it, x.punkt) } ?: 1e9) }.filter { it.second < 4000 }.sortedBy { it.second }.take(3) }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
        TopAppBar({ Text(d.nazwa) }, navigationIcon = { IconButton(wroc, shapes = IconButtonDefaults.shapes()) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } }, colors = belka())
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp).widthIn(max = 640.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) { Text(x.nazwa, Modifier.weight(1f).semantics { heading() }, style = MaterialTheme.typography.displaySmall); Spacer(Modifier.width(12.dp)); Znaczek(d, 88) }
            SelectionContainer { Text(x.opis, style = MaterialTheme.typography.bodyLarge) }
            Button({ nawiguj(ctx, x.punkt) }, modifier = Modifier.fillMaxWidth().heightIn(ButtonDefaults.MediumContainerHeight), shapes = ButtonDefaults.shapesFor(ButtonDefaults.MediumContainerHeight)) { Icon(Icons.Default.Directions, null); Spacer(Modifier.width(8.dp)); Text("Nawiguj", style = MaterialTheme.typography.titleMedium) }
            DodajDoPlanu(st, listOf(PrzystanekDnia("miejsce", x.id)), Modifier.fillMaxWidth())
            WYSPA.hotel?.let { h -> Text(Planer.jazda(WYSPA.bazy.getValue(h), x.punkt).first.let { if (it <= 5) "Kilka minut od hotelu" else "ok. ${czas(it)} autem z hotelu (szacunek bez korków)" }, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            Mapa(Modifier.fillMaxWidth().height(220.dp).clip(MaterialTheme.shapes.large), pinezki = listOf(Pinezka("m", x.punkt, Bursztyn.toArgb())), obszar = listOf(x.punkt), kluczObszaru = id)
            if (trasy.isNotEmpty()) { Text("Trasy w pobliżu", Modifier.semantics { heading() }, style = MaterialTheme.typography.titleLarge)
                Column(verticalArrangement = Arrangement.spacedBy(ListItemDefaults.SegmentedGap)) { trasy.forEachIndexed { i, (s, m) ->
                    SegmentedListItem(onClick = { szlak(s.id) }, shapes = ListItemDefaults.segmentedShapes(i, trasy.size), colors = ListItemDefaults.segmentedColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
                        leadingContent = { Icon(Icons.Default.Hiking, null) }, supportingContent = { Text("${km(s.kmRazem)} · ${czas(s.czasMin)} · " + if (m < 200) "tuż obok" else "${km(Math.round(m / 100) / 10.0)} stąd") }) { Text("${s.ref} ${s.nazwa}") } } } }
            if (obok != null) Text("Niedaleko jest też: ${obok.nazwa}", Modifier.clip(MaterialTheme.shapes.small).clickable { miejsce(obok.id) }.padding(vertical = 12.dp), color = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.navigationBarsPadding().height(16.dp))
        }
    }
}
