package pl.katalogator.madera

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.*
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.*
import pl.katalogator.madera.ui.*

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(android.graphics.Color.TRANSPARENT))
        setContent { MotywMadery { Glowny(viewModel()) } }
    }
}

private enum class Zakladka(val trasa: String, val nazwa: String, val tytul: String, val ikona: androidx.compose.ui.graphics.vector.ImageVector) {
    SZLAKI("szlaki", "Szlaki PR", "Szlaki Madery", Icons.Default.Hiking), PRZEBYTE("przebyte", "Przebyte", "Moje szlaki", Icons.Default.DoneAll),
    PLAN("plan", "Plan dnia", "Plan dnia", Icons.Default.AutoAwesome),
    ZDJECIA("zdjecia", "Zdjęcia", "Mapa zdjęć", Icons.Default.PhotoLibrary), PRZEWODNIK("przewodnik", "Przewodnik", "Couple Away", Icons.AutoMirrored.Filled.MenuBook)
}

private fun wglab(w: androidx.navigation.NavBackStackEntry) = Zakladka.entries.none { it.trasa == w.destination.route }

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Glowny(vm: AppVM) {
    val st by vm.stan.collectAsStateWithLifecycle()
    val nav = rememberNavController(); val wpis by nav.currentBackStackEntryAsState()
    val zak = Zakladka.entries.find { it.trasa == wpis?.destination?.route }
    var podglad by remember { mutableStateOf<Pair<List<Zdjecie>, Int>?>(null) }
    val dymek = remember { SnackbarHostState() }
    LaunchedEffect(st.komunikat) { st.komunikat?.let { dymek.showSnackbar(it, duration = SnackbarDuration.Long); vm.przeczytano() } }
    val ustawienia = { nav.navigate("polaczenie") { launchSingleTop = true } }
    val otworz: (String) -> Unit = { nav.navigate("szlak/$it") { launchSingleTop = true } }
    Box(Modifier.fillMaxSize()) {
        Scaffold(
            topBar = { if (zak != null && zak != Zakladka.SZLAKI) TopAppBar({ Text(zak.tytul) }, colors = belka(), actions = { IconButton(ustawienia) { Icon(if (st.polaczony) Icons.Default.CloudDone else Icons.Default.CloudOff, "Połączenie z Katalogatorem") } }) },
            bottomBar = {
                if (zak != null) NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainer) {
                    Zakladka.entries.forEach { z ->
                        NavigationBarItem(z == zak, { nav.navigate(z.trasa) { popUpTo(nav.graph.findStartDestination().id) { saveState = true }; launchSingleTop = true; restoreState = true } }, { Icon(z.ikona, null) }, label = { Text(z.nazwa, maxLines = 1, softWrap = false, overflow = androidx.compose.ui.text.style.TextOverflow.Visible, fontSize = 11.sp, letterSpacing = 0.sp) })
                    }
                }
            },
            snackbarHost = { SnackbarHost(dymek) },
            contentWindowInsets = WindowInsets(0),
        ) { m ->
            Column(Modifier.padding(m)) {
                st.trwa?.let { Column(Modifier.fillMaxWidth().then(if (zak == null) Modifier.statusBarsPadding() else Modifier)) { LinearProgressIndicator(Modifier.fillMaxWidth()); Text(it, Modifier.align(Alignment.CenterHorizontally).padding(4.dp), style = MaterialTheme.typography.bodySmall) } }
                NavHost(nav, Zakladka.SZLAKI.trasa, Modifier.weight(1f),
                    enterTransition = { if (wglab(targetState)) slideInHorizontally(tween(320)) { it / 3 } + fadeIn(tween(320)) else fadeIn(tween(220)) },
                    exitTransition = { fadeOut(tween(160)) }, popEnterTransition = { fadeIn(tween(220)) },
                    popExitTransition = { if (wglab(initialState)) slideOutHorizontally(tween(280)) { it / 3 } + fadeOut(tween(220)) else fadeOut(tween(160)) }) {
                    composable("szlaki") { EkranSzlaki(st, vm.klient, otworz, ustawienia) { vm.odswiezStatus() } }
                    composable("przebyte") { EkranPrzebyte(st, vm.klient, otworz, ustawienia) }
                    composable("plan") { EkranPlan(st, vm::ustawPlan, { vm.planuj(it) }, vm::zapiszKluczAI) { e -> if (e.szlak) otworz(e.id) else nav.navigate("miejsce/${e.id}") } }
                    composable("zdjecia") { EkranZdjecia(st, vm.klient, { l, i -> podglad = l to i }, vm::pokazFilmy, vm::wybierzOkres, ustawienia) }
                    composable("przewodnik") { EkranPrzewodnik(st, { nav.navigate("miejsce/$it") }, { if (st.polaczony) vm.synchronizuj() else ustawienia() }) }
                    composable("szlak/{id}") { EkranSzlaku(st, it.arguments?.getString("id").orEmpty(), vm.klient, { nav.popBackStack() }, vm::oznacz) { l, i -> podglad = l to i } }
                    composable("miejsce/{id}") { EkranMiejsca(st, it.arguments?.getString("id")?.toIntOrNull() ?: 0, vm::strona) { nav.popBackStack() } }
                    composable("polaczenie") { EkranPolaczenia(st, vm::polacz, { vm.synchronizuj() }, { vm.pobierzStrony() }, { vm.sprawdzWersje() }) { nav.popBackStack() } }
                }
            }
        }
        OknoNowejWersji(st, vm::aktualizuj, vm::pozniej, vm::zamknijCoNowego)
        podglad?.let { (l, i) -> Podglad(l, i, vm.klient) { podglad = null } }
    }
}
