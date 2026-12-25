plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "org.zphone.android"
    compileSdk = 35

    val customOpusAar = file("libs/linphone-sdk-android-opus161.aar")
    val useOpus161 = (project.findProperty("useOpus161")?.toString() == "true") || customOpusAar.exists()
    val callLimitSec = (project.findProperty("callLimitSec")?.toString()?.toIntOrNull())
        ?: if (useOpus161) 45 else 0
    val licensePublicKeyB64 = (project.findProperty("licensePubKey")?.toString())
        ?: "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEelCfnBnLsUnG0Wy+MqRT0dFvuALM1Kj2uwttaQn4z31wRsw560yeHSP4Z9Bln726bd48jw66BXOOlteYkWFjAA=="

    defaultConfig {
        applicationId = "org.zphone.android"
        minSdk = 26
        targetSdk = 35
        versionCode = 1234
        versionName = "1.2.34"

        buildConfigField("String", "BUILD_DATE", "\"25.12.2026\"")
        buildConfigField("String", "APP_AUTHOR", "\"Halt\"")
        buildConfigField("boolean", "OPUS_DRED_SUPPORTED", if (useOpus161) "true" else "false")
        buildConfigField(
            "String",
            "OPUS_BUILD_INFO",
            if (useOpus161) "\"libopus 1.6.1 (DRED)\"" else "\"Стандартный (linphone-sdk 5.3.60)\""
        )
        buildConfigField("int", "CALL_LIMIT_SEC", callLimitSec.toString())
        buildConfigField("String", "LICENSE_PUBLIC_KEY_B64", "\"$licensePublicKeyB64\"")

        ndk {
            if (useOpus161) {
                abiFilters += listOf("arm64-v8a")
            } else {
                abiFilters += listOf("arm64-v8a", "armeabi-v7a")
            }
        }
    }

    val releaseKeystorePath = System.getenv("ZPHONE_KEYSTORE_PATH") ?: "zphone-release.jks"
    val releaseKeystoreFile = file(releaseKeystorePath)
    val releaseStorePass = System.getenv("ZPHONE_KEYSTORE_PASS")
    val releaseKeyAlias = System.getenv("ZPHONE_KEY_ALIAS")
    val releaseKeyPass = System.getenv("ZPHONE_KEY_PASS")
    val hasReleaseSigning = releaseKeystoreFile.exists() &&
        !releaseStorePass.isNullOrBlank() &&
        !releaseKeyAlias.isNullOrBlank() &&
        !releaseKeyPass.isNullOrBlank()

    signingConfigs {
        if (hasReleaseSigning) {
            create("zphone") {
                storeFile = releaseKeystoreFile
                storePassword = releaseStorePass
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPass
            }
        }
    }

    buildTypes {
        debug {
            if (hasReleaseSigning) {
                signingConfig = signingConfigs.getByName("zphone")
            }
        }
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            if (hasReleaseSigning) {
                signingConfig = signingConfigs.getByName("zphone")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}

dependencies {
    val customOpusAar = file("libs/linphone-sdk-android-opus161.aar")
    if (customOpusAar.exists()) {
        implementation(files(customOpusAar))
    } else {
        implementation("org.linphone:linphone-sdk-android:5.3.60")
    }

    implementation(platform("androidx.compose:compose-bom:2024.10.01"))
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
}
