package pl.katalogator.telefon

import android.content.Intent
import android.os.Bundle
import android.view.View
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.zIndex
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import pl.katalogator.madera.WyspaActivity

class MainActivity : ComponentActivity() {
    private var prosba by mutableIntStateOf(0)      // wyspa poprosiła o ustawienia połączenia
    private val vm: AppVM by viewModels()
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState); enableEdgeToEdge()
        if (savedInstanceState == null) sprawdz(intent)
        setContent { Motyw { Glowny(vm, prosba) } }
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); sprawdz(intent) }
    private fun sprawdz(i: Intent) { if (i.getBooleanExtra(USTAWIENIA, false)) prosba++
        if (i.action != Intent.ACTION_SEND && i.action != Intent.ACTION_SEND_MULTIPLE) return
        @Suppress("DEPRECATION") val l = (if (i.action == Intent.ACTION_SEND) listOfNotNull(i.getParcelableExtra<android.net.Uri>(Intent.EXTRA_STREAM)) else i.getParcelableArrayListExtra<android.net.Uri>(Intent.EXTRA_STREAM).orEmpty()) + (0 until (i.clipData?.itemCount ?: 0)).mapNotNull { i.clipData!!.getItemAt(it).uri }
        val (inne, media) = l.filter { it.scheme == "content" }.distinct().partition { u -> (contentResolver.getType(u) ?: i.type).orEmpty().let { !it.startsWith("image/") && !it.startsWith("video/") } }      // tylko content:// — nikt nie podsunie nam naszych własnych plików
        if (media.isNotEmpty()) vm.przyjmij(media) else inne.firstOrNull()?.let { vm.wyslijTimeline(it) }
    }
}

enum class Zakladka(val nazwa: String, val ikona: ImageVector) { START("Start", Icons.Default.Home), PRZEGLADARKA("Przeglądarka", Icons.Default.PhotoLibrary), PODROZE("Podróże", Icons.Default.TravelExplore), WYCIECZKI("Wycieczki", Icons.Default.Route), DOGRAJ("Dograj", Icons.Default.Bolt) }
private enum class Nad { NIC, USTAWIENIA, WYBOR }

