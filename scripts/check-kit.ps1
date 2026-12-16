# Verify the original extracted kit once, before making any local edits.
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$base=Split-Path -Parent $PSScriptRoot
$list=Join-Path $base 'SHA256SUMS.txt'
$seen=@{}
foreach ($line in (Get-Content -LiteralPath $list -Encoding UTF8)) {
    if (-not ($line -cmatch '^([a-f0-9]{64})  ([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*)$')) {throw 'Malformed inventory'}
    $expected=$Matches[1]
    $leaf=$Matches[2]
    if ($seen.ContainsKey($leaf)) {throw "Duplicate path $leaf"}
    $seen[$leaf]=$true
    $path=$base
    foreach ($part in $leaf.Split('/')) {
        if ($part -in @('.','..') -or $part.EndsWith('.')) {throw 'Unexpected path'}
        $path=Join-Path $path $part
        if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Link: $leaf"}
    }
    if (-not [IO.File]::Exists($path) -or (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $expected) {
        throw "Cannot verify $leaf"
    }
}
if ($seen.Count -eq 0) {throw 'Empty inventory'}
$sourceItems = Get-ChildItem -LiteralPath $base -Force | Where-Object { $_.Name -ne '.git' }
foreach ($item in @($sourceItems) + @($sourceItems | Where-Object { $_.PSIsContainer } | ForEach-Object { Get-ChildItem -LiteralPath $_.FullName -Force -Recurse })) {
    $name=$item.FullName.Substring($base.Length+1).Replace('\','/')
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {throw "Link: $name"}
    if (-not $item.PSIsContainer -and $name -ne 'SHA256SUMS.txt' -and -not $seen.ContainsKey($name)) {
        throw "Unexpected file $name. Verify the original kit in a clean folder."
    }
}
Write-Host "PASS inventory checked: $($seen.Count) files. This checks consistency, not publisher identity."
