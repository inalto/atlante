plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "app.atlante"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.atlante.anatomia"
        minSdk = 26
        targetSdk = 35
        versionCode = 5
        versionName = "0.4.1"

        // Le librerie native sono prodotte da `cargo ndk` in src/main/jniLibs.
        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    buildTypes {
        release {
            // Il codice Kotlin e' minimo; la parte pesante e' nativa.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // Firma: configurare una signingConfig propria prima di distribuire.
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }

    packaging {
        jniLibs {
            // Librerie non compresse e allineate a 16 KB nell'APK (richiesto per
            // i dispositivi con pagine da 16 KB; AGP 8.5.1+ allinea le .so non
            // compresse a 16 KB). Tenere false.
            useLegacyPackaging = false
        }
    }

    // NON abilitare "prefab": il glue C++ di GameActivity lo fornisce il crate
    // android-activity (vedi il suo README). Qui servono solo le classi Java.
    buildFeatures {
        prefab = false
    }
}

dependencies {
    // Versione richiesta da android-activity 0.6.1 (verificata nel suo README).
    implementation("androidx.games:games-activity:4.4.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.core:core-ktx:1.15.0")
}
