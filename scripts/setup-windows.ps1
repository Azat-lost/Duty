#Requires -Version 5.1
<#
Duty development environment for Windows x64. Run from kit in PowerShell:
  & .\scripts\setup-windows.ps1
  & $env:DUTY_GRADLE -p .\android --no-daemon :app:assembleDebug
Repeat the setup command in every new PowerShell process. No permanent PATH
edits, privilege elevation, installation of services, SDK license copying or
automatic agreement. Preserve this cache between builds. Use a new -ToolRoot
for a clean build. Use only a trusted directory owned by the current user.
#>
[CmdletBinding()]
param(
    [string]$ToolRoot = (Join-Path $env:LOCALAPPDATA 'DutyBuild'),
    [string]$SdkRoot,
    [string]$JdkHome,
    [ValidateSet("35","36")][int]$CompileSdk = 35,
    [switch]$AndroidTermsAccepted,
    [switch]$PrivateSdk,
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -or
    -not [Environment]::Is64BitProcess) {
    throw 'Use 64-bit PowerShell on Windows x64.'
}
if ($ToolRoot -notmatch '^[A-Za-z]:[\\/]' -or $ToolRoot -match '[;&|%<>!^"]') {
    throw 'Use a simple absolute local path for -ToolRoot.'
}
$ToolRoot = [IO.Path]::GetFullPath($ToolRoot)
if ($ToolRoot -match '[^ -~]') {
    Write-Warning 'For Android tools prefer a short, ASCII-only -ToolRoot on a writable local drive.'
}
if ($PSVersionTable.PSVersion.Major -eq 5) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
}
Add-Type -AssemblyName System.IO.Compression.FileSystem

