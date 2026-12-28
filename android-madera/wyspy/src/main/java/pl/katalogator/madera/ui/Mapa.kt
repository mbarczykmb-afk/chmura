package pl.katalogator.madera.ui

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.*
import android.view.MotionEvent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Layers
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material.icons.filled.ZoomOutMap
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.LifecycleEventObserver
import androidx.core.graphics.drawable.toBitmap
import coil.imageLoader
import coil.request.ImageRequest
import org.osmdroid.tileprovider.MapTileProviderArray
import org.osmdroid.tileprovider.MapTileProviderBasic
import org.osmdroid.tileprovider.modules.MBTilesFileArchive
import org.osmdroid.tileprovider.modules.MapTileApproximater
import org.osmdroid.tileprovider.modules.MapTileFileArchiveProvider
import org.osmdroid.tileprovider.tilesource.XYTileSource
import org.osmdroid.tileprovider.util.SimpleRegisterReceiver
import org.osmdroid.tileprovider.tilesource.TileSourceFactory
import org.osmdroid.util.BoundingBox
import org.osmdroid.util.GeoPoint
import org.osmdroid.views.CustomZoomButtonsController
import org.osmdroid.views.MapView
import org.osmdroid.views.Projection
import org.osmdroid.views.overlay.Overlay
import org.osmdroid.views.overlay.mylocation.GpsMyLocationProvider
import org.osmdroid.views.overlay.mylocation.MyLocationNewOverlay
import pl.katalogator.madera.MapaZapas
import pl.katalogator.madera.Punkt
import pl.katalogator.madera.WYSPA
import pl.katalogator.madera.Zdjecie
import kotlin.math.floor
import kotlin.math.hypot

data class Linia(val id: String, val odcinki: List<List<Punkt>>, val kolor: Int, val grubosc: Float = 5f, val przerywana: Boolean = false)
data class Pinezka(val id: String, val punkt: Punkt, val kolor: Int, val znak: String = "", val opis: String = "")

val CALA_WYSPA get() = WYSPA.obszar

private enum class Podklad(val nazwa: String, val zrodlo: String) { TOPO("Mapa turystyczna", "© OpenStreetMap, SRTM · OpenTopoMap (CC-BY-SA)"), ZWYKLA("Zwykła mapa", "© autorzy OpenStreetMap"), ZAPAS("Mapa z telefonu (bez zasięgu)", "© autorzy OpenStreetMap, Overture Maps, SRTM") }
private fun jestSiec(ctx: Context) = ctx.getSystemService(android.net.ConnectivityManager::class.java)?.let { it.getNetworkCapabilities(it.activeNetwork)?.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET) } != false
private fun MapView.ustaw(ctx: Context, p: Podklad) {
    if (p == Podklad.ZAPAS) {
        val z = XYTileSource("zapas-${WYSPA.klucz}", 9, 15, 256, ".webp", arrayOf()); val r = SimpleRegisterReceiver(ctx.applicationContext)
        val a = MapTileFileArchiveProvider(r, z, arrayOf(MBTilesFileArchive.getDatabaseFileArchive(MapaZapas(ctx.filesDir, WYSPA).plik)))
        tileProvider = MapTileProviderArray(z, r, arrayOf(a, MapTileApproximater().apply { addProvider(a) }))      // większe zbliżenie: powiększone kafelki z zapasu
    } else { if (tileProvider !is MapTileProviderBasic) tileProvider = MapTileProviderBasic(ctx.applicationContext); setTileSource(if (p == Podklad.TOPO) TileSourceFactory.OpenTopo else TileSourceFactory.MAPNIK) }
}

