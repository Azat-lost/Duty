# Invoke from a copy of the kit with a trusted PowerShell x64 process.
[CmdletBinding()]
param(
    [switch]$AndroidTermsAccepted,
    [switch]$PrivateSdk,
    [switch]$OnlyBuild,
    [switch]$WithFreshAvd,
    [switch]$InstallImageInPrivateSdk,
    [string]$ToolRoot=(Join-Path $env:LOCALAPPDATA 'DutyBuild'),
    [string]$SdkRoot,
    [string]$JdkHome,
    [string]$PythonPath,
    [ValidateSet("35","36")][int]$CompileSdk=35
)
$ErrorActionPreference='Stop'
$base=Split-Path $PSScriptRoot -Parent
if ($OnlyBuild -and $WithFreshAvd) {throw 'Choose either OnlyBuild or WithFreshAvd.'}
function Invoke-DutyPython {
    param([string[]]$Arguments)
    & $env:DUTY_PYTHON -B -I @Arguments
    if ($LASTEXITCODE -ne 0) {throw "Stopped at $($Arguments[0]) with code $LASTEXITCODE. Inspect the logged reason."}
}
Push-Location -LiteralPath $base
try {
    if (-not $PythonPath) {
        $installed=Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($installed -and $installed.Source -notmatch '\\WindowsApps\\') {
            & $installed.Source -I -c 'import sys;sys.exit(0 if sys.version_info>=(3,10) else 1)'
            if ($LASTEXITCODE -eq 0) {$PythonPath=$installed.Source}
        }
    }
    if ($PythonPath) {$env:DUTY_PYTHON=$PythonPath}
    else { & .\scripts\python-windows.ps1 -ToolRoot $ToolRoot }
    $opts=@{ToolRoot=$ToolRoot;CompileSdk=$CompileSdk}
    if ($SdkRoot) {$opts.SdkRoot=$SdkRoot}
    if ($PrivateSdk) {$opts.PrivateSdk=$true}
    if ($JdkHome) {$opts.JdkHome=$JdkHome}
    if ($AndroidTermsAccepted) {$opts.AndroidTermsAccepted=$true}
    & .\scripts\setup-windows.ps1 @opts
    Invoke-DutyPython -Arguments @('tests/check.py')
    $pin=-not (Test-Path -LiteralPath '.\android\gradle\verification-metadata.xml')
    & .\scripts\build-windows.ps1 -CompileSdk $CompileSdk -PinDependencies:$pin
    & .\scripts\build-windows.ps1 -CompileSdk $CompileSdk -Offline
    if ($OnlyBuild) {return}
    Invoke-DutyPython -Arguments @('scripts/fetch_model.py')
    Invoke-DutyPython -Arguments @('scripts/fetch_model.py','--verify-only')
    if ($WithFreshAvd) {
        $params=@('scripts/avd.py','--apk','android/app/build/outputs/apk/debug/app-debug.apk')
        if ($InstallImageInPrivateSdk) {$params+='--install-in-private-sdk'}
        $lines=Invoke-DutyPython -Arguments $params | Tee-Object -FilePath (Join-Path $env:DUTY_TOOL_ROOT ('avd-'+[Guid]::NewGuid().ToString('N')+'.log')) | ForEach-Object {Write-Host $_; $_}
        $match=@($lines | Where-Object {$_ -match '^DUTY_SERIAL=emulator-[0-9]+$'})
        if ($match.Count -ne 1) {throw 'No single new emulator was confirmed.'}
        $serial=$match[0].Substring('DUTY_SERIAL='.Length)
        Invoke-DutyPython -Arguments @('scripts/trial.py','--serial',$serial,'--synthetic-only')
    }
} finally {Pop-Location}
