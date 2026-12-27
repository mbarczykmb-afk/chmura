plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

android {
    namespace = "pl.katalogator.madera"
    compileSdk { version = release(37) { minorApiLevel = 1 } }
    defaultConfig {
        minSdk = 26
        targetSdk = 35
    }
    // Dwie osobne aplikacje ze wspólnym kodem: własny identyfikator, nazwa, ikona, dane, wersja i aktualizacje.
    flavorDimensions += "wyspa"
    productFlavors {
        create("madera") { dimension = "wyspa"; applicationId = "pl.katalogator.madera"; versionCode = 6; versionName = "0.3.0" }
        create("majorka") { dimension = "wyspa"; applicationId = "pl.katalogator.majorka"; versionCode = 1; versionName = "0.1.0" }
    }
    // Klucz podpisu nigdy nie trafia do repozytorium: MADERA_KLUCZ (plik .jks) i MADERA_HASLO w środowisku.
    val klucz = System.getenv("MADERA_KLUCZ")
    if (klucz != null) signingConfigs.create("wydanie") {
        storeFile = file(klucz); storePassword = System.getenv("MADERA_HASLO")
        keyAlias = "madera"; keyPassword = System.getenv("MADERA_HASLO")
    }
    buildTypes.getByName("release") {
        isMinifyEnabled = true; isShrinkResources = true
        proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        if (klucz != null) signingConfig = signingConfigs.getByName("wydanie")
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    buildFeatures { compose = true; buildConfig = true }
    testOptions.unitTests { isIncludeAndroidResources = true; all { it.maxHeapSize = "2g"; it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
        // oficjalne lustro Maven Central: główny serwer ogranicza liczbę pobrań (429) i testy ekranów nie ruszały
        it.systemProperty("robolectric.dependency.repo.id", "lustro"); it.systemProperty("robolectric.dependency.repo.url", "https://maven-central.storage-download.googleapis.com/maven2") } }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
        freeCompilerArgs.addAll("-opt-in=androidx.compose.foundation.ExperimentalFoundationApi", "-opt-in=androidx.compose.material3.ExperimentalMaterial3ExpressiveApi", "-opt-in=androidx.compose.material3.ExperimentalMaterial3Api")
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended:1.7.8")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.11.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("androidx.navigation:navigation-compose:2.10.2")
    implementation("androidx.core:core-ktx:1.20.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.12.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("io.coil-kt:coil-compose:2.7.0")
    implementation("com.materialkolor:material-kolor:5.0.1")
    implementation("org.osmdroid:osmdroid-android:6.1.20")
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    testImplementation("org.robolectric:robolectric:4.18.1")
    testImplementation("androidx.test.ext:junit:1.3.0")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.84.0")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.84.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
