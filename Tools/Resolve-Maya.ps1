# Resolve the host independently of any other installed Maya version.
param(
    [Parameter(Mandatory=$true)][ValidateSet("2022","2025")][string]$MayaVersion,
    [string]$Maya
)
$ErrorActionPreference = "Stop"
if (-not $Maya) {
    $location = [Environment]::GetEnvironmentVariable("MAYA_LOCATION_$MayaVersion")
    if (-not $location -and $MayaVersion -eq "2022") { $location = $env:MAYA_LOCATION }
    if (-not $location) { $location = "$env:ProgramFiles/Autodesk/Maya$MayaVersion" }
    $Maya = Join-Path $location "bin/maya.exe"
}
(Resolve-Path -LiteralPath $Maya).Path
