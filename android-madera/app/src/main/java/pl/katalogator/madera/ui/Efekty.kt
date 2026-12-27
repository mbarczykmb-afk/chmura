package pl.katalogator.madera.ui

import androidx.compose.animation.core.*
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.hideFromAccessibility
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import pl.katalogator.madera.Szlak
import pl.katalogator.madera.WYSPA
import java.time.LocalTime
import kotlin.math.PI
import kotlin.math.sin

/** Łagodne wjechanie elementu przy pierwszym pokazaniu; kolejne elementy ruszają chwilę po sobie. */
@Composable
fun Modifier.wjazd(nr: Int = 0): Modifier {
    val a = remember { Animatable(0f) }
    val ruch = MaterialTheme.motionScheme.defaultSpatialSpec<Float>()
    LaunchedEffect(Unit) { kotlinx.coroutines.delay(nr.coerceAtMost(6) * 40L); a.animateTo(1f, ruch) }
    return graphicsLayer { alpha = a.value.coerceIn(0f, 1f); translationY = (1 - a.value) * 36.dp.toPx(); val s = .96f + .04f * a.value; scaleX = s; scaleY = s }
}

/** Element lekko ugina się pod palcem. */
@Composable
fun Modifier.uginanie(i: MutableInteractionSource): Modifier {
    val w by i.collectIsPressedAsState(); val s by animateFloatAsState(if (w) .97f else 1f, MaterialTheme.motionScheme.fastSpatialSpec(), label = "ugięcie")
    return graphicsLayer { scaleX = s; scaleY = s }
}

/** Od 0 do 1 przy pierwszym pokazaniu — rysowanie tras, profili i pierścieni. */
@Composable
fun narysowanie(klucz: Any?, ms: Int = 1100, opoznienie: Int = 0): State<Float> {
    val a = remember(klucz) { Animatable(0f) }
    LaunchedEffect(klucz) { a.animateTo(1f, tween(ms, opoznienie, FastOutSlowInEasing)) }
    return a.asState()
}

/** Pora dnia zmienia niebo w nagłówku: świt, dzień, zachód, noc. */
private class Niebo(val gora: Color, val dol: Color, val slonce: Color, val wysokosc: Float, val noc: Boolean)
private fun niebo(h: Int) = when (h) {
    in 6..8 -> Niebo(Color(0xFF2B4A7F), Color(0xFFF7B58A), Color(0xFFFFE2A8), .62f, false)
    in 9..16 -> Niebo(Color(0xFF1C6FA8), Color(0xFF9AD5E6), Color(0xFFFFF3C4), .24f, false)
    in 17..20 -> Niebo(Color(0xFF3A2C5F), Color(0xFFF08A5D), Color(0xFFFFD08A), .60f, false)
    else -> Niebo(Color(0xFF071426), Color(0xFF23446B), Color(0xFFE9EEF7), .26f, true)
}

/**
 * Panorama nad listą szlaków. Grzbiety gór to prawdziwe profile wysokości szlaków PR, przesuwane z różną prędkością (paralaksa),
 * a między nimi płynie morze chmur. [przewiniecie] 0…1 — jak bardzo nagłówek jest zwinięty.
 */