function New-DutyDirectory([string]$Path) {
    $dir = [IO.Directory]::CreateDirectory($Path)
    if (($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Choose a dedicated local folder, not a junction: $Path"
    }
}
function Get-DutyFile([string]$Url, [string]$FilePath) {
    if (-not $Url.StartsWith('https://')) { throw 'HTTPS required.' }
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            Invoke-WebRequest -Uri $Url -UseBasicParsing -MaximumRedirection 8 -TimeoutSec 1200 -OutFile $FilePath -ErrorAction Stop
            return
        } catch {
            if ($attempt -eq 3) { throw }
            Start-Sleep -Seconds (3 * $attempt)
        }
    }
}
function Confirm-DutyHash([string]$Path, [string]$Expected) {
    if (-not [IO.File]::Exists($Path) -or
        ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ne $Expected)) {
        throw "SHA-256 does not match for $Path. Do not run. Check the official release, then retry with a clean -ToolRoot."
    }
}
function Install-DutyArchive {
    param([string]$Url,[string]$Hash,[string]$Destination,[string]$Marker,[switch]$Adoptium)
    $fileName = [IO.Path]::GetFileName(([uri]$Url).AbsolutePath)
    $cached = Join-Path $cache $fileName
    $stamp = Join-Path $Destination '.duty-source.sha256'
    if (Test-Path -LiteralPath $Destination) {
        if ([IO.File]::Exists($stamp) -and [IO.File]::ReadAllText($stamp).Trim() -eq $Hash -and
            [IO.File]::Exists((Join-Path $Destination $Marker))) {
            Confirm-DutyHash $cached $Hash
            return
        }
        throw "Unrecognized tool folder $Destination. Leave it intact and retry with another -ToolRoot."
    }
    $stage = Join-Path $ToolRoot ('tmp-' + [Guid]::NewGuid().ToString('N'))
    New-DutyDirectory $stage
    try {
        if ($Adoptium) {
            # Check the publisher's sidecar as well as the pin in this script.
            $sidecar = Join-Path $stage 'upstream.sha256'
            Get-DutyFile ($Url + '.sha256.txt') $sidecar
            $publisher = ([IO.File]::ReadAllText($sidecar).Trim() -split '\s+')[0]
            if ($publisher -ne $Hash) { throw 'Temurin publisher digest did not match. Do not continue.' }
        }
        if (-not (Test-Path -LiteralPath $cached)) {
            Write-Host "Fetching $fileName"
            $part = Join-Path $stage 'payload.zip'
            Get-DutyFile $Url $part
            Confirm-DutyHash $part $Hash
            [IO.File]::Move($part,$cached)
        }
        Confirm-DutyHash $cached $Hash
        $unpacked = Join-Path $stage 'unpacked'
        $archive = [IO.Compression.ZipFile]::OpenRead($cached)
        try {
            foreach ($entry in $archive.Entries) {
                $name = $entry.FullName
                if ($name -match '(^[\\/]|:|(^|[\\/])\.\.([\\/]|$))' -or
                    ((([long]$entry.ExternalAttributes -shr 28) -band 15) -eq 10)) {
                    throw 'Unexpected archive entry. Do not continue.'
                }
            }
        } finally { $archive.Dispose() }
        [IO.Compression.ZipFile]::ExtractToDirectory($cached,$unpacked)
        $roots = @(Get-ChildItem -LiteralPath $unpacked -Force -Directory)
        if ($roots.Count -ne 1 -or -not [IO.File]::Exists((Join-Path $roots[0].FullName $Marker))) {
            throw "Unexpected archive layout for $fileName."
        }
        [IO.File]::WriteAllText((Join-Path $roots[0].FullName '.duty-source.sha256'),$Hash)
        New-DutyDirectory ([IO.Path]::GetDirectoryName($Destination))
        [IO.Directory]::Move($roots[0].FullName,$Destination)
    } finally {
        if ([IO.Directory]::Exists($stage)) { Remove-Item -LiteralPath $stage -Recurse -Force }
    }
}
function Test-DutyJdk([string]$Base) {
    if (-not $Base -or -not [IO.Path]::IsPathRooted($Base)) { return $false }
    foreach ($leaf in @('bin\java.exe','bin\javac.exe','bin\jar.exe','release')) {
        if (-not [IO.File]::Exists((Join-Path $Base $leaf))) { return $false }
    }
    $release = [IO.File]::ReadAllText((Join-Path $Base 'release'))
    return ($release -match '(?m)^JAVA_VERSION="(17|21)(\.|")' -and
            $release -match '(?m)^OS_ARCH="(amd64|x86_64|x64)"')
}
function Test-DutySdk([string]$Base) {
    if (-not $Base -or -not [IO.Path]::IsPathRooted($Base)) { return $false }
    foreach ($leaf in @("platforms\android-$CompileSdk\android.jar",
        'platform-tools\adb.exe','build-tools\35.0.0\aapt2.exe',
        'build-tools\35.0.0\apksigner.bat','build-tools\35.0.0\zipalign.exe')) {
        if (-not [IO.File]::Exists((Join-Path $Base $leaf))) { return $false }
    }
    return $true
}
$cache = Join-Path $ToolRoot 'archives'
New-DutyDirectory $ToolRoot
New-DutyDirectory $cache
$env:GRADLE_USER_HOME = Join-Path $ToolRoot 'gradle-user'
New-DutyDirectory $env:GRADLE_USER_HOME
$env:DUTY_TOOL_ROOT = $ToolRoot

# Trust only the local JDKs specified by the user or installed by Android Studio.
if ($JdkHome -and -not (Test-DutyJdk $JdkHome)) {
    throw 'Expected a complete, trusted x64 JDK 17 or 21 under -JdkHome.'
}
if (-not $JdkHome) {
    $studio = Join-Path $env:ProgramFiles 'Android\Android Studio\jbr'
    foreach ($item in @($env:JAVA_HOME,$studio)) {
        if (Test-DutyJdk $item) { $JdkHome = $item; break }
    }
}
if (-not $JdkHome) {
    # https://github.com/adoptium/temurin17-binaries/releases/tag/jdk-17.0.21.1+2
    # Pin cross-check: https://github.com/ScoopInstaller/Java/blob/master/bucket/temurin17-jdk.json
    $JdkHome = Join-Path $ToolRoot 'temurin-17.0.21.1-2'
    $jdkUrl = 'https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk_x64_windows_hotspot_17.0.21.1_2.zip'
    $jdkHash = 'eafba0944f777abdc74d5aad16049c9b5a1275b6ce99e2939ba9f7f3e6f08c87'
    Install-DutyArchive $jdkUrl $jdkHash $JdkHome 'bin\javac.exe' -Adoptium
    if (-not (Test-DutyJdk $JdkHome)) { throw 'Temurin JDK installation incomplete.' }
}
$env:JAVA_HOME = [IO.Path]::GetFullPath($JdkHome)
& (Join-Path $env:JAVA_HOME 'bin\javac.exe') -version
if ($LASTEXITCODE -ne 0) { throw 'javac failed.' }