/** [strona] podmieniają testy (WebView nie rysuje się w Robolectric). */
@Composable
fun Glowny(vm: AppVM, prosbaUstawien: Int = 0, strona: (@Composable (AdresStrony) -> Unit)? = null) {
    val st by vm.stan.collectAsStateWithLifecycle(); val ctx = LocalContext.current
    var wybrana by rememberSaveable { mutableStateOf(Zakladka.START) }; var nad by rememberSaveable { mutableStateOf(Nad.NIC) }; var odswiezPrz by rememberSaveable { mutableIntStateOf(0) }
    var cel by rememberSaveable { mutableStateOf<Zakladka?>(null) }      // dokąd przejść po połączeniu z komputerem
    val zak = if (st.polaczony) wybrana else Zakladka.START
    var otwarte by remember { mutableStateOf(setOf(wybrana)) }; var ogladane by remember { mutableStateOf<Pair<List<DoObejrzenia>, Int>?>(null) }; var naMape by remember { mutableStateOf<Long?>(null) }; var film by remember { mutableStateOf<Pair<View, () -> Unit>?>(null) }
    var wyprawa by remember { mutableStateOf<Wyprawa?>(null) }
    val dymek = remember { SnackbarHostState() }
    LaunchedEffect(st.komunikat) { st.komunikat?.let { dymek.showSnackbar(it, duration = SnackbarDuration.Long); vm.przeczytano() } }
    LaunchedEffect(prosbaUstawien) { if (prosbaUstawien > 0) nad = Nad.USTAWIENIA }
    if (zak == Zakladka.DOGRAJ) LifecycleResumeEffect(Unit) { vm.sledz(); onPauseOrDispose { } }
    val ustawienia = { nad = Nad.USTAWIENIA }
    val przejdz: (Zakladka) -> Unit = { if (st.polaczony || it == Zakladka.START) { wybrana = it; otwarte = otwarte + it } else { cel = it; nad = Nad.USTAWIENIA } }
    val doStartu = { przejdz(Zakladka.START) }
    LaunchedEffect(st.polaczony) { cel?.let { if (st.polaczony) { cel = null; nad = Nad.NIC; przejdz(it) } } }
    BoxWithConstraints(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface)) {
        val szeroko = maxWidth >= 600.dp; val pasek = zak != Zakladka.START
        Row(Modifier.fillMaxSize()) {
            if (szeroko && pasek) WideNavigationRail(Modifier.fillMaxHeight(), colors = WideNavigationRailDefaults.colors(containerColor = MaterialTheme.colorScheme.surfaceContainer)) { Zakladka.entries.forEach { z -> WideNavigationRailItem(railExpanded = false, selected = z == zak, onClick = { ogladane = null; przejdz(z) }, icon = { Icon(z.ikona, null) }, label = { Text(z.nazwa) }) } }
            Scaffold(Modifier.weight(1f), snackbarHost = { if (nad == Nad.NIC) SnackbarHost(dymek, if (pasek) Modifier else Modifier.navigationBarsPadding()) }, contentWindowInsets = WindowInsets(0),
                topBar = { if (zak == Zakladka.DOGRAJ) TopAppBar({ Text("Dograj", Modifier.semantics { heading() }) }, actions = { IconButton(ustawienia) { Icon(Icons.Default.Settings, "Połączenie i ustawienia") } }) },
                bottomBar = { if (!szeroko && pasek) ShortNavigationBar { Zakladka.entries.forEach { z -> ShortNavigationBarItem(selected = z == zak, onClick = { ogladane = null; przejdz(z) }, icon = { Icon(z.ikona, null) }, label = { Text(z.nazwa, maxLines = 1, softWrap = false, overflow = androidx.compose.ui.text.style.TextOverflow.Visible, style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.5.sp, letterSpacing = 0.sp)) }) } } }) { m ->
                Column(Modifier.padding(m).fillMaxSize()) {
                    if (zak == Zakladka.PRZEGLADARKA && st.staryKomputer) Text("Na komputerze działa Katalogator ${st.wersjaKomputera}. Zaktualizuj go do $POTRZEBNA lub nowszego, żeby mieć wszystkie funkcje.",
                        Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.tertiaryContainer).statusBarsPadding().padding(16.dp, 10.dp), color = MaterialTheme.colorScheme.onTertiaryContainer, style = MaterialTheme.typography.bodyMedium)
                    Box(Modifier.fillMaxSize()) {
                        for ((z, a) in listOf(Zakladka.PRZEGLADARKA to PRZEGLADARKA, Zakladka.PODROZE to PODROZE, Zakladka.WYCIECZKI to pl.katalogator.telefon.WYCIECZKI)) if (z in otwarte && st.polaczony) key(z) {
                            Box(Modifier.zIndex(if (z == zak) 1f else 0f).fillMaxSize().then(if (z != zak) Modifier else if (z == Zakladka.PRZEGLADARKA && st.staryKomputer) Modifier.imePadding() else Modifier.background(MaterialTheme.colorScheme.surfaceContainer).statusBarsPadding().imePadding())) {
                                if (strona != null) { if (z == zak) strona(a) }
                                else EkranStrony(vm, a, z == zak && nad == Nad.NIC, if (a == PRZEGLADARKA) naMape else null, { naMape = null }, if (a == PRZEGLADARKA) odswiezPrz else 0, { v, koniec -> film = if (v != null && koniec != null) v to koniec else null }, doStartu, ustawienia)
                            }
                        }
                        if (zak == Zakladka.START) EkranStartowy(st, przejdz, { WyspaActivity.otworz(ctx, it) }, ustawienia, vm, { l, i -> ogladane = l to i }) { wyprawa = it }
                        if (zak == Zakladka.DOGRAJ) { BackHandler(onBack = doStartu)
                            EkranDograj(st, { vm.dograj() }, { vm.przerwijSkan() }, { vm.sledz() }, { odswiezPrz++; przejdz(Zakladka.PRZEGLADARKA) }, { nad = Nad.WYBOR }, vm::przerwijWysylanie, vm) }
                    }
                }
            }
        }
        if (nad != Nad.NIC) { val zamknij = { nad = Nad.NIC; cel = null }; BackHandler(onBack = zamknij)
            Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) { if (nad == Nad.WYBOR) EkranWyboru(st, vm, zamknij) else EkranPolaczenia(st, vm, zamknij) }
            SnackbarHost(dymek, Modifier.align(androidx.compose.ui.Alignment.BottomCenter).navigationBarsPadding().imePadding()) }      // komunikat nad ustawieniami, a nie pod nimi
        OknoWersji(st, vm)
        if (st.zUdostepnienia.isNotEmpty()) OknoUdostepnionych(st, vm, { przejdz(Zakladka.DOGRAJ) }, ustawienia)
        wyprawa?.let { w -> vm.plikWyprawy(w)?.let { EkranWyprawy(w, it, { wyprawa = null }) { wyprawa = null; vm.usunWyprawe(w) } } }
        if (zak == Zakladka.START) ogladane?.let { (l, i) -> Ogladanie(l, i, vm::gdzie, { nr, id -> ogladane = l to nr; naMape = id; przejdz(Zakladka.PRZEGLADARKA) }) { ogladane = null } }      // po „wstecz” z mapy zdjęcie nadal jest otwarte
        st.przygotowanie?.let { (i, n) -> AlertDialog({}, { TextButton(vm::przerwijUdostepnianie) { Text("Anuluj") } }, title = { Text("Przygotowuję do wysłania") },
            text = { Column { LinearWavyProgressIndicator({ i / n.toFloat() }, Modifier.fillMaxWidth()); Text("$i z $n", Modifier.padding(top = 8.dp)) } }) }
        film?.let { (v, koniec) -> BackHandler { koniec(); film = null }; AndroidView({ v.apply { (parent as? android.view.ViewGroup)?.removeView(this) } }, Modifier.fillMaxSize().background(Color.Black)) }
    }
}

