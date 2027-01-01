# Sync Python and MEL without rebuilding or replacing a loaded .mll.
[CmdletBinding()]
param([ValidateSet('2022','2025')][string[]]$MayaVersion = @('2022','2025'))

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
foreach ($year in $MayaVersion) {
    $build = Join-Path $root "build/maya$year"
    if (-not (Test-Path -LiteralPath "$build/cmake_install.cmake")) {
        throw "Run cmake --preset maya$year first."
    }
    & cmake --install $build --config Release --component MayaScripts --prefix "$root/build/stage/$year"
    if ($LASTEXITCODE -ne 0) { throw "Cannot install Maya $year scripts." }
}