@Composable
fun Panorama(szlaki: List<Szlak>, przewiniecie: () -> Float, modifier: Modifier = Modifier, morze: Boolean = !WYSPA.ifcn, godzina: Int = LocalTime.now().hour) {
    val n = remember(godzina) { niebo(godzina) }
    val grzbiety = remember(szlaki) { WYSPA.panorama.mapNotNull { r -> szlaki.find { it.ref == r }?.profil?.takeIf { it.size > 10 }?.let(::znormalizuj) } }
    val wejscie by narysowanie(grzbiety.size, 1300)
    val czas by rememberInfiniteTransition(label = "chmury").animateFloat(0f, 1f, infiniteRepeatable(tween(60_000, easing = LinearEasing)), label = "chmury")
    Canvas(modifier.semantics { hideFromAccessibility() }) {
        val z = przewiniecie(); val w = size.width; val h = size.height
        drawRect(Brush.verticalGradient(listOf(n.gora, n.dol)))
        if (n.noc) for (i in 0 until 46) { val x = (i * 73 % 101) / 101f * w; val y = (i * 37 % 61) / 61f * h * .6f
            drawCircle(Color.White.copy(alpha = .35f + .45f * (sin(czas * 40 * PI.toFloat() + i) * .5f + .5f)), 1.1.dp.toPx(), Offset(x, y)) }
        val sl = Offset(w * .78f, h * (n.wysokosc + (1 - wejscie) * .4f) + z * h * .25f)
        drawCircle(Brush.radialGradient(listOf(n.slonce.copy(alpha = .55f), Color.Transparent), sl, h * .55f), h * .55f, sl); drawCircle(n.slonce, h * .085f, sl)
        grzbiety.forEachIndexed { i, g ->
            val gl = (i + 1f) / grzbiety.size                    // 1 = najbliższy
            val szer = w * (1.25f + .15f * i); val przes = -w * .06f * i - z * w * .10f * gl
            val baza = h * (.62f + .17f * i) + (1 - wejscie) * h * .5f * gl + z * h * .16f * (1 - gl); val wys = h * (.40f - .05f * i)
            val s = Path().apply { moveTo(przes, h * 1.6f); g.forEachIndexed { j, v -> lineTo(przes + szer * j / (g.size - 1), baza - v * wys) }; lineTo(przes + szer, h * 1.6f); close() }
            val k = lerp(lerp(n.dol, Zielen, .5f), Ciemna, gl)
            drawPath(s, Brush.verticalGradient(listOf(k, lerp(k, n.dol, .30f * (1 - gl) + .04f)), baza - wys, h * 1.1f))
            if (i < grzbiety.lastIndex) for (c in 0 until 5) {   // chmury między grzbietami
                val dl = w * (.42f + .07f * c); val x = ((czas * (1 + i) + c * .23f + i * .11f) % 1f) * (w + 2 * dl) - dl; val y = baza + h * (.03f + .018f * (c % 3))
                drawOval(Brush.radialGradient(listOf(Color.White.copy(alpha = if (n.noc) .13f else .34f), Color.Transparent), Offset(x, y), dl / 2), Offset(x - dl / 2, y - dl / 2), Size(dl, dl))
            }
        }
        if (morze) {          // Majorka: góry kończą się w morzu
            for (i in 0..2) { val y0 = h * (.86f + i * .055f); val f = Path().apply { moveTo(0f, h * 1.2f); lineTo(0f, y0); var x = 0f; while (x <= w) { lineTo(x, y0 + sin(x / w * 9 + czas * 26 * (1 + i * .4f) + i * 2) * h * .012f); x += 14f }; lineTo(w, h * 1.2f); close() }
                drawPath(f, lerp(Zielen, Ciemna, .25f + i * .3f).copy(alpha = .93f)) }
        }
        drawRect(Brush.verticalGradient(listOf(Color.Black.copy(alpha = .34f), Color.Transparent), 0f, h * .6f))     // czytelność napisów
        drawRect(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = .38f)), h * .5f, h), Offset(0f, h * .5f), Size(w, h * .5f))
    }
}

private fun znormalizuj(p: List<List<Int>>): List<Float> {
    val lo = p.minOf { it[1] }; val hi = p.maxOf { it[1] }.coerceAtLeast(lo + 1); val v = p.map { (it[1] - lo).toFloat() / (hi - lo) }
    return v.indices.map { i -> (maxOf(0, i - 1)..minOf(v.lastIndex, i + 1)).let { r -> r.sumOf { v[it].toDouble() } / r.count() }.toFloat() }
}

/** Pierścień postępu z liczbą, która sama dolicza do wyniku. */
@Composable
fun Pierscien(ile: Int, z: Int, rozmiar: Dp = 92.dp, modifier: Modifier = Modifier, kolor: Color = MaterialTheme.colorScheme.primary, tlo: Color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = .15f), napis: Color = MaterialTheme.colorScheme.onPrimaryContainer) {
    val a by narysowanie(ile to z, 1300)
    Box(modifier.size(rozmiar), Alignment.Center) {
        Canvas(Modifier.fillMaxSize().padding(5.dp)) {
            val st = Stroke(8.dp.toPx(), cap = StrokeCap.Round); drawCircle(tlo, style = Stroke(8.dp.toPx()))
            if (ile > 0) drawArc(Brush.sweepGradient(listOf(ZielenJasna, Blekit, kolor, ZielenJasna)), -90f, 360f * a * ile / z.coerceAtLeast(1), false, style = st)
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text("${(ile * a).toInt()}", style = MaterialTheme.typography.headlineSmall.liczby, color = napis); Text("z $z", style = MaterialTheme.typography.labelSmall, color = napis)
        }
    }
}
