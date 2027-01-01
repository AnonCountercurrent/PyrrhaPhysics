# Preview one or two verified mesh deliveries in a separate stock Maya session.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Project,
    [Parameter(Mandatory=$true)][string]$Package,
    [string]$Compare,
    [int]$Frame,
    [string]$Maya,
    [switch]$Check,
    [ValidateSet("2022","2025")][string]$MayaVersion = "2022"
)
$ErrorActionPreference = "Stop"
$Maya = & "$PSScriptRoot/Resolve-Maya.ps1" -MayaVersion $MayaVersion -Maya $Maya
$Project = (Resolve-Path -LiteralPath $Project).Path
if (-not (Test-Path -LiteralPath (Join-Path $Project "workspace.mel"))) { throw "Expected a Maya project" }

function Resolve-ExchangeFolder([string]$Location) {
    if (-not $Location) { return $null }
    if ($Location -cmatch '^[0-9a-f]{32}$') {
        $Location = Join-Path $Project "data/pyrrha/alembic/$Location"
    }
    $directory = (Resolve-Path -LiteralPath $Location).Path
    if (-not (Test-Path -LiteralPath (Join-Path $directory "exchange.json") -PathType Leaf)) {
        throw "Choose an Alembic package directory with its exchange.json."
    }
    return $directory
}

$primary = Resolve-ExchangeFolder $Package
$second = Resolve-ExchangeFolder $Compare
$session = Join-Path $Project ("data/preview-" + [Guid]::NewGuid().ToString("N"))
$prefs = Join-Path $session "preferences"
[void](New-Item -ItemType Directory -Path $prefs -Force)
if ($session -match '[^\x00-\x7F]') {
    $session = (New-Object -ComObject Scripting.FileSystemObject).GetFolder($session).ShortPath
    if ($session -match '[^\x00-\x7F]') { throw "Maya $MayaVersion needs an ASCII alias for this project." }
    $prefs = Join-Path $session "preferences"
}
$startup = Join-Path $session "start.mel"
$log = Join-Path $session "maya.log"
Set-Content -LiteralPath $startup -Encoding ascii -Value 'python("import os, runpy; runpy.run_path(os.environ[''PYRRHA_VIEW_SCRIPT''])");'
$arguments = '-noAutoloadPlugins -log "' + $log + '" -script "' + $startup.Replace('\','/') + '"'
$start = if ($PSBoundParameters.ContainsKey("Frame")) { $Frame.ToString() } else { $null }
$variables = @{
    MAYA_APP_DIR = $prefs
    MAYA_MODULE_PATH = $null
    MAYA_SCRIPT_PATH = $null
    MAYA_PLUG_IN_PATH = $null
    MAYA_SKIP_USERSETUP_PY = "1"
    PYTHONNOUSERSITE = "1"
    PYTHONPATH = $null
    PYRRHA_VIEW_SCRIPT = (Join-Path $PSScriptRoot "preview_alembic.py")
    PYRRHA_VIEW_VERSION = $MayaVersion
    PYRRHA_VIEW_SESSION = $session
    PYRRHA_VIEW_PRIMARY = $primary
    PYRRHA_VIEW_SECOND = $second
    PYRRHA_VIEW_FRAME = $start
    PYRRHA_VIEW_CHECK = ([int]$Check.IsPresent).ToString()
}
$child = & "$PSScriptRoot/Start-MayaSession.ps1" -Maya $Maya -Arguments $arguments -Variables $variables -Hidden:$Check
Write-Output ("Maya " + $child.Id + " / " + $session)
if ($Check) {
    $report = & "$PSScriptRoot/Wait-MayaCheck.ps1" -Child $child -Report (Join-Path $session "preview.json")
    $report | Select-Object ok,version,fps,first,last,frame
}
