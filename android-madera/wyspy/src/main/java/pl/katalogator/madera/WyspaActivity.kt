package pl.katalogator.madera

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.*
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.*
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.*
import pl.katalogator.madera.ui.*

/** Jedna wyspa jako część aplikacji; „wstecz” z jej pierwszej zakładki wraca na ekran startowy. */
class WyspaActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        WYSPA = WYSPY.find { it.klucz == intent.getStringExtra(KLUCZ) } ?: MADERA      // przed utworzeniem AppVM, także po odtworzeniu przez system
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(android.graphics.Color.TRANSPARENT))
        setContent { val vm: AppVM = viewModel(); val st by vm.stan.collectAsStateWithLifecycle(); MotywMadery(zTapety = st.zTapety) { Glowny(vm) }
            LifecycleResumeEffect(Unit) { vm.sprawdzPolaczenie(); onPauseOrDispose { } } }
    }
    companion object { private const val KLUCZ = "wyspa"; fun otworz(ctx: Context, w: Wyspa) = ctx.startActivity(Intent(ctx, WyspaActivity::class.java).putExtra(KLUCZ, w.klucz)) }
}

private enum class Zakladka(val trasa: String, val ikona: androidx.compose.ui.graphics.vector.ImageVector) {
    SZLAKI("szlaki", Icons.Default.Hiking), PRZEBYTE("przebyte", Icons.Default.DoneAll), PLAN("plan", Icons.Default.AutoAwesome), ZDJECIA("zdjecia", Icons.Default.PhotoLibrary), ODKRYJ("odkryj", Icons.Default.Explore);
    val nazwa get() = when (this) { SZLAKI -> if (WYSPA.rodzaje) "Trasy" else "Szlaki PR"; PRZEBYTE -> "Przebyte"; PLAN -> "Plan dnia"; ZDJECIA -> "Zdjęcia"; ODKRYJ -> "Odkryj" }
    val tytul get() = when (this) { SZLAKI -> "Szlaki ${WYSPA.dopelniacz}"; PRZEBYTE -> "Moje szlaki"; PLAN -> "Plan dnia"; ZDJECIA -> "Mapa zdjęć"; ODKRYJ -> "Odkryj ${WYSPA.nazwa.dropLast(1)}ę" }
}

private fun wglab(w: androidx.navigation.NavBackStackEntry) = Zakladka.entries.none { it.trasa == w.destination.route }

