plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.djmixer.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.djmixer.app"
        minSdk = 26
        targetSdk = 35
        val run = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionCode = run
        versionName = "1.0.$run"
        ndk { abiFilters += listOf("arm64-v8a") }       // S24 Ultra and every modern phone
    }

    // A permanent key from GitHub Secrets (if set up) lets each update install over the old app.
    val ks = System.getenv("DJMIXER_KEYSTORE")
    signingConfigs {
        if (ks != null && file(ks).exists()) {
            create("djmixer") {
                storeFile = file(ks)
                storePassword = System.getenv("DJMIXER_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("DJMIXER_KEY_ALIAS") ?: "djmixer"
                keyPassword = System.getenv("DJMIXER_KEYSTORE_PASSWORD")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.findByName("djmixer") ?: signingConfigs.getByName("debug")
        }
    }
    packaging {
        // keep libqjs.so (the QuickJS program yt-dlp runs) extracted, so it can be executed
        jniLibs { useLegacyPackaging = true }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        pip {
            install("numpy")
            install("flask")
            install("yt-dlp")
            install("yt-dlp-ejs")
            install("certifi")
        }
        pyc { src = false }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.12.1")
}