/** Jedna mapa dla całej aplikacji: linie szlaków, pinezki i grupowane zdjęcia. Obejrzane kafelki zostają w telefonie. */
@Composable
fun Mapa(
    modifier: Modifier = Modifier,
    linie: List<Linia> = emptyList(),
    pinezki: List<Pinezka> = emptyList(),
    zdjecia: List<Zdjecie> = emptyList(),
    miniatura: (Zdjecie) -> String? = { null },
    obszar: List<Punkt> = CALA_WYSPA,
    kluczObszaru: Any = Unit,
    rysujLinie: Boolean = false,
    naLinie: (String) -> Unit = {},
    naPinezke: (String) -> Unit = {},
    naZdjecia: (List<Zdjecie>) -> Unit = {},
) {
    val ctx = LocalContext.current
    val ust = remember { ctx.getSharedPreferences("ust", Context.MODE_PRIVATE) }
    val zapas = remember { MapaZapas(ctx.filesDir, WYSPA).jest }
    var podklad by remember { mutableStateOf(if (zapas && !jestSiec(ctx)) Podklad.ZAPAS else ust.getString("podklad", null)?.let { n -> Podklad.entries.find { it.name == n && (it != Podklad.ZAPAS || zapas) } } ?: if (ust.getBoolean("topo", true)) Podklad.TOPO else Podklad.ZWYKLA) }
    var gps by remember { mutableStateOf(false) }
    val warstwa = remember { WarstwaMadery(ctx) }
    warstwa.naLinie = naLinie; warstwa.naPinezke = naPinezke; warstwa.naZdjecia = naZdjecia; warstwa.miniatura = miniatura
    val mapa = remember {
        MapView(ctx).apply {
            setMultiTouchControls(true); zoomController.setVisibility(CustomZoomButtonsController.Visibility.NEVER)
            minZoomLevel = 8.0; maxZoomLevel = 19.0; isTilesScaledToDpi = true
            runCatching { ustaw(ctx, podklad) }.onFailure { podklad = Podklad.TOPO; ustaw(ctx, podklad) }
            overlays += warstwa
        }
    }
    val mojePolozenie = remember { MyLocationNewOverlay(GpsMyLocationProvider(ctx), mapa) }
    val wlaczGps = {
        gps = true
        if (mojePolozenie !in mapa.overlays) mapa.overlays += mojePolozenie
        mojePolozenie.enableMyLocation(); mojePolozenie.enableFollowLocation()
        if (mapa.zoomLevelDouble < 14) mapa.controller.setZoom(15.0)
    }
    val zgoda = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { w -> if (w.values.any { it }) wlaczGps() }
    val cykl = LocalLifecycleOwner.current.lifecycle
    DisposableEffect(cykl) {
        val o = LifecycleEventObserver { _, e ->
            if (e == Lifecycle.Event.ON_RESUME) { mapa.onResume(); if (gps) mojePolozenie.enableMyLocation() }
            if (e == Lifecycle.Event.ON_PAUSE) { mapa.onPause(); mojePolozenie.disableMyLocation() }
        }
        cykl.addObserver(o); onDispose { cykl.removeObserver(o); mojePolozenie.disableMyLocation(); mapa.onDetach() }
    }
    val dopasuj = {
        val p = obszar.ifEmpty { CALA_WYSPA }
        val b = BoundingBox(p.maxOf { it.lat }, p.maxOf { it.lon }, p.minOf { it.lat }, p.minOf { it.lon })
        if (p.size == 1) { mapa.controller.setZoom(15.5); mapa.controller.setCenter(GeoPoint(p[0].lat, p[0].lon)) }
        else mapa.zoomToBoundingBox(b.increaseByScale(1.15f), false, if (pinezki.size > 2) 110 else 40)
    }
    LaunchedEffect(kluczObszaru) {
        mojePolozenie.disableFollowLocation()
        if (mapa.width > 0 && mapa.height > 0) dopasuj()
        else mapa.addOnFirstLayoutListener { _, _, _, _, _ -> dopasuj() }
    }
    LaunchedEffect(rysujLinie) {        // trasa rysuje się raz, od startu do mety
        if (rysujLinie) { androidx.compose.animation.core.animate(0f, 1f, animationSpec = androidx.compose.animation.core.tween(2200, 500)) { v, _ -> warstwa.postep = v; mapa.invalidate() } }
        warstwa.postep = 1f; mapa.invalidate()
    }
    LaunchedEffect(linie, pinezki, zdjecia) { warstwa.ustaw(linie, pinezki, zdjecia); mapa.invalidate() }
    Box(modifier.clipToBounds()) {       // MapView rysuje poza swoim obszarem
        AndroidView({ mapa }, Modifier.fillMaxSize())
        Text(podklad.zrodlo, Modifier.align(Alignment.BottomStart)
            .background(androidx.compose.ui.graphics.Color(0xB3FFFFFF)).padding(horizontal = 5.dp, vertical = 1.dp), fontSize = 9.sp, lineHeight = 11.sp, color = androidx.compose.ui.graphics.Color(0xFF333333))
        Column(Modifier.align(Alignment.TopEnd).padding(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val nast = Podklad.entries.filter { it != Podklad.ZAPAS || zapas }.let { l -> l[(l.indexOf(podklad) + 1) % l.size] }
            Kolko(Icons.Default.Layers, nast.nazwa) { runCatching { mapa.ustaw(ctx, nast) }.onSuccess { podklad = nast; ust.edit().putString("podklad", nast.name).apply(); mapa.invalidate() }.onFailure { mapa.ustaw(ctx, podklad) } }
            Kolko(Icons.Default.MyLocation, "Moje położenie", gps) {
                if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED) wlaczGps()
                else zgoda.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
            }
            Kolko(Icons.Default.ZoomOutMap, "Pokaż całość") { mojePolozenie.disableFollowLocation(); dopasuj() }
        }
    }
}

