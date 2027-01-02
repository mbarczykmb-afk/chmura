package pl.katalogator.telefon

import android.annotation.SuppressLint
import pl.katalogator.madera.BladKatalogatora
import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Environment
import android.view.View
import android.view.ViewGroup
import android.webkit.*
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.launch
import okhttp3.HttpUrl

/** Strona Katalogatora w zakładce: [sprawdz] to lekkie zapytanie, które loguje, wybiera adres i mówi, czy jest zgoda. */
data class AdresStrony(val strona: String, val sprawdz: String)
val PRZEGLADARKA = AdresStrony("galeria?z=przegladarka&pilot=1", "api/pilot")
val PODROZE = AdresStrony("podroze/", "podroze/api/version")

private sealed interface Etap { data object Laduje : Etap; data object Gotowa : Etap; data class Blad(val kod: Int, val tekst: String) : Etap }

@SuppressLint("SetJavaScriptEnabled")
private fun utworz(ctx: Context) = WebView(ctx).apply {
    layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
    settings.apply { javaScriptEnabled = true; domStorageEnabled = true; mediaPlaybackRequiresUserGesture = false; useWideViewPort = true; loadWithOverviewMode = false
        userAgentString = "$userAgentString KatalogatorApka/${BuildConfig.VERSION_NAME}"      // strona wie, że „Wyślij” otwiera okno udostępniania Androida
        allowFileAccess = false; allowContentAccess = false; setSupportMultipleWindows(false); mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW }
    isVerticalScrollBarEnabled = false; overScrollMode = View.OVER_SCROLL_NEVER
}