@Composable
fun Glowny(vm: AppVM) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val st by vm.stan.collectAsStateWithLifecycle()
    val nav = rememberNavController(); val wpis by nav.currentBackStackEntryAsState()
    val zak = Zakladka.entries.find { it.trasa == wpis?.destination?.route }
    var podglad by remember { mutableStateOf<Pair<List<Zdjecie>, Int>?>(null) }
    val dymek = remember { SnackbarHostState() }
    LaunchedEffect(st.komunikat) { st.komunikat?.let { dymek.showSnackbar(it, duration = SnackbarDuration.Long); vm.przeczytano() } }
    val ustawienia = { nav.navigate("polaczenie") { launchSingleTop = true } }
    val otworz: (String) -> Unit = { nav.navigate("szlak/$it") { launchSingleTop = true } }
    val przejdz: (Zakladka) -> Unit = { z -> nav.navigate(z.trasa) { popUpTo(nav.graph.findStartDestination().id) { saveState = true }; launchSingleTop = true; restoreState = true } }
    val ruch = MaterialTheme.motionScheme
    CompositionLocalProvider(LocalZapisWycieczki provides vm::zapiszWycieczke) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val szeroko = maxWidth >= 600.dp          // tablet, rozłożony telefon, telefon w poziomie: szyna zamiast paska
        Row(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
            if (szeroko && zak != null) WideNavigationRail(Modifier.fillMaxHeight()) {
                Zakladka.entries.forEach { z -> WideNavigationRailItem(railExpanded = false, selected = z == zak, onClick = { przejdz(z) }, icon = { Icon(z.ikona, null) }, label = { Text(z.nazwa) }) }
            }
            Scaffold(
                modifier = Modifier.weight(1f),
                topBar = { if (zak != null && zak != Zakladka.SZLAKI) TopAppBar({ Text(zak.tytul, Modifier.semantics { heading() }) }, navigationIcon = { PrzyciskStartu() }, colors = belka(), actions = { PrzyciskPolaczenia(st.polaczony, onClick = ustawienia) }) },
                bottomBar = {
                    if (zak != null && !szeroko) ShortNavigationBar {
                        Zakladka.entries.forEach { z ->
                            ShortNavigationBarItem(selected = z == zak, onClick = { przejdz(z) }, icon = { Icon(z.ikona, null) }, label = { Text(z.nazwa, maxLines = 1, softWrap = false) })
                        }
                    }
                },
                snackbarHost = { SnackbarHost(dymek) },
                contentWindowInsets = WindowInsets(0),
            ) { m ->
                Column(Modifier.padding(m)) {
                    st.trwa?.let {
                        Column(Modifier.fillMaxWidth().then(if (zak == null || zak == Zakladka.SZLAKI) Modifier.statusBarsPadding() else Modifier).padding(16.dp, 8.dp).semantics { liveRegion = LiveRegionMode.Polite }) {
                            LinearWavyProgressIndicator(Modifier.fillMaxWidth()); Text(it, Modifier.padding(top = 4.dp), style = MaterialTheme.typography.bodySmall)
                        }
                    }
                    NavHost(nav, Zakladka.SZLAKI.trasa, Modifier.weight(1f),
                        enterTransition = { if (wglab(targetState)) slideInHorizontally(ruch.defaultSpatialSpec()) { it / 3 } + fadeIn(ruch.defaultEffectsSpec()) else fadeIn(ruch.defaultEffectsSpec()) },
                        exitTransition = { fadeOut(ruch.fastEffectsSpec()) }, popEnterTransition = { fadeIn(ruch.defaultEffectsSpec()) },
                        popExitTransition = { if (wglab(initialState)) slideOutHorizontally(ruch.defaultSpatialSpec()) { it / 3 } + fadeOut(ruch.fastEffectsSpec()) else fadeOut(ruch.fastEffectsSpec()) }) {
                        composable("szlaki") { EkranSzlaki(st, vm.klient, otworz, ustawienia) { vm.odswiezStatus() } }
                        composable("przebyte") { EkranPrzebyte(st, vm.klient, otworz, ustawienia) }
                        composable("plan") { EkranPlanow(st, vm::zapiszWycieczke, { nav.navigate("wycieczka/$it") }) { EkranPlan(st, vm::ustawPlan, { vm.planuj(it) }, vm::zapiszKluczAI) { e -> if (e.szlak) otworz(e.id) else if (st.ciekawe.any { it.id == e.id }) nav.navigate("ciekawe/${e.id}") else nav.navigate("miejsce/${e.id}") } } }
                        composable("wycieczka/{id}") { EkranWycieczki(st, it.arguments?.getString("id").orEmpty(), vm::zapiszWycieczke, vm::szukajMiejsca, { e -> if (e.szlak) otworz(e.id) else if (st.ciekawe.any { it.id == e.id }) nav.navigate("ciekawe/${e.id}") else if (e.rodzaj == "miejsce") nav.navigate("miejsce/${e.id}") }) { nav.popBackStack() } }
                        composable("zdjecia") { EkranZdjecia(st, vm.klient, { l, i -> podglad = l to i }, vm::pokazFilmy, vm::wybierzOkres, ustawienia) }
                        composable("odkryj") { EkranOdkryj(st, { nav.navigate("ciekawe/$it") }) { EkranPrzewodnik(st, { nav.navigate("miejsce/$it") }, { if (st.polaczony) vm.synchronizuj() else ustawienia() }) } }
                        composable("ciekawe/{id}") { EkranCiekawe(st, it.arguments?.getString("id").orEmpty(), vm::morze, otworz, { nav.navigate("ciekawe/$it") }) { nav.popBackStack() } }
                        composable("szlak/{id}") { EkranSzlaku(st, it.arguments?.getString("id").orEmpty(), vm.klient, { nav.popBackStack() }, vm::oznacz) { l, i -> podglad = l to i } }
                        composable("miejsce/{id}") { EkranMiejsca(st, it.arguments?.getString("id")?.toIntOrNull() ?: 0, vm::strona, vm::morze) { nav.popBackStack() } }
                        composable("polaczenie") { EkranPolaczenia(st, { (ctx.applicationContext as? Gospodarz)?.ustawieniaPolaczenia(ctx) }, { vm.synchronizuj() }, { vm.pobierzStrony() }, vm::kolory, { when (it) { "pobierz" -> vm.pobierzMape(); "usun" -> vm.usunMape(); else -> vm.przerwijMape() } }) { nav.popBackStack() } }
                    }
                }
            }
        }
        podglad?.let { (l, i) -> Podglad(l, i, vm.klient) { podglad = null } }
    }
    }
}