# https://gradle.org/release-checksums/ (Gradle 8.13 binary-only)
$gradleHome = Join-Path $ToolRoot 'gradle-8.13'
$gradleUrl = 'https://services.gradle.org/distributions/gradle-8.13-bin.zip'
$gradleHash = '20f1b1176237254a6fc204d8434196fa11a4cfb387567519c61556e8710aed78'
Install-DutyArchive $gradleUrl $gradleHash $gradleHome 'bin\gradle.bat'
$env:DUTY_GRADLE = Join-Path $gradleHome 'bin\gradle.bat'
$env:Path = "$env:JAVA_HOME\bin;$gradleHome\bin;$env:Path"
& $env:DUTY_GRADLE --version
if ($LASTEXITCODE -ne 0) { throw 'Gradle --version failed.' }
if ($PrepareOnly) { Write-Host 'JDK and Gradle ready. Android SDK skipped by request.'; return }

# Do not install packages into a pre-existing shared SDK.
$privateSdkPath = Join-Path $ToolRoot 'sdk'
if ($PrivateSdk -and $SdkRoot) {throw 'Choose either PrivateSdk or SdkRoot.'}
if ($PrivateSdk -and (Test-DutySdk $privateSdkPath)) {$SdkRoot=$privateSdkPath}
if ($SdkRoot -and -not (Test-DutySdk $SdkRoot)) {
    throw "The specified SDK needs platforms;android-$CompileSdk, build-tools;35.0.0 and platform-tools. Omit -SdkRoot to use a separate SDK."
}
if (-not $SdkRoot -and -not $PrivateSdk) {
    $studioSdk = Join-Path $env:LOCALAPPDATA 'Android\Sdk'
    foreach ($item in @($privateSdkPath,$env:ANDROID_HOME,$env:ANDROID_SDK_ROOT,$studioSdk)) {
        if (Test-DutySdk $item) { $SdkRoot = $item; break }
    }
}
if (-not $SdkRoot) {
    if (-not $AndroidTermsAccepted) {
        throw 'Android SDK needed. Review https://developer.android.com/studio#command-tools and rerun with -AndroidTermsAccepted ONLY if you accept, or provide a complete -SdkRoot. No terms were accepted by this script.'
    }
    $SdkRoot = $privateSdkPath
    New-DutyDirectory $SdkRoot
    $env:ANDROID_HOME = $SdkRoot
    $env:ANDROID_SDK_ROOT = $SdkRoot
    # https://developer.android.com/studio/ (Windows command-line tools build 15859902)
    $cliHome = Join-Path $SdkRoot 'cmdline-tools\latest'
    $cliUrl = 'https://dl.google.com/android/repository/commandlinetools-win-15859902_latest.zip'
    $cliHash = '90ae805d20434428bffcb699c290860f19bb5f66a67e6b330067e3de801fb04a'
    Install-DutyArchive $cliUrl $cliHash $cliHome 'bin\sdkmanager.bat'
    $sdkManager = Join-Path $cliHome 'bin\sdkmanager.bat'
    Write-Host 'sdkmanager may display Google license terms. Only the user may answer.'
    & $sdkManager "--sdk_root=$SdkRoot" --install 'platform-tools' "platforms;android-$CompileSdk" 'build-tools;35.0.0'
    if ($LASTEXITCODE -ne 0 -or -not (Test-DutySdk $SdkRoot)) {
        throw "SDK incomplete. Review the sdkmanager output and rerun interactively for pending terms. SDK: $SdkRoot"
    }
}
$env:ANDROID_HOME = [IO.Path]::GetFullPath($SdkRoot)
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:Path = "$env:ANDROID_HOME\platform-tools;$env:ANDROID_HOME\build-tools\35.0.0;$env:ANDROID_HOME\cmdline-tools\latest\bin;$env:ANDROID_HOME\emulator;$env:Path"
& (Join-Path $env:ANDROID_HOME 'platform-tools\adb.exe') version
if ($LASTEXITCODE -ne 0) { throw 'adb version failed.' }
Write-Host "SDK ready: $env:ANDROID_HOME"
Write-Host 'Build from kit in this same PowerShell process: & $env:DUTY_GRADLE -p .\android --no-daemon :app:assembleDebug'
