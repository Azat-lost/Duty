#!/usr/bin/env bash
set -euo pipefail
export JAVA_HOME="$JAVA_HOME_17_X64"
export PATH="$JAVA_HOME/bin:$ANDROID_HOME/platform-tools:$PATH"
export GRADLE_USER_HOME="$RUNNER_TEMP/duty-gradle"
bt="$ANDROID_HOME/build-tools/35.0.0"
test -x "$bt/apksigner"
test -f "$ANDROID_HOME/platforms/android-36/android.jar"
curl --proto '=https' --proto-redir '=https' -fsSL --retry 2 -o "$RUNNER_TEMP/gradle.zip" https://services.gradle.org/distributions/gradle-8.13-bin.zip
echo "20f1b1176237254a6fc204d8434196fa11a4cfb387567519c61556e8710aed78  $RUNNER_TEMP/gradle.zip" | sha256sum -c -
unzip -q "$RUNNER_TEMP/gradle.zip" -d "$RUNNER_TEMP"
gradle="$RUNNER_TEMP/gradle-8.13/bin/gradle"
opts=(-p android --no-daemon --max-workers=2 --console=plain -PdutyCompileSdk=36 -Pkotlin.compiler.execution.strategy=in-process)
"$gradle" "${opts[@]}" :app:assembleDebug :app:assembleDebugAndroidTest :app:lintDebug --write-locks --write-verification-metadata sha256
"$gradle" "${opts[@]}" --offline :app:assembleDebug :app:assembleDebugAndroidTest
out=dist/android
mkdir -p "$out/test" "$out/verification"
cp android/app/build/outputs/apk/debug/app-debug.apk "$out/Duty-0.1-debug.apk"
cp android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk "$out/test/Duty-tests.apk"
cp android/gradle/verification-metadata.xml "$out/verification/"
cp android/app/gradle.lockfile "$out/verification/"
cp android/app/build/reports/lint-results-debug.txt "$out/verification/"
cd "$out"
for file in Duty-0.1-debug.apk test/Duty-tests.apk; do
  "$bt/apksigner" verify --verbose --print-certs "$file" | tee "verification/$(basename "$file").sign"
done
"$bt/aapt2" dump badging Duty-0.1-debug.apk > verification/badging.txt
grep -F "package: name='dev.duty.local'" verification/badging.txt
"$bt/aapt2" dump permissions Duty-0.1-debug.apk | tee verification/permissions.txt
if grep -Eq 'uses-permission' verification/permissions.txt; then echo 'Unexpected permissions'; exit 1; fi
unzip -Z1 Duty-0.1-debug.apk | grep -E '^lib/.+\.so$' | tee verification/native.txt
grep -Fx lib/arm64-v8a/liblitertlm_jni.so verification/native.txt
echo "$GITHUB_SHA" > verification/source.txt
sha256sum Duty-0.1-debug.apk test/Duty-tests.apk | tee SHA256SUMS.txt
echo 'Debug build only. Weights and inference require independent Android testing.' >> "$GITHUB_STEP_SUMMARY"
