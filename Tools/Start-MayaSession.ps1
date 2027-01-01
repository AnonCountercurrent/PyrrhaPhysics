# Keep the caller's environment intact when switching between installed hosts.
param(
    [Parameter(Mandatory=$true)][string]$Maya,
    [Parameter(Mandatory=$true)][string]$Arguments,
    [Parameter(Mandatory=$true)][hashtable]$Variables,
    [switch]$Hidden
)
$ErrorActionPreference = "Stop"
# Preserve the difference between an absent variable and an empty string.
function Set-MayaProcessVariable($Name, $Value) {
    if ($null -eq $Value) { $Value = [NullString]::Value }
    [Environment]::SetEnvironmentVariable($Name,$Value,"Process")
}
$saved = @{}
try {
    foreach ($k in $Variables.Keys) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k,"Process")
        Set-MayaProcessVariable $k $Variables[$k]
    }
    $style = if ($Hidden) { "Hidden" } else { "Normal" }
    Start-Process -FilePath $Maya -ArgumentList $Arguments -WindowStyle $style -PassThru
} finally {
    foreach ($k in $saved.Keys) { Set-MayaProcessVariable $k $saved[$k] }
}
