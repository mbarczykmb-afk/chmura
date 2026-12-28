package pl.katalogator.madera.ui

import android.app.UiModeManager
import android.os.Build
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.materialkolor.PaletteStyle
import com.materialkolor.rememberDynamicColorScheme
import pl.katalogator.madera.R
import pl.katalogator.madera.WYSPA

// Barwy rysunków na mapie i w panoramie (poza rolami motywu: mapa ma zawsze jasny podkład).
val Zielen get() = Color(WYSPA.barwy.glowna)
val ZielenJasna get() = Color(WYSPA.barwy.jasna)
val Ciemna get() = Color(WYSPA.barwy.ciemna)
val Bursztyn get() = Color(WYSPA.barwy.akcent)
val Czerwien = Color(0xFFC6372C)
val Blekit get() = Color(WYSPA.barwy.morze)

/** Para kolorów znaczeniowych: stan szlaku, opłata, przejście. Zawsze razem z ikoną albo napisem. */
@Immutable data class Para(val tlo: Color, val tresc: Color)
@Immutable data class Znaczenia(val dobrze: Para, val uwaga: Para, val stop: Para, val przebyty: Para)

private val JasneZnaczenia = Znaczenia(Para(Color(0xFFD3EFDD), Color(0xFF0B3A22)), Para(Color(0xFFFFE3B3), Color(0xFF4A2F00)), Para(Color(0xFFFFDAD5), Color(0xFF5C100A)), Para(Color(0xFFD5E6FA), Color(0xFF0B2F52)))
private val CiemneZnaczenia = Znaczenia(Para(Color(0xFF1D4A32), Color(0xFFCDF1DA)), Para(Color(0xFF5A3D05), Color(0xFFFFE3B3)), Para(Color(0xFF7A211A), Color(0xFFFFDAD5)), Para(Color(0xFF1C3F63), Color(0xFFD5E6FA)))
val LocalZnaczenia = staticCompositionLocalOf { JasneZnaczenia }

@OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)
private fun kroj(plik: Int) = FontFamily(listOf(400, 500, 600, 700, 800).map { Font(plik, FontWeight(it), variationSettings = FontVariation.Settings(FontVariation.weight(it))) })
private val Tekst = kroj(R.font.tekst); private val kroje = HashMap<Int, FontFamily>()

private fun typografia(naglowki: Int) = Typography().let { b ->
    val Naglowki = kroje.getOrPut(naglowki) { kroj(naglowki) }
    fun TextStyle.t(w: Int? = null) = copy(fontFamily = Tekst, fontWeight = w?.let(::FontWeight) ?: fontWeight)
    fun TextStyle.n(w: Int) = copy(fontFamily = Naglowki, fontWeight = FontWeight(w), letterSpacing = letterSpacing * 0f, lineHeight = fontSize * 1.2f)
    b.copy(displayLarge = b.displayLarge.n(800), displayMedium = b.displayMedium.n(800), displaySmall = b.displaySmall.n(800), headlineLarge = b.headlineLarge.n(700), headlineMedium = b.headlineMedium.n(700),
        headlineSmall = b.headlineSmall.n(700), titleLarge = b.titleLarge.n(700), titleMedium = b.titleMedium.t(600), titleSmall = b.titleSmall.t(600), bodyLarge = b.bodyLarge.t(), bodyMedium = b.bodyMedium.t(),
        bodySmall = b.bodySmall.t(), labelLarge = b.labelLarge.t(600), labelMedium = b.labelMedium.t(600), labelSmall = b.labelSmall.t(600))
}

/** Liczby, które się zmieniają albo stoją w kolumnie. */
val TextStyle.liczby get() = copy(fontFeatureSettings = "tnum")

private val Ksztalty = Shapes(extraSmall = RoundedCornerShape(8.dp), small = RoundedCornerShape(12.dp), medium = RoundedCornerShape(16.dp), large = RoundedCornerShape(24.dp), extraLarge = RoundedCornerShape(32.dp))

/** Material 3 Expressive: barwa aplikacji albo (na życzenie) kolory z tapety, z kontrastem ustawionym w systemie. */
@Composable
fun MotywMadery(ciemny: Boolean = isSystemInDarkTheme(), zTapety: Boolean = false, tresc: @Composable () -> Unit) {
    val ctx = LocalContext.current
    val kontrast = remember(ctx) { if (Build.VERSION.SDK_INT >= 34) ctx.getSystemService(UiModeManager::class.java)?.contrast?.toDouble() ?: 0.0 else 0.0 }
    val barwy = when {
        zTapety && Build.VERSION.SDK_INT >= 31 -> if (ciemny) dynamicDarkColorScheme(ctx) else dynamicLightColorScheme(ctx)
        else -> rememberDynamicColorScheme(seedColor = Zielen, isDark = ciemny, tertiary = Bursztyn, style = PaletteStyle.TonalSpot, contrastLevel = kontrast)
    }
    CompositionLocalProvider(LocalZnaczenia provides if (ciemny) CiemneZnaczenia else JasneZnaczenia) {
        MaterialExpressiveTheme(colorScheme = barwy, motionScheme = MotionScheme.expressive(), typography = remember(WYSPA) { typografia(WYSPA.krojNaglowkow) }, shapes = Ksztalty, content = tresc)
    }
}