@Composable
fun EkranPolaczenia(st: Stan, vm: AppVM, wroc: () -> Unit) {
    var adres by rememberSaveable { mutableStateOf(st.adres.removePrefix("http://").trimEnd('/')) }; var adres2 by rememberSaveable { mutableStateOf(st.adres2.removePrefix("http://").trimEnd('/')) }; var pin by rememberSaveable { mutableStateOf(st.pin) }
    Column(Modifier.fillMaxSize()) {
        TopAppBar({ Text("Połączenie i ustawienia", Modifier.semantics { heading() }) }, navigationIcon = { IconButton(wroc) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Wróć") } })
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).imePadding().padding(16.dp).widthIn(max = 560.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (!st.polaczony) Text("Zdjęcia i podróże zostają na Twoim komputerze, a telefon łączy się z nim bezpośrednio. Na komputerze otwórz Ustawienia → Telefon, włącz udostępnianie i przepisz stamtąd adres oraz PIN.")
            val uri = KeyboardOptions(keyboardType = KeyboardType.Uri, autoCorrectEnabled = false)
            OutlinedTextField(adres, { adres = it }, Modifier.fillMaxWidth(), label = { Text("Adres komputera") }, singleLine = true, supportingText = { Text("Domowy 192.168… albo Tailscale 100.… Port 8765 dopisze się sam.") }, keyboardOptions = uri)
            OutlinedTextField(adres2, { adres2 = it }, Modifier.fillMaxWidth(), label = { Text("Drugi adres (opcjonalnie)") }, singleLine = true, supportingText = { Text("Aplikacja sama wybierze ten, który działa: w domu albo przez Tailscale.") }, keyboardOptions = uri)
            OutlinedTextField(pin, { pin = it }, Modifier.fillMaxWidth(), label = { Text("PIN z Katalogatora") }, singleLine = true, visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword))
            st.trwa?.let { Column(Modifier.semantics { liveRegion = LiveRegionMode.Polite }) { LinearWavyProgressIndicator(Modifier.fillMaxWidth()); Text(it, Modifier.padding(top = 6.dp)) } }
            Button({ vm.polacz(adres, adres2, pin) }, Modifier.fillMaxWidth().heightIn(min = 56.dp), enabled = adres.isNotBlank() && pin.isNotBlank() && st.trwa == null) { Text("Połącz", style = MaterialTheme.typography.titleMedium) }
            if (st.polaczony) Text("Połączono" + st.droga?.let { ": $it" }.orEmpty() + (if (st.wersjaKomputera.isNotEmpty()) "\nKatalogator na komputerze: ${st.wersjaKomputera}" + (if (st.staryKomputer) " (za stary, potrzebny $POTRZEBNA)" else "") else ""), color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (st.polaczony) SamoWDomu(st, vm)
            Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                Text("Wersja ${BuildConfig.VERSION_NAME}", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant); TextButton({ vm.sprawdzWersje() }, enabled = !st.sprawdza) { Text(if (st.sprawdza) "Sprawdzam…" else "Sprawdź aktualizacje") } }
            Spacer(Modifier.navigationBarsPadding())
        }
    }
}

