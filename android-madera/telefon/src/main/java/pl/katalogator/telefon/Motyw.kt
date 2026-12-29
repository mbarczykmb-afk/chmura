package pl.katalogator.telefon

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
import pl.katalogator.madera.R as Czcionki
import com.materialkolor.rememberDynamicColorScheme

@OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)
private fun kroj(plik: Int) = FontFamily(listOf(400, 500, 600, 700, 800).map { Font(plik, FontWeight(it), variationSettings = FontVariation.Settings(FontVariation.weight(it))) })
private val Kroj = kroj(Czcionki.font.tekst); private val Naglowki = kroj(Czcionki.font.bricolage)
private val Typografia = Typography().let { b ->
    fun TextStyle.k(w: Int? = null) = copy(fontFamily = Kroj, fontWeight = w?.let(::FontWeight) ?: fontWeight)
    fun TextStyle.n() = copy(fontFamily = Naglowki, fontWeight = FontWeight(700), letterSpacing = letterSpacing * 0f, lineHeight = fontSize * 1.2f)
    b.copy(displaySmall = b.displaySmall.n(), headlineLarge = b.headlineLarge.n(), headlineMedium = b.headlineMedium.n(), headlineSmall = b.headlineSmall.n(), titleLarge = b.titleLarge.n(), titleMedium = b.titleMedium.k(600),
        titleSmall = b.titleSmall.k(600), bodyLarge = b.bodyLarge.k(), bodyMedium = b.bodyMedium.k(), bodySmall = b.bodySmall.k(), labelLarge = b.labelLarge.k(600), labelMedium = b.labelMedium.k(600), labelSmall = b.labelSmall.k(600))
}
/** Liczby, które się zmieniają. */
val TextStyle.liczby get() = copy(fontFeatureSettings = "tnum")
private val Ksztalty = Shapes(extraSmall = RoundedCornerShape(8.dp), small = RoundedCornerShape(12.dp), medium = RoundedCornerShape(16.dp), large = RoundedCornerShape(24.dp), extraLarge = RoundedCornerShape(32.dp))

/** Grafit i fiolet jak w Katalogatorze. surfaceContainer to odcień menu (szata.css: --menu): dolny pasek i pasek stanu nad stronami. */
@Composable
fun Motyw(ciemny: Boolean = isSystemInDarkTheme(), tresc: @Composable () -> Unit) {
    val ctx = LocalContext.current
    val kontrast = remember(ctx) { if (Build.VERSION.SDK_INT >= 34) ctx.getSystemService(UiModeManager::class.java)?.contrast?.toDouble() ?: 0.0 else 0.0 }
    val b = rememberDynamicColorScheme(seedColor = Color(0xFF6D28D9), isDark = ciemny, style = PaletteStyle.TonalSpot, contrastLevel = kontrast)
    val barwy = if (ciemny) b.copy(background = Color(0xFF131416), surface = Color(0xFF131416), surfaceContainerLow = Color(0xFF1B1C1F), surfaceContainer = Color(0xFF211F2B), surfaceContainerHigh = Color(0xFF26282C), surfaceContainerHighest = Color(0xFF2F3136))
        else b.copy(primary = Color(0xFF6D28D9), onPrimary = Color.White, background = Color(0xFFF4F4F6), surface = Color(0xFFF4F4F6), surfaceContainerLow = Color.White, surfaceContainer = Color(0xFFE9E8F0), surfaceContainerHigh = Color(0xFFE9E9EE), surfaceContainerHighest = Color(0xFFE1E1E8))
    MaterialExpressiveTheme(colorScheme = barwy, motionScheme = MotionScheme.expressive(), typography = Typografia, shapes = Ksztalty, content = tresc)
}
