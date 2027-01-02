param(
    [Parameter(Mandatory=$true)][string]$Project,
    [ValidateSet("auto", "1", "1.5", "2")][string]$Scale = "1",
    [switch]$Physics,
    [ValidateSet("Full", "Languages", "Appearance", "Layers", "LayerStart", "PairFailure", "CacheCompare", "CompareSamples", "StageCheck", "Tunic", "Constraints", "ConstraintDisplay", "Rebind", "NativePaint", "Paint", "BrushScale", "Hem", "Report", "Failure", "Gap", "PressureLift", "Motion", "SagFree", "SagStudy", "ContactView", "Environment", "Wrap", "WrapPaint", "Unbind", "Output", "Bake", "Atlas", "PoseFit", "Clip", "Maps", "Mapped", "MotionShade", "MotionFrames", "MotionNode", "MotionNumber", "MotionFilter", "MotionSeam", "Lighting", "Shading", "Sleeve", "SleeveSolve", "SleeveShade", "SleeveMotion", "SleeveCompare", "Cuff", "Resolution", "Studio", "Turnaround")][string]$Suite = "Full",
    [ValidatePattern('^(Tunic|PressPair|HemLift|Pressure|PressureLift|Checked|Wrap|Sleeve|SleeveSolve|SleeveFit|SleevePose|SleeveMotion|SleeveReceiver|SleeveMapped)_[0-9a-f]{12}$')][string]$Demo,
    [ValidatePattern('^[0-9a-f]{32}$')][string]$Snapshot,
    [ValidatePattern('^goals-[0-9a-f]{8}$')][string]$Review,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$Receipt,
    [int]$Frame = 60,
    [string]$Maya,
    [ValidateSet("2022","2025")][string]$MayaVersion = "2022",
    [string]$StageRoot = (Join-Path $PSScriptRoot "../../build/stage")
)
$ErrorActionPreference = "Stop"
$Maya = & "$PSScriptRoot/../../Tools/Resolve-Maya.ps1" -MayaVersion $MayaVersion -Maya $Maya
$Project = (Resolve-Path -LiteralPath $Project).Path
if (-not (Test-Path -LiteralPath (Join-Path $Project "workspace.mel"))) { throw "Expected a Maya project" }
$stage = (Resolve-Path -LiteralPath (Join-Path $StageRoot $MayaVersion)).Path
if (-not (Test-Path -LiteralPath (Join-Path $stage "PyrrhaPhysics/plug-ins/PyrrhaMaya.mll"))) {
    throw "Install the Maya $MayaVersion module before running GUI tests."
}
$root = Join-Path $Project ("data/gui-" + [Guid]::NewGuid().ToString("N"))
[void](New-Item -ItemType Directory -Path $root)
$startup = Join-Path $root "start.mel"
$log = Join-Path $root "maya.log"
$variables = @{
    MAYA_APP_DIR = (Join-Path $root "preferences")
    MAYA_MODULE_PATH = $stage
    MAYA_SKIP_USERSETUP_PY = "1"
    MAYA_UI_LANGUAGE = "en_US"
    PYTHONNOUSERSITE = "1"
    PYRRHA_GUI_TEST = "isolated"
    PYRRHA_GUI_OUTPUT = $root
    PYRRHA_GUI_SCRIPT = (Join-Path $PSScriptRoot "ui.py")
    PYRRHA_GUI_STAGE = $stage
    PYRRHA_GUI_MAYA_VERSION = $MayaVersion
    PYRRHA_GUI_SCALE = $Scale
    PYRRHA_GUI_SUITE = $Suite
    PYRRHA_GUI_SNAPSHOT = $Snapshot
    PYRRHA_GUI_REVIEW = $Review
    PYRRHA_GUI_RECEIPT = $Receipt
    PYRRHA_GUI_FRAME = $Frame.ToString()
    PYRRHA_GUI_DEMO = $Demo
    PYRRHA_GUI_PHYSICS = ([int]$Physics.IsPresent).ToString()
}
$prefs = Join-Path $variables.MAYA_APP_DIR "$MayaVersion/prefs"
[void](New-Item -ItemType Directory -Path $prefs -Force)
if ($Scale -ne "auto") {
    Set-Content -LiteralPath (Join-Path $prefs "MayaInterfaceScalingConfig") -Encoding ascii -Value @("interfaceScalingMode 1", "interfaceScalingValue $Scale")
}
Set-Content -LiteralPath $startup -Encoding ascii -Value 'python("import os, runpy; runpy.run_path(os.environ[''PYRRHA_GUI_SCRIPT''])");'
$arguments = '-noAutoloadPlugins -log "' + $log + '" -script "' + $startup.Replace('\','/') + '"'
Write-Output $root
$process = & "$PSScriptRoot/../../Tools/Start-MayaSession.ps1" -Maya $Maya -Arguments $arguments -Variables $variables -Hidden
Write-Output ("Maya test process " + $process.Id)
try {
    $report = & "$PSScriptRoot/../../Tools/Wait-MayaCheck.ps1" -Child $process -TimeoutSeconds 300 -Report (Join-Path $root "result.json")
} finally {
    $steps = Join-Path $root "steps.log"
    if (Test-Path -LiteralPath $steps) { Get-Content -LiteralPath $steps -Encoding utf8 }
}
