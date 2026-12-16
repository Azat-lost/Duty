# In the same PowerShell session, run setup-windows.ps1 first.
[CmdletBinding()]
param(
    [ValidateSet("35","36")][int]$CompileSdk = 35,
    [switch]$Offline,
    [switch]$PinDependencies
)
$ErrorActionPreference='Stop'
$base=Split-Path $PSScriptRoot -Parent
$project=Join-Path $base 'android'
if (-not $env:DUTY_GRADLE -or -not $env:ANDROID_HOME) {throw 'Run scripts/setup-windows.ps1 first.'}
if ($PinDependencies -and (Test-Path -LiteralPath (Join-Path $project 'gradle\verification-metadata.xml'))) {throw 'Review existing pins separately. Refusing automatic rebaseline.'}
if ($PinDependencies -and $Offline) {throw 'Use one mode at a time.'}
$logdir=Join-Path $base ('run\build-'+[Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($logdir)
$bt=Join-Path $env:ANDROID_HOME 'build-tools\35.0.0'
$flags=@('-p',$project,'--no-daemon','--console=plain',"-PdutyCompileSdk=$CompileSdk",'--stacktrace')
if ($Offline) {$flags+='--offline'}
if ($PinDependencies) {$flags+=@('--write-locks','--write-verification-metadata','sha256')}
$tasks=@(':app:assembleDebug',':app:assembleDebugAndroidTest',':app:lintDebug')
Write-Host "Build evidence $logdir"
& $env:DUTY_GRADLE @flags @tasks | Tee-Object -FilePath (Join-Path $logdir 'gradle.txt')
if ($LASTEXITCODE -ne 0) {throw 'Fix the underlying Gradle or lint failure, then rerun.'}
$apk=Join-Path $project 'app\build\outputs\apk\debug\app-debug.apk'
$probe=Join-Path $project 'app\build\outputs\apk\androidTest\debug\app-debug-androidTest.apk'
foreach ($item in @($apk,$probe)) {
    if (-not (Test-Path -LiteralPath $item -PathType Leaf)) {throw "Missing APK $item"}
    & (Join-Path $bt 'apksigner.bat') verify --verbose --print-certs $item | Tee-Object -FilePath (Join-Path $logdir ([IO.Path]::GetFileName($item)+'.signature.txt'))
    if ($LASTEXITCODE -ne 0) {throw 'APK signature verification failed.'}
    Get-FileHash -LiteralPath $item -Algorithm SHA256 | Format-List | Out-File -Encoding utf8 (Join-Path $logdir ([IO.Path]::GetFileName($item)+'.sha256.txt'))
}
$report=& (Join-Path $bt 'aapt2.exe') dump badging $apk
if ($LASTEXITCODE -ne 0) {throw 'aapt2 could not read APK.'}
$report | Out-File -Encoding utf8 (Join-Path $logdir 'apk.txt')
if (-not ($report -match "package: name='dev.duty.local'")) {throw 'Package name mismatch.'}
if ($report -match "android.permission.(INTERNET|ACCESS_NETWORK_STATE|READ_CONTACTS|READ_SMS|RECORD_AUDIO|CAMERA|MANAGE_EXTERNAL_STORAGE|READ_CALL_LOG)") {throw 'Unexpected permissions, inspect final manifest.'}
if (-not ($report -match "arm64-v8a")) {throw 'Missing native ARM64 support. Inspect APK.'}
Write-Host "Signed debug APK: $apk"
Write-Host "Separate test probe: $probe"
Write-Host 'A build alone does not establish offline inference.'
# Preserve a signed candidate even when an Android test target is not available.
$dest=Join-Path $base ('dist\built-'+[Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($dest)
$copy=Join-Path $dest 'Duty-0.1-debug.apk'
[IO.File]::Copy($apk,$copy,$false)
$sum=(Get-FileHash -LiteralPath $copy -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash -ne $sum) {throw 'APK copy checksum mismatch.'}
[IO.File]::WriteAllText(($copy+'.sha256'),$sum+'  Duty-0.1-debug.apk'+[Environment]::NewLine)
[IO.File]::WriteAllText((Join-Path $dest 'STATUS.txt'),'Build only. Check matching device evidence separately.')
Write-Host "Build-only candidate: $copy"
