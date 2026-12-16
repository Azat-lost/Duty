plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "dev.duty.local"
    compileSdk = providers.gradleProperty("dutyCompileSdk").orElse("35").get().toInt()
    defaultConfig {
        applicationId = "dev.duty.local"
        testApplicationId = "dev.duty.local.test"
        testInstrumentationRunner = "dev.duty.local.RussianProbe"
        minSdk = 31
        targetSdk = 35
        versionCode = 1
        versionName = "0.1"
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging {
        resources.excludes += setOf("META-INF/INDEX.LIST", "META-INF/DEPENDENCIES")
    }
}
kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}
dependencies {
    implementation("com.google.ai.edge.litertlm:litertlm-android:0.16.1")
}
dependencyLocking { lockAllConfigurations() }
