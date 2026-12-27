package pl.katalogator.madera.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.ui.graphics.PathMeasure
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import pl.katalogator.madera.*
import java.util.Locale
import kotlin.math.PI
import kotlin.math.cos

private val PL = Locale("pl")
fun km(v: Double): String = if (v % 1.0 == 0.0) "${v.toInt()} km" else String.format(PL, "%.1f km", v)
fun czas(min: Int): String = when { min <= 0 -> "–"; min < 60 -> "$min min"; min % 60 == 0 -> "${min / 60} h"; else -> "${min / 60} h ${min % 60} min" }
private val MIESIACE = listOf("sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru")
fun data(d: String): String = runCatching { "${d.substring(8, 10).toInt()} ${MIESIACE[d.substring(5, 7).toInt() - 1]} ${d.take(4)}" }.getOrDefault(d)
fun trudnosc(t: Int) = when (t) { 1 -> "łatwy"; 2 -> "średni"; 3 -> "trudny"; else -> "bez oceny" }
fun liczba(n: Int, jeden: String, dwa: String, piec: String) = "$n " + when { n == 1 -> jeden; n % 10 in 2..4 && n % 100 !in 12..14 -> dwa; else -> piec }

fun otworz(ctx: Context, adres: String) = try { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(adres)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    catch (e: android.content.ActivityNotFoundException) { Toast.makeText(ctx, "Brak aplikacji, która otworzy ten adres.", Toast.LENGTH_SHORT).show() }
fun nawiguj(ctx: Context, p: Punkt) = otworz(ctx, "https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lon}&travelmode=driving")

fun kolorSzlaku(s: Szlak, p: Przejscie?): Int = (when { p?.zaliczony == true -> Blekit; !s.pr -> Color(0xFF7A6A4F); s.otwarty -> Zielen; else -> Czerwien }).let {
    android.graphics.Color.rgb((it.red * 255).toInt(), (it.green * 255).toInt(), (it.blue * 255).toInt()) }

fun ikona(k: Kategoria): ImageVector = when (k) {
    Kategoria.LEVADY -> Icons.Default.WaterDrop; Kategoria.VEREDY -> Icons.Default.Terrain; Kategoria.SZLAKI -> Icons.Default.Hiking
    Kategoria.MIRADOURO -> Icons.Default.Landscape; Kategoria.WODOSPADY -> Icons.Default.Water; Kategoria.PLAZE -> Icons.Default.BeachAccess
    Kategoria.KAWIARNIE -> Icons.Default.LocalCafe; Kategoria.RESTAURACJE -> Icons.Default.Restaurant; Kategoria.ATRAKCJE -> Icons.Default.Attractions
    Kategoria.NOCLEGI -> Icons.Default.Hotel; Kategoria.INNE -> Icons.Default.Place
}
fun kolor(k: Kategoria): Color = when (k) {
    Kategoria.LEVADY -> Color(0xFF1F78B4); Kategoria.VEREDY -> Zielen; Kategoria.SZLAKI -> Color(0xFF5B7F3B); Kategoria.MIRADOURO -> Color(0xFF8E4EA8)
    Kategoria.WODOSPADY -> Color(0xFF1297A5); Kategoria.PLAZE -> Color(0xFFCC8A00); Kategoria.KAWIARNIE -> Color(0xFF8A5A3B); Kategoria.RESTAURACJE -> Czerwien
    Kategoria.ATRAKCJE -> Color(0xFFC2417C); Kategoria.NOCLEGI -> Color(0xFF4A5FA8); Kategoria.INNE -> Color(0xFF68736C)
}

@Composable
fun Etykieta(t: String, tlo: Color, kolor: Color = Color.White, ikona: ImageVector? = null) = Row(
    Modifier.clip(RoundedCornerShape(6.dp)).background(tlo).padding(horizontal = 7.dp, vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
    if (ikona != null) { Icon(ikona, null, Modifier.size(13.dp), kolor); Spacer(Modifier.width(3.dp)) }
    Text(t, color = kolor, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, lineHeight = 15.sp, maxLines = 1)
}

@Composable
fun StanSzlaku(s: Szlak) = if (s.otwarty) Etykieta(if (s.uwaga.isEmpty()) "Otwarty" else "Otwarty – uwagi", Zielen) else Etykieta("Zamknięty", Czerwien)

/** Kształt trasy na zielonym tle — okładka szlaku, dopóki nie ma Twojego zdjęcia. */
@Composable
fun Ksztalt(s: Szlak, modifier: Modifier = Modifier) { val rys by narysowanie(s.id, 1400, 200); Canvas(modifier.background(Brush.linearGradient(listOf(Color(0xFF1C5E3D), Color(0xFF4C9A6C))))) {
    val p = s.punkty.flatten(); if (p.size < 2) return@Canvas
    val k = cos(32.75 * PI / 180); val x0 = p.minOf { it.lon } * k; val x1 = p.maxOf { it.lon } * k; val y0 = p.minOf { it.lat }; val y1 = p.maxOf { it.lat }
    val m = 16.dp.toPx(); val ile = rys; val sk = minOf((size.width - 2 * m) / (x1 - x0).coerceAtLeast(1e-6), (size.height - 2 * m) / (y1 - y0).coerceAtLeast(1e-6))
    fun o(q: Punkt) = Offset((size.width / 2 + (q.lon * k - (x0 + x1) / 2) * sk).toFloat(), (size.height / 2 - (q.lat - (y0 + y1) / 2) * sk).toFloat())
    for (odc in s.punkty) {
        val sc = Path(); odc.forEachIndexed { i, q -> val z = o(q); if (i == 0) sc.moveTo(z.x, z.y) else sc.lineTo(z.x, z.y) }
        val mi = PathMeasure().apply { setPath(sc, false) }; val cz = Path(); mi.getSegment(0f, mi.length * ile, cz, true)
        drawPath(sc, Color.White.copy(alpha = .22f), style = Stroke(3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
        if (ile < 1f && ile > 0f) drawCircle(Color.White, 4.dp.toPx(), mi.getPosition(mi.length * ile))
        drawPath(cz, Color.White, style = Stroke(3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
    drawCircle(Color(0xFFFFC24B), 5.dp.toPx(), o(s.punkty[0][0]))
} }

@Composable
fun Okladka(s: Szlak, z: Zdjecie?, url: String?, modifier: Modifier = Modifier) = Box(modifier) {
    Ksztalt(s, Modifier.fillMaxSize())
    if (z != null && url != null) AsyncImage(url, null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun KartaSzlaku(s: Szlak, p: Przejscie?, okladka: Zdjecie?, url: String?, modifier: Modifier = Modifier, klik: () -> Unit) { val i = remember { MutableInteractionSource() }; Card(
    modifier.fillMaxWidth().uginanie(i).clickable(i, LocalIndication.current, onClick = klik), shape = RoundedCornerShape(14.dp),
    colors = CardDefaults.cardColors(MaterialTheme.colorScheme.surfaceContainer), elevation = CardDefaults.cardElevation(1.dp)) {
    Row(Modifier.height(IntrinsicSize.Min).heightIn(min = 118.dp)) {
        Box(Modifier.width(112.dp).fillMaxHeight()) {
            Okladka(s, okladka, url, Modifier.fillMaxSize())
            if (s.pr) Box(Modifier.padding(7.dp)) { Etykieta(s.ref, Color(0xE6FFFFFF), Color(0xFF14512F)) }
        }
        Column(Modifier.weight(1f).padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(s.nazwa, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, maxLines = 2, overflow = TextOverflow.Ellipsis)
            if (s.start.isNotEmpty()) Text("${s.start} → ${s.meta}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(listOfNotNull(km(s.kmRazem), if (s.czasMin > 0) czas(s.czasMin) else null, if (s.trudnosc > 0) trudnosc(s.trudnosc) else null).joinToString("  ·  "),
                style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) { if (s.pr) { StanSzlaku(s); Oplata(s) }; OznaczeniePrzejscia(p) }
        }
    }
} }

/** Cena taksy IFCN albo „Bezpłatny”. */
@Composable
fun Oplata(s: Szlak) = if (s.platny) Etykieta(zl(Cennik.cena(s)), Color(0xFFFFE3AE), Color(0xFF5A3A00), Icons.Default.ConfirmationNumber) else Etykieta("Bezpłatny", MaterialTheme.colorScheme.primaryContainer, MaterialTheme.colorScheme.onPrimaryContainer)

@Composable
fun OznaczeniePrzejscia(p: Przejscie?) {
    when {
        p == null || p.dowod == Dowod.BRAK -> {}
        p.zaliczony -> Etykieta("Przebyty", Blekit, ikona = Icons.Default.Check)
        p.prawdopodobny -> Etykieta("Prawdopodobnie", MaterialTheme.colorScheme.secondaryContainer, MaterialTheme.colorScheme.onSecondaryContainer)
        else -> Etykieta("Częściowo ${(p.pokrycie * 100).toInt()}%", MaterialTheme.colorScheme.secondaryContainer, MaterialTheme.colorScheme.onSecondaryContainer)
    }
}

@Composable
fun Pusto(ikona: ImageVector, tytul: String, opis: String, przycisk: String? = null, akcja: () -> Unit = {}) = Column(
    Modifier.fillMaxSize().padding(32.dp), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
    Box(Modifier.size(84.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primaryContainer), Alignment.Center) {
        Icon(ikona, null, Modifier.size(42.dp), MaterialTheme.colorScheme.onPrimaryContainer) }
    Spacer(Modifier.height(18.dp))
    Text(tytul, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
    Spacer(Modifier.height(8.dp))
    Text(opis, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, textAlign = TextAlign.Center)
    if (przycisk != null) { Spacer(Modifier.height(18.dp)); Button(akcja) { Text(przycisk) } }
}

@Composable
fun Naglowek(t: String, modifier: Modifier = Modifier) = Text(t, modifier.padding(top = 20.dp, bottom = 8.dp), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
