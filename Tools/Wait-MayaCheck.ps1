# Called only for a dedicated hidden test child with a fresh session directory.
param(
    [Parameter(Mandatory=$true)][System.Diagnostics.Process]$Child,
    [Parameter(Mandatory=$true)][string]$Report,
    [int]$TimeoutSeconds = 150
)
$ErrorActionPreference = "Stop"
$timer = [Diagnostics.Stopwatch]::StartNew()
while (-not $Child.WaitForExit(500)) {
    if ($timer.Elapsed.TotalSeconds -ge $TimeoutSeconds) {
        throw "Maya check timed out. Inspect the isolated process and $Report."
    }
    if (-not (Test-Path -LiteralPath $Report -PathType Leaf)) { continue }

    # Even a stock Maya 2025 can linger after closing its window. Allow
    # normal shutdown first. Never act on another session or a live window.
    if ($Child.WaitForExit(20000)) { break }
    $Child.Refresh()
    if ($Child.MainWindowHandle -ne [IntPtr]::Zero) { continue }
    $result = Get-Content -LiteralPath $Report -Raw -Encoding utf8 | ConvertFrom-Json
    if ($result.pid -ne $Child.Id -or $Child.ProcessName -ne "maya") {
        throw "Unexpected test process for $Report."
    }
    if (-not $Child.HasExited) {
        Write-Warning "Maya completed the check and closed its window but did not exit. Ending test process $($Child.Id)."
        $Child.Kill()
        if (-not $Child.WaitForExit(5000)) { throw "Maya check process did not stop." }
    }
}
if (-not (Test-Path -LiteralPath $Report -PathType Leaf)) { throw "Missing test report: $Report" }
$result = Get-Content -LiteralPath $Report -Raw -Encoding utf8 | ConvertFrom-Json
if ($result.pid -ne $Child.Id) { throw "Mismatched test report: $Report" }
if (-not $result.ok) { throw $result.detail }
$result
