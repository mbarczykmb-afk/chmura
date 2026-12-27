plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

android {
    namespace = "pl.katalogator.madera"
    compileSdk = 35
    defaultConfig {
        applicationId = "pl.katalogator.madera"
        minSdk = 26
        targetSdk = 35
        versionCode = 5
        versionName = "0.2.2"
    }
    // Klucz podpisu nigdy nie trafia do repozytorium: MADERA_KLUCZ (plik .jks) i MADERA_HASLO w środowisku.
    val klucz = System.getenv("MADERA_KLUCZ")
    if (klucz != null) signingConfigs.create("wydanie") {
        storeFile = file(klucz); storePassword = System.getenv("MADERA_HASLO")
        keyAlias = "madera"; keyPassword = System.getenv("MADERA_HASLO")
    }
    buildTypes.getByName("release") {
        isMinifyEnabled = false
        if (klucz != null) signingConfig = signingConfigs.getByName("wydanie")
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17"; freeCompilerArgs += "-opt-in=androidx.compose.foundation.ExperimentalFoundationApi" }
    buildFeatures { compose = true; buildConfig = true }
    testOptions.unitTests { isIncludeAndroidResources = true; all { it.maxHeapSize = "2g"; it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
        // oficjalne lustro Maven Central: główny serwer ogranicza liczbę pobrań (429) i testy ekranów nie ruszały
        it.systemProperty("robolectric.dependency.repo.id", "lustro"); it.systemProperty("robolectric.dependency.repo.url", "https://maven-central.storage-download.googleapis.com/maven2") } }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.navigation:navigation-compose:2.8.5")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("io.coil-kt:coil-compose:2.7.0")
    implementation("org.osmdroid:osmdroid-android:6.1.20")
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.test.ext:junit:1.2.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.36.0")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.36.0")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