@Composable
private fun Kolko(ikona: androidx.compose.ui.graphics.vector.ImageVector, opis: String, wlaczone: Boolean = false, akcja: () -> Unit) =
    SmallFloatingActionButton(akcja, shape = CircleShape,
        containerColor = if (wlaczone) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainer,
        contentColor = if (wlaczone) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface) { Icon(ikona, opis) }

/** Rysuje wszystko w jednym przebiegu — tysiące zdjęć i ponad sto szlaków bez osobnych obiektów na mapie. */
private class WarstwaMadery(private val ctx: Context) : Overlay() {
    var naLinie: (String) -> Unit = {}; var naPinezke: (String) -> Unit = {}; var naZdjecia: (List<Zdjecie>) -> Unit = {}
    var miniatura: (Zdjecie) -> String? = { null }; var postep = 1f
    private class LiniaG(val l: Linia, val odc: List<List<GeoPoint>>, val b: BoundingBox)
    private class Grupa(val zdj: List<Zdjecie>, val g: GeoPoint)
    private var linie = emptyList<LiniaG>(); private var pinezki = emptyList<Pair<Pinezka, GeoPoint>>(); private var zdjecia = emptyList<Zdjecie>()
    private var grupy = emptyList<Grupa>(); private var zoomGrup = -1
    private val dp = ctx.resources.displayMetrics.density
    private val obrazy = object : LinkedHashMap<Long, Bitmap>(64, .75f, true) { override fun removeEldestEntry(e: MutableMap.MutableEntry<Long, Bitmap>) = size > 150 }
    private val wDrodze = HashSet<Long>(); private val bezObrazu = HashSet<Long>()
    private val pedzel = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND; strokeJoin = Paint.Join.ROUND }
    private val wypeln = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val tekst = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER; typeface = Typeface.DEFAULT_BOLD; color = Color.WHITE }

    fun ustaw(l: List<Linia>, p: List<Pinezka>, z: List<Zdjecie>) {
        linie = l.mapNotNull { x ->
            val o = x.odcinki.filter { it.size > 1 }.map { q -> q.map { GeoPoint(it.lat, it.lon) } }
            if (o.isEmpty()) null else LiniaG(x, o, BoundingBox.fromGeoPoints(o.flatten()))
        }
        pinezki = p.map { it to GeoPoint(it.punkt.lat, it.punkt.lon) }
        if (z !== zdjecia) { zdjecia = z; zoomGrup = -1; bezObrazu.clear() }
    }

    private fun policzGrupy(zoom: Int) {
        if (zoom == zoomGrup) return
        zoomGrup = zoom
        val kom = 360.0 / (1L shl zoom) * (62 * dp) / (256 * dp)
        grupy = zdjecia.groupBy { floor(it.lat / (kom * .84)).toLong() to floor(it.lon / kom).toLong() }.values
            .map { l -> val s = l[l.size / 2]; Grupa(l, GeoPoint(s.lat, s.lon)) }.sortedBy { it.zdj.size }
    }

    override fun draw(c: Canvas, pr: Projection) {
        val p = android.graphics.Point(); val widok = pr.boundingBox.increaseByScale(1.3f)
        for (l in linie) {
            if (!widok.overlaps(l.b, pr.zoomLevel)) continue
            for (o in l.odc) {
                val s = Path(); var ox = 0; var oy = 0
                o.forEachIndexed { i, g ->
                    pr.toPixels(g, p)
                    if (i == 0) s.moveTo(p.x.toFloat(), p.y.toFloat())
                    else if (i == o.lastIndex || hypot((p.x - ox).toDouble(), (p.y - oy).toDouble()) > 2) s.lineTo(p.x.toFloat(), p.y.toFloat()) else return@forEachIndexed
                    ox = p.x; oy = p.y
                }
                pedzel.pathEffect = null; pedzel.color = Color.WHITE; pedzel.alpha = 220; pedzel.strokeWidth = (l.l.grubosc + 3) * dp; c.drawPath(s, pedzel)
                pedzel.color = l.l.kolor; pedzel.alpha = 255; pedzel.strokeWidth = l.l.grubosc * dp
                if (l.l.przerywana) pedzel.pathEffect = DashPathEffect(floatArrayOf(7 * dp, 8 * dp), 0f)
                if (postep >= 1f) c.drawPath(s, pedzel) else {
                    val mi = PathMeasure(s, false); val cz = Path(); mi.getSegment(0f, mi.length * postep, cz, true); c.drawPath(cz, pedzel)
                    val q = FloatArray(2); if (mi.getPosTan(mi.length * postep, q, null)) { wypeln.shader = null; wypeln.color = Color.WHITE; c.drawCircle(q[0], q[1], 8 * dp, wypeln); wypeln.color = 0xFFE08A00.toInt(); c.drawCircle(q[0], q[1], 5.5f * dp, wypeln) }
                }
            }
        }
        if (zdjecia.isNotEmpty()) {
            policzGrupy(floor(pr.zoomLevel).toInt())
            for (g in grupy) if (widok.contains(g.g)) { pr.toPixels(g.g, p); rysujZdjecie(c, p.x.toFloat(), p.y.toFloat(), g) }
        }
        for ((z, g) in pinezki) if (widok.contains(g)) { pr.toPixels(g, p); rysujPinezke(c, p.x.toFloat(), p.y.toFloat(), z) }
    }

    private fun rysujPinezke(c: Canvas, x: Float, y: Float, z: Pinezka) {
        val r = 13 * dp; val cy = y - r * 1.55f
        val s = Path().apply { addCircle(x, cy, r, Path.Direction.CW) }
        s.op(Path().apply { moveTo(x - r * .75f, cy + r * .6f); lineTo(x, y); lineTo(x + r * .75f, cy + r * .6f); close() }, Path.Op.UNION)
        pedzel.pathEffect = null; pedzel.color = Color.WHITE; pedzel.strokeWidth = 3 * dp; c.drawPath(s, pedzel)
        wypeln.shader = null; wypeln.color = z.kolor; c.drawPath(s, wypeln)
        if (z.znak.isNotEmpty()) { tekst.textSize = (if (z.znak.length > 2) 9 else 13) * dp; c.drawText(z.znak, x, cy + tekst.textSize * .36f, tekst) }
    }

    private fun rysujZdjecie(c: Canvas, x: Float, y: Float, g: Grupa) {
        // okładka: zdjęcie ze środka grupy; gdy nie ma miniatury, kolejne. Film tylko wtedy, gdy nie ma zdjęcia — mniejszym kółkiem
        val sr = g.zdj.size / 2; val kand = (g.zdj.drop(sr) + g.zdj.take(sr)).sortedBy { it.film }
        val z = kand.firstOrNull { it.id !in bezObrazu } ?: kand[0]; val pusta = z.id in bezObrazu
        val r = (if (z.film) 15 else 22) * dp
        wypeln.shader = null; wypeln.color = Color.WHITE; c.drawCircle(x, y, r + 2.5f * dp, wypeln)
        val b = obrazy[z.id]
        if (b == null) { wypeln.color = 0xFF9DB8A8.toInt(); c.drawCircle(x, y, r, wypeln)
            if (!pusta) wczytaj(z) else if (z.film) { wypeln.color = Color.WHITE; c.drawPath(Path().apply { moveTo(x - r * .3f, y - r * .45f); lineTo(x + r * .5f, y); lineTo(x - r * .3f, y + r * .45f); close() }, wypeln) } }
        else {
            val sk = 2 * r / minOf(b.width, b.height)
            wypeln.shader = BitmapShader(b, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP).apply {
                setLocalMatrix(Matrix().apply { setScale(sk, sk); postTranslate(x - b.width * sk / 2, y - b.height * sk / 2) })
            }
            c.drawCircle(x, y, r, wypeln); wypeln.shader = null
        }
        if (g.zdj.size > 1) {
            val t = if (g.zdj.size > 999) "${g.zdj.size / 1000}k" else "${g.zdj.size}"
            tekst.textSize = 11 * dp; val w = maxOf(tekst.measureText(t) / 2 + 6 * dp, 10 * dp)
            wypeln.color = 0xFFE08A00.toInt(); c.drawRoundRect(x + r * .5f - w, y - r - 6 * dp, x + r * .5f + w, y - r + 12 * dp, 9 * dp, 9 * dp, wypeln)
            c.drawText(t, x + r * .5f, y - r + 7 * dp, tekst)
        }
    }

    private var ostatniaMapa: MapView? = null
    private fun wczytaj(z: Zdjecie) {
        val u = miniatura(z) ?: return
        if (wDrodze.size > 24 || !wDrodze.add(z.id)) return
        ctx.imageLoader.enqueue(ImageRequest.Builder(ctx).data(u).size(160).allowHardware(false)
            .target(onSuccess = { obrazy[z.id] = it.toBitmap(); wDrodze -= z.id; ostatniaMapa?.postInvalidate() }, onError = { wDrodze -= z.id; bezObrazu += z.id; ostatniaMapa?.postInvalidate() }).build())
    }

    override fun draw(c: Canvas, m: MapView, cien: Boolean) { ostatniaMapa = m; if (!cien) draw(c, m.projection) }

    override fun onSingleTapConfirmed(e: MotionEvent, m: MapView): Boolean {
        val pr = m.projection; val p = android.graphics.Point()
        fun d(g: GeoPoint, dy: Float = 0f): Double { pr.toPixels(g, p); return hypot((p.x - e.x).toDouble(), (p.y + dy - e.y).toDouble()) }
        pinezki.minByOrNull { d(it.second, -20 * dp) }?.let { if (d(it.second, -20 * dp) < 24 * dp) { naPinezke(it.first.id); return true } }
        if (zdjecia.isNotEmpty()) {
            policzGrupy(floor(pr.zoomLevel).toInt())
            grupy.minByOrNull { d(it.g) }?.let { if (d(it.g) < 26 * dp) { naZdjecia(it.zdj); return true } }
        }
        var naj = 18.0 * dp; var id: String? = null
        for (l in linie) for (o in l.odc) {
            var ax = 0f; var ay = 0f
            o.forEachIndexed { i, g ->
                pr.toPixels(g, p); val bx = p.x.toFloat(); val by = p.y.toFloat()
                if (i > 0) {
                    val dx = bx - ax; val dy = by - ay; val q = dx * dx + dy * dy
                    val t = if (q == 0f) 0f else (((e.x - ax) * dx + (e.y - ay) * dy) / q).coerceIn(0f, 1f)
                    val od = hypot((ax + t * dx - e.x).toDouble(), (ay + t * dy - e.y).toDouble())
                    if (od < naj) { naj = od; id = l.l.id }
                }
                ax = bx; ay = by
            }
        }
        id?.let { naLinie(it); return true }
        return false
    }
}
