package pl.katalogator.madera.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val Zielen = Color(0xFF1F6B45)
val ZielenJasna = Color(0xFF3FA06C)
val Bursztyn = Color(0xFFE08A00)
val Czerwien = Color(0xFFC6372C)
val Blekit = Color(0xFF1F78B4)

private val Jasny = lightColorScheme(
    primary = Zielen, onPrimary = Color.White, primaryContainer = Color(0xFFD5EEDF), onPrimaryContainer = Color(0xFF0B3A22),
    secondary = Color(0xFF4C6356), secondaryContainer = Color(0xFFDCEBE1), onSecondaryContainer = Color(0xFF12331F), tertiary = Bursztyn,
    background = Color(0xFFF4F7F4), onBackground = Color(0xFF18211B), surface = Color(0xFFF4F7F4), onSurface = Color(0xFF18211B),
    surfaceVariant = Color(0xFFE4EAE5), onSurfaceVariant = Color(0xFF526058), surfaceContainer = Color.White, surfaceContainerLow = Color.White,
    surfaceContainerHigh = Color(0xFFEDF2EE), surfaceContainerHighest = Color(0xFFE4EAE5), outline = Color(0xFF8A978F), outlineVariant = Color(0xFFD3DCD5), error = Czerwien,
)
private val Ciemny = darkColorScheme(
    primary = Color(0xFF7FD3A2), onPrimary = Color(0xFF00391F), primaryContainer = Color(0xFF1D5236), onPrimaryContainer = Color(0xFFCDF1DA),
    secondary = Color(0xFFB3CCBC), secondaryContainer = Color(0xFF2B4335), onSecondaryContainer = Color(0xFFD3E9DB), tertiary = Color(0xFFFFB951),
    background = Color(0xFF101512), onBackground = Color(0xFFE1E8E2), surface = Color(0xFF101512), onSurface = Color(0xFFE1E8E2),
    surfaceVariant = Color(0xFF2A332D), onSurfaceVariant = Color(0xFFB2BEB5), surfaceContainer = Color(0xFF1A211C), surfaceContainerLow = Color(0xFF1A211C),
    surfaceContainerHigh = Color(0xFF232B25), surfaceContainerHighest = Color(0xFF2A332D), outline = Color(0xFF7C897F), outlineVariant = Color(0xFF39443C), error = Color(0xFFFF8A7E),
)

@Composable
fun MotywMadery(ciemny: Boolean = isSystemInDarkTheme(), tresc: @Composable () -> Unit) =
    MaterialTheme(if (ciemny) Ciemny else Jasny, content = tresc)
