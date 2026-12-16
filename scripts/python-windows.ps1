# Optional local CPython for Windows x64 if the machine has no Python 3.10+.
# Source: https://www.python.org/downloads/release/python-31411/
[CmdletBinding()]
param([string]$ToolRoot=(Join-Path $env:LOCALAPPDATA 'DutyBuild'))
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
if ($env:OS -ne 'Windows_NT' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {throw 'Use Windows x64.'}
if ($ToolRoot -notmatch '^[A-Za-z]:[\\/]' -or $ToolRoot -match '[;&|%<>!^"]'){throw 'Use a simple local path.'}
$root=[IO.Directory]::CreateDirectory($ToolRoot)
if ($root.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Unexpected link.'}
$target=Join-Path $root.FullName 'python-3.14.11-x64'
$file=Join-Path $root.FullName 'python-3.14.11-embed-amd64.zip'
$sha='52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
if (-not [IO.File]::Exists($file)) {
    $temp=Join-Path $root.FullName ([Guid]::NewGuid().ToString('N')+'.part')
    Invoke-WebRequest -UseBasicParsing -Uri 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' -OutFile $temp
    if ((Get-FileHash -LiteralPath $temp -Algorithm SHA256).Hash -ne $sha) {throw 'Python download hash mismatch.'}
    [IO.File]::Move($temp,$file)
}
if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $sha) {throw 'Python cached hash mismatch.'}
Add-Type -AssemblyName System.IO.Compression.FileSystem
if (-not (Test-Path -LiteralPath $target)) {
    $stage=Join-Path $root.FullName ([Guid]::NewGuid().ToString('N'))
    [IO.Compression.ZipFile]::ExtractToDirectory($file,$stage)
    [IO.Directory]::Move($stage,$target)
}
$env:DUTY_PYTHON=Join-Path $target python.exe
& $env:DUTY_PYTHON -I -c 'import ssl,sqlite3,ctypes,xml.etree.ElementTree,sys;print(sys.version)'
if ($LASTEXITCODE -ne 0) {throw 'Cannot start private Python.'}
