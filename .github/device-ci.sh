#!/usr/bin/env bash
set -euo pipefail
test "$GITHUB_ACTIONS" = true
test "$RUNNER_OS" = Linux
test "$GITHUB_REPOSITORY" = Azat-lost/Duty
(
  cd incoming
  sha256sum -c SHA256.txt
  unzip -q Duty-checks.zip
  sha256sum -c SHA256SUMS.txt
  test "$(cat verification/source.txt)" = 2dbbabc2834c5a67560c38fe9614a5747870c85f
  for f in Duty-0.1-debug.apk test/Duty-tests.apk; do
    "$ANDROID_HOME/build-tools/35.0.0/apksigner" verify "$f"
  done
)
apk=android/app/build/outputs/apk/debug/app-debug.apk
probe=android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
install -D -m 600 incoming/Duty-0.1-debug.apk "$apk"
install -D -m 600 incoming/test/Duty-tests.apk "$probe"
python3 -I scripts/avd.py --apk "$apk" --inspect-only
export ANDROID_AVD_HOME="$RUNNER_TEMP/DutyAVD"
if [ -w /mnt ] && [ "$(df -Pk /mnt | tail -1 | awk '{print $4}')" -gt 8500000 ]; then
  ANDROID_AVD_HOME=$(mktemp -d /mnt/avd-XXXXXXXX)
else
  mkdir "$ANDROID_AVD_HOME"
fi
name="Duty35_$(openssl rand -hex 5)"
avdmanager create avd -n "$name" -k 'system-images;android-35;google_apis;x86_64' -d pixel_6 </dev/null
cfg="$ANDROID_AVD_HOME/$name.avd/config.ini"
sed -i -E '/^(disk.dataPartition.size|hw.ramSize|hw.lcd.width|hw.lcd.height|hw.lcd.density)[ =]/d' "$cfg"
printf '\ndisk.dataPartition.size=8G\nhw.ramSize=5120\nhw.lcd.width=720\nhw.lcd.height=1440\nhw.lcd.density=300\n' >> "$cfg"
adb start-server
"$ANDROID_HOME/emulator/emulator" -avd "$name" -port 5554 -accel on -cores 2 -memory 5120 -no-window -no-metrics -no-audio -no-boot-anim -no-snapshot -gpu swiftshader -camera-back none -camera-front none > "$RUNNER_TEMP/guest.log" 2>&1 &
pid=$!
serial=emulator-5554
a() { adb -s "$serial" "$@"; }
finish() {
  set +e
  tail -5 "$RUNNER_TEMP/weights.log"
  tail -15 "$RUNNER_TEMP/guest.log"
  if kill -0 "$pid" 2>/dev/null; then
    a shell df -h /data
    a shell cat /proc/meminfo | head -6
    a logcat -d -s DutyLocal AndroidRuntime libc LiteRT-LM | tail -12
    a logcat -d -v brief | grep -iE 'litert|xnnpack|tflite|flatbuffer|tensor|tokenizer|mediapipe|gemma|dutyLocal|delegate|failed to create engine|llm_engine|inference|cannot allocate' | tail -90
    a shell dumpsys connectivity | grep -i 'active default network'
    a shell dumpsys window | grep 'mCurrentFocus' | head -2
    a shell uiautomator dump /data/local/tmp/duty-final.xml >/dev/null
    a exec-out cat /data/local/tmp/duty-final.xml | python3 -c 'import sys,xml.etree.ElementTree as E; print([(v.get("content-desc"),v.get("text","")[:300]) for v in E.fromstring(sys.stdin.buffer.read()).iter("node") if v.get("package")=="dev.duty.local"])'
    a emu kill
  fi
  find run -name russian.txt -exec cat {} \; 2>/dev/null
  find run -name summary.json -exec cat {} \; 2>/dev/null
  return 0
}
trap 'echo "CI command failed at line $LINENO" >&2' ERR
trap finish EXIT
for i in {1..120}; do
  kill -0 "$pid"
  if [ "$(a shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]; then break; fi
  sleep 3
done
test "$(a shell getprop sys.boot_completed | tr -d '\r')" = 1
echo "Expected AVD: $name"
a emu avd name | tee "$RUNNER_TEMP/identity"
tr -d '\r' < "$RUNNER_TEMP/identity" | grep -Fx "$name"
for i in {1..30}; do
  if a shell dumpsys window | grep 'mCurrentFocus' | grep -Eqi 'launcher|nexuslauncher'; then break; fi
  a shell wm dismiss-keyguard || true
  sleep 2
done
a shell dumpsys window | grep mCurrentFocus || true
a shell getprop ro.build.version.sdk
a shell df -h /data
a shell wm dismiss-keyguard
a shell input keyevent 82
a shell settings put global window_animation_scale 0
a shell settings put global transition_animation_scale 0
a shell settings put global animator_duration_scale 0
a shell settings put system screen_off_timeout 1500000
a shell cmd connectivity airplane-mode enable
a shell svc wifi disable
a shell svc data disable
a install -t "$apk"
a shell am start -W -n dev.duty.local/.MainActivity
for i in {1..15}; do
  sleep 3
  a shell uiautomator dump /data/local/tmp/start.xml || continue
  a exec-out cat /data/local/tmp/start.xml > "$RUNNER_TEMP/start.xml" || continue
  if grep -q duty_import "$RUNNER_TEMP/start.xml"; then break; fi
done
grep -q 'duty_import' "$RUNNER_TEMP/start.xml"
echo 'PASS native model picker shown on clean Android'
a shell am force-stop dev.duty.local
for i in {1..80}; do
  test ! -f models/gemma-4-E2B-it.litertlm || break
  if grep -q '^STOP' "$RUNNER_TEMP/weights.log"; then break; fi
  if (( i % 6 == 1 )); then tail -1 "$RUNNER_TEMP/weights.log"; fi
  sleep 5
done
python3 -I scripts/fetch_model.py --verify-only
a shell dumpsys connectivity | grep -i 'active default network' || true
if ! timeout 620 python3 -u -B -I scripts/trial.py --serial "$serial" --synthetic-only --update-duty; then
  a logcat -d -v brief | grep -iE 'litert|xnnpack|tflite|flatbuffer|tensor|tokenizer|mediapipe|gemma|dutyLocal|delegate|failed to create engine|llm_engine|inference|cannot allocate' | tail -90 || true
  app_pid="$(a shell pidof dev.duty.local | tr -d '\r')" || true
  if [[ "$app_pid" =~ ^[0-9]+$ ]]; then a logcat --pid="$app_pid" -d -v brief | tail -70; fi
  echo "Strict trial incomplete. Independent Russian diagnostic follows if model was transferred."
  if a shell run-as dev.duty.local ls files/model.litertlm; then
    timeout 300 adb -s "$serial" shell am instrument -w -e synthetic yes dev.duty.local.test/dev.duty.local.RussianProbe || true
  fi
  exit 1
fi