/** [widoczna] = false: strona zostaje w pamięci (miejsce na osi czasu, otwarta wyprawa), tylko jej nie widać. */
@Composable
fun EkranStrony(vm: AppVM, adres: AdresStrony, widoczna: Boolean, naMape: Long?, poMapie: () -> Unit, odswiez: Int, pelnyEkran: (View?, (() -> Unit)?) -> Unit, doStartu: () -> Unit, ustawienia: () -> Unit) {
    val ctx = LocalContext.current; var etap by remember { mutableStateOf<Etap>(Etap.Laduje) }; var proba by remember { mutableIntStateOf(0) }; var nowa by remember { mutableIntStateOf(0) }
    val baza = remember { mutableStateOf<HttpUrl?>(null) }; var wybor by remember { mutableStateOf<ValueCallback<Array<Uri>>?>(null) }
    val pliki = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { l -> wybor?.onReceiveValue(l.toTypedArray()); wybor = null }
    val css = remember { ctx.assets.open("apka.css").bufferedReader().readText().replace("\n", " ") }; val wstecz = remember { ctx.assets.open("wstecz.js").bufferedReader().readText() }
    val tlo = MaterialTheme.colorScheme.surface.toArgb()
    val web = remember(nowa) { utworz(ctx) }
    val zakres = rememberCoroutineScope(); val szukajGps = { zakres.launch { web.evaluateJavascript(Polozenie.doStrony(Polozenie.ustal(ctx)), null) } }
    val zgodaGps = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { if (Polozenie.zgoda(ctx)) szukajGps() else web.evaluateJavascript(Polozenie.blad("Aplikacja nie ma zgody na lokalizację. Włączysz ją w ustawieniach telefonu albo wskaż start na mapie."), null) }
    DisposableEffect(web) { onDispose { (web.parent as? ViewGroup)?.removeView(web); web.destroy() } }

    LaunchedEffect(web) {
        web.webViewClient = object : WebViewClient() {
            private fun nasz(u: Uri) = baza.value?.let { u.host == it.host && u.port == it.port } == true
            override fun shouldOverrideUrlLoading(v: WebView, z: WebResourceRequest): Boolean {
                val u = z.url
                if (u.scheme == "katalogator") {      // przycisk „Wyślij” na naszej stronie
                    if (u.host == "udostepnij" && z.isForMainFrame && v.url?.let { nasz(Uri.parse(it)) } == true)
                        vm.udostepnij(u.getQueryParameter("ids").orEmpty().split(',').mapNotNull { it.toLongOrNull() }, u.getQueryParameter("z").orEmpty(), u.getQueryParameter("oryg") == "1") { ctx.startActivity(it) }
                    if (u.host == "zapisz-wyprawe" && z.isForMainFrame && v.url?.let { nasz(Uri.parse(it)) } == true) { fun q(n: String) = u.getQueryParameter(n).orEmpty()
                        vm.zapiszWyprawe(Wyprawa(q("id"), q("tytul").ifEmpty { "Wyprawa" }, q("kiedy"), q("od"), q("plik"))) }
                    if (z.isForMainFrame && v.url?.let { nasz(Uri.parse(it)) } == true) when (u.host) {      // Wycieczki: GPS telefonu i trasa dla Garmin Connect
                        "gps" -> if (Polozenie.zgoda(ctx)) szukajGps() else zgodaGps.launch(Polozenie.zgody)
                        "trasa" -> vm.udostepnijTrase(u.getQueryParameter("id").orEmpty(), if (u.getQueryParameter("f") == "fit") "fit" else "gpx", u.getQueryParameter("nazwa").orEmpty(), u.getQueryParameter("cel") == "garmin") { ctx.startActivity(it) }
                    }
                    return true
                }
                if (nasz(u)) return u.path.isNullOrEmpty() || u.path == "/"       // „/” to pilot — w aplikacji zastępują go zakładki
                if (u.scheme in listOf("http", "https", "geo", "mailto")) runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                return true
            }
            override fun onPageStarted(v: WebView, u: String?, i: Bitmap?) { styl(v) }
            override fun onPageCommitVisible(v: WebView, u: String?) { styl(v); if (etap !is Etap.Blad) etap = Etap.Gotowa }
            override fun onReceivedError(v: WebView, z: WebResourceRequest, e: WebResourceError) { if (z.isForMainFrame) etap = Etap.Blad(0, "Brak połączenia z komputerem. Poza domem włącz Tailscale w telefonie; sprawdź też, czy komputer i Katalogator są włączone.") }
            override fun onReceivedHttpError(v: WebView, z: WebResourceRequest, r: WebResourceResponse) { if (z.isForMainFrame) etap = Etap.Blad(r.statusCode, "Katalogator odpowiedział błędem ${r.statusCode}.") }
            override fun onRenderProcessGone(v: WebView, d: RenderProcessGoneDetail): Boolean { nowa++; return true }      // system odzyskał pamięć — strona wczyta się od nowa
            private fun styl(v: WebView) = v.evaluateJavascript("(()=>{if(document.getElementById('apka-css')||!document.head)return;const s=document.createElement('style');s.id='apka-css';s.textContent=${org.json.JSONObject.quote(css)};document.head.append(s)})()", null)
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onShowCustomView(v: View, c: CustomViewCallback) = pelnyEkran(v) { c.onCustomViewHidden() }
            override fun onHideCustomView() = pelnyEkran(null, null)
            override fun onShowFileChooser(w: WebView, c: ValueCallback<Array<Uri>>, p: FileChooserParams): Boolean { wybor?.onReceiveValue(null); wybor = c; pliki.launch(p.acceptTypes.firstOrNull { it.contains('/') } ?: "*/*"); return true }
        }
        web.setDownloadListener { u, _, opis, typ, _ ->
            if (!u.startsWith("http")) { vm.powiedz("Tego pliku nie da się zapisać z telefonu. Zrób eksport na komputerze."); return@setDownloadListener }
            val nazwa = URLUtil.guessFileName(u, opis, typ)
            runCatching { ctx.getSystemService(DownloadManager::class.java).enqueue(DownloadManager.Request(Uri.parse(u)).setMimeType(typ).setTitle(nazwa).addRequestHeader("Cookie", CookieManager.getInstance().getCookie(u).orEmpty())
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED).setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, nazwa)) }
                .onSuccess { vm.powiedz("Pobieram: $nazwa (folder Pobrane)") }.onFailure { vm.powiedz("Nie udało się pobrać pliku.") }
        }
    }
    LaunchedEffect(web, proba, odswiez) {
        etap = Etap.Laduje
        vm.przygotuj(adres.sprawdz).onSuccess { (b, t) ->
            baza.value = b
            CookieManager.getInstance().apply { setCookie("$b", "kat_s=$t; Path=/; HttpOnly; SameSite=Lax"); flush() }      // to samo ciasteczko, które program daje po PIN-ie
            if (vm.czyWyczyscicStrony()) web.clearCache(true)
            web.loadUrl("$b${adres.strona}")
        }.onFailure { etap = Etap.Blad((it as? BladKatalogatora)?.kod ?: 0, opisBledu(it)) }
    }
    LaunchedEffect(web, naMape, etap) { val id = naMape ?: return@LaunchedEffect; if (etap is Etap.Blad) return@LaunchedEffect poMapie(); if (etap != Etap.Gotowa) return@LaunchedEffect
        for (i in 0 until 40) { val w = kotlinx.coroutines.CompletableDeferred<String?>(); web.evaluateJavascript("typeof zlokalizuj==='function'&&typeof g!=='undefined'&&g.start?(zlokalizuj($id),1):0") { w.complete(it) }; if (w.await() == "1") return@LaunchedEffect poMapie(); kotlinx.coroutines.delay(250) }      // skrypty strony jeszcze się wczytują
        vm.powiedz("Mapa pojedynczego zdjęcia działa z Katalogatorem 1.80 albo nowszym na komputerze."); poMapie() }
    LaunchedEffect(web, tlo) { web.setBackgroundColor(tlo) }
    LaunchedEffect(web, widoczna) { if (widoczna) web.onResume() else web.onPause() }
    BackHandler(widoczna) { if (etap == Etap.Gotowa) web.evaluateJavascript(wstecz) { if (it != "1") doStartu() } else doStartu() }

    WarstwaStrony(widoczna) {
        key(web) { AndroidView({ web }, Modifier.fillMaxSize(), update = { it.visibility = if (widoczna && etap == Etap.Gotowa) View.VISIBLE else View.INVISIBLE }) }
        if (widoczna) when (val e = etap) {
            Etap.Laduje -> LoadingIndicator(Modifier.align(Alignment.Center).size(64.dp))
            Etap.Gotowa -> {}
            is Etap.Blad -> BladStrony(adres, e.kod, e.tekst + if (adres == PODROZE && e.kod == 0 && vm.stan.value.wyprawy.isNotEmpty()) "\n\nWyprawy zapisane w telefonie otworzysz z ekranu Start." else "", { proba++ }, ustawienia)
        }
    }
}