@Composable
private fun SamoWDomu(st: Stan, vm: AppVM) { val ctx = LocalContext.current; val prosba = androidx.activity.compose.rememberLauncherForActivityResult(androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions()) { if (Galeria.zgoda(ctx)) vm.ustawAuto(true) else vm.powiedz("Bez zgody na zdjęcia automatyczne wysyłanie nie zadziała.") }
    val k = ListItemDefaults.segmentedColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
    Column(verticalArrangement = Arrangement.spacedBy(ListItemDefaults.SegmentedGap)) {
        SegmentedListItem(checked = st.auto, onCheckedChange = { if (!it) vm.ustawAuto(false) else if (Galeria.zgoda(ctx) && Galeria.zGps(ctx)) vm.ustawAuto(true) else prosba.launch(Galeria.zgody) }, shapes = ListItemDefaults.segmentedShapes(0, if (st.auto) 2 else 1), colors = k, supportingContent = { Text("Co godzinę, na Wi-Fi w domu, gdy komputer jest włączony. Od dzisiejszych zdjęć.") }, trailingContent = { Switch(st.auto, null) }) { Text("Wysyłaj nowe zdjęcia same") }
        if (st.auto) SegmentedListItem(checked = st.autoFilmy, onCheckedChange = { vm.ustawAuto(true, it) }, shapes = ListItemDefaults.segmentedShapes(1, 2), colors = k, trailingContent = { Switch(st.autoFilmy, null) }) { Text("Także filmy") } } }

@Composable
private fun OknoUdostepnionych(st: Stan, vm: AppVM, dalej: () -> Unit, ustawienia: () -> Unit) = AlertDialog(vm::odrzucUdostepnione, { if (st.polaczony) Button({ if (vm.wyslijUdostepnione()) dalej() }) { Text("Wyślij") } else Button(ustawienia) { Text("Połącz z komputerem") } }, dismissButton = { TextButton(vm::odrzucUdostepnione) { Text("Anuluj") } },
    title = { Text("Wysłać na komputer?") }, text = { Column(verticalArrangement = Arrangement.spacedBy(12.dp)) { Text("${plikow(st.zUdostepnienia.size)}, ${rozmiar(st.zUdostepnienia.sumOf { it.rozmiar })}. Trafią do biblioteki, do folderu „Z telefonu”."); if (st.polaczony) WyborAlbumu(st, vm) } })

@Composable
private fun OknoWersji(st: Stan, vm: AppVM) {
    @Composable fun Lista(z: List<String>) = z.forEach { Row(Modifier.padding(vertical = 3.dp)) { Text("•  "); Text(it) } }
    val n = st.nowaWersja
    if (st.coNowego.isNotEmpty()) AlertDialog(vm::zamknijCoNowego, { TextButton(vm::zamknijCoNowego) { Text("OK") } }, title = { Text("Co nowego") },
        text = { Column(Modifier.verticalScroll(rememberScrollState())) { st.coNowego.forEach { w -> Text("Wersja ${w.wersja}", Modifier.padding(top = 8.dp), fontWeight = FontWeight.Bold); Lista(w.zmiany) } } })
    else if (n != null) AlertDialog(vm::pozniej, { Button({ vm.aktualizuj() }) { Text("Zaktualizuj") } }, dismissButton = { TextButton(vm::pozniej) { Text("Później") } }, title = { Text("Jest nowa wersja ${n.wersja}") },
        text = { Column(Modifier.verticalScroll(rememberScrollState())) { Text("Masz wersję ${BuildConfig.VERSION_NAME}. Co się zmieniło:"); Spacer(Modifier.height(6.dp)); if (n.zmiany.isEmpty()) Text("Brak opisu zmian.") else Lista(n.zmiany) } })
}
