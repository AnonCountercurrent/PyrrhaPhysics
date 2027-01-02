# Launch one Maya process with the staged module. Keep personal preferences intact.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Project,
    [string]$Scene,
    [int]$Frame,
    [string]$Maya,
    [switch]$Textured,
    [switch]$LayerStart,
    [switch]$Check,
    [ValidatePattern('^[0-9a-f]{32}$')][string]$GapJob,
    [ValidatePattern('^[a-zA-Z0-9_-]{1,128}$')][string]$GapWith,
    [ValidatePattern('^[0-9a-f]{32}$')][string]$CompareJob,
    [ValidatePattern('^[A-Za-z_][A-Za-z0-9_:]*$')][string]$Camera,
    [ValidateRange(-10,10)][double]$Exposure = 0,
    [string]$ViewTransform,
    [ValidateSet("en","ja","zh","zh-TW","hi","es","ar","fr","bn","pt","ru","id",
                 "ur","de","pcm","arz","mr","vi","te","ha","tr","pnb","sw","tl")][string]$Language,
    [switch]$SceneLights,
    [ValidateSet("2022","2025")][string]$MayaVersion = "2022",
    [string]$StageRoot = (Join-Path $PSScriptRoot "../build/stage")
)
$ErrorActionPreference = "Stop"
$Maya = & "$PSScriptRoot/Resolve-Maya.ps1" -MayaVersion $MayaVersion -Maya $Maya
$Project = (Resolve-Path -LiteralPath $Project).Path
if (-not (Test-Path -LiteralPath (Join-Path $Project "workspace.mel"))) { throw "Expected a Maya project" }
if ($Scene) {
    if (-not [IO.Path]::IsPathRooted($Scene)) { $Scene = Join-Path $Project $Scene }
    $Scene = (Resolve-Path -LiteralPath $Scene).Path
    if ([IO.Path]::GetExtension($Scene) -notin ".ma", ".mb") { throw "Expected a Maya scene." }
}
if ($CompareJob -and (-not $Scene -or $GapJob -or $LayerStart)) {
    throw "A cache comparison needs a scene and cannot open another review."
}
if ($LayerStart -and (-not $Scene -or $GapJob)) { throw "LayerStart requires a scene and cannot open a gap review." }
if ($GapJob -and -not $Scene) { throw "A gap review requires an open scene." }
if ($Camera -and -not $Scene) { throw "A scene camera requires an open scene." }
$startFrame = ""
if ($PSBoundParameters.ContainsKey("Frame")) {
    if (-not $Scene) { throw "A playback frame requires an open scene." }
    $startFrame = $Frame.ToString([Globalization.CultureInfo]::InvariantCulture)
}
if (($Exposure -ne 0 -or $ViewTransform -or $SceneLights) -and -not $Scene) { throw "Viewport adjustments require a scene." }
if ($GapWith -and -not $GapJob) { throw "Specify the failed job as well." }
$stage = (Resolve-Path -LiteralPath (Join-Path $StageRoot $MayaVersion)).Path
if (-not (Test-Path -LiteralPath (Join-Path $stage "PyrrhaPhysics/plug-ins/PyrrhaMaya.mll"))) {
    throw "Install the Maya module in the staging directory first."
}
$session = Join-Path $Project ("data/session-" + [Guid]::NewGuid().ToString("N"))
$prefs = Join-Path $session "preferences"
[void](New-Item -ItemType Directory -Path $prefs -Force)
$startup = Join-Path $session "start.mel"
$log = Join-Path $session "maya.log"
Set-Content -LiteralPath $startup -Encoding ascii -Value 'python("import os, runpy; runpy.run_path(os.environ[''PYRRHA_LAUNCH_FILE''])");'
$arguments = '-noAutoloadPlugins -log "' + $log + '" -script "' + $startup.Replace('\','/') + '"'
$variables = @{
    MAYA_APP_DIR = $prefs
    MAYA_MODULE_PATH = $stage
    PYRRHA_LAUNCH_VERSION = $MayaVersion
    PYRRHA_LAUNCH_STAGE = $stage
    MAYA_SKIP_USERSETUP_PY = "1"
    PYTHONNOUSERSITE = "1"
    PYRRHA_LAUNCH_FILE = (Join-Path $PSScriptRoot "open_session.py")
    PYRRHA_LAUNCH_PROJECT = $Project
    PYRRHA_LAUNCH_SCENE = $Scene
    PYRRHA_LAUNCH_FRAME = $startFrame
    PYRRHA_LAUNCH_CAMERA = $Camera
    PYRRHA_LAUNCH_EXPOSURE = $Exposure.ToString([Globalization.CultureInfo]::InvariantCulture)
    PYRRHA_LAUNCH_TRANSFORM = $ViewTransform
    PYRRHA_LAUNCH_LANGUAGE = $Language
    PYRRHA_LAUNCH_GAP = $GapJob
    PYRRHA_LAUNCH_COMPARE = $CompareJob
    PYRRHA_LAUNCH_OTHER = $GapWith
    PYRRHA_LAUNCH_START = ([int]$LayerStart.IsPresent).ToString()
    PYRRHA_LAUNCH_SCENE_LIGHTS = ([int]$SceneLights.IsPresent).ToString()
    PYRRHA_LAUNCH_TEXTURED = ([int]$Textured.IsPresent).ToString()
    PYRRHA_LAUNCH_CHECK = ([int]$Check.IsPresent).ToString()
}
$child = & "$PSScriptRoot/Start-MayaSession.ps1" -Maya $Maya -Arguments $arguments -Variables $variables -Hidden:$Check
Write-Output ("Maya " + $child.Id + " / " + $session)
if ($Check) {
    $report = & "$PSScriptRoot/Wait-MayaCheck.ps1" -Child $child -Report (Join-Path $session "launch.json")
    $report
}