/** Obie strony leżą jedna na drugiej i zostają w pamięci. Ukryta nie może mieć tła: Podróże zasłaniały nim Przeglądarkę. */
@Composable
fun WarstwaStrony(widoczna: Boolean, tresc: @Composable BoxScope.() -> Unit) =
    Box(Modifier.fillMaxSize().then(if (widoczna) Modifier.background(MaterialTheme.colorScheme.surface) else Modifier), content = tresc)

@Composable
fun BladStrony(adres: AdresStrony, kod: Int, tekst: String, ponow: () -> Unit, ustawienia: () -> Unit) {
    // starsza wersja programu nie ma tej zgody i odpowiada, że Podróże są tylko na komputerze
    if (adres == WYCIECZKI && (kod == 404 || kod == 403)) return Pusto(Icons.Default.SystemUpdate, "Potrzebny nowszy Katalogator", "Wycieczki działają od wersji 1.79. Zaktualizuj program na komputerze, a pojawią się tutaj same.", "Sprawdź ponownie", ponow)
    val stary = adres == PODROZE && (kod == 404 || "tylko na komputerze" in tekst)
    when {
        stary -> Pusto(Icons.Default.SystemUpdate, "Potrzebny nowszy Katalogator", "Podróże na telefonie działają od wersji 1.66. Zaktualizuj program na komputerze, a potem włącz zgodę: Podróże → Dane i zdjęcia → Podróże na telefonie.", "Sprawdź ponownie", ponow)
        adres == PODROZE && kod == 403 -> Pusto(Icons.Default.Lock, "Włącz Podróże dla telefonu", "To historia Twoich lokalizacji, więc zgodę daje się na komputerze: Podróże → Dane i zdjęcia → Podróże na telefonie → zaznacz „Pokazuj Podróże na telefonie”.", "Sprawdź ponownie", ponow)
        kod == 401 -> Pusto(Icons.Default.Key, "Nie udało się zalogować", tekst, "Popraw PIN", ustawienia)
        else -> Pusto(Icons.Default.CloudOff, "Nie widzę komputera", tekst, "Spróbuj ponownie", ponow, "Ustawienia połączenia", ustawienia)
    }
}
