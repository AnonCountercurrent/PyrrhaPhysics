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
    [string]$Maya = "$env:ProgramFiles/Autodesk/Maya2022/bin/maya.exe"
)
$ErrorActionPreference = "Stop"
$Project = (Resolve-Path -LiteralPath $Project).Path
if (-not (Test-Path -LiteralPath (Join-Path $Project "workspace.mel"))) { throw "Expected a Maya project" }
$stage = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "../../build/stage")).Path
$root = Join-Path $Project ("data/gui-" + [Guid]::NewGuid().ToString("N"))
[void](New-Item -ItemType Directory -Path $root)
$startup = Join-Path $root "start.mel"
$log = Join-Path $root "maya.log"
$env:PYRRHA_GUI_TEST = "isolated"
$env:PYRRHA_GUI_OUTPUT = $root
$env:PYRRHA_GUI_SCRIPT = Join-Path $PSScriptRoot "ui.py"
$env:MAYA_APP_DIR = Join-Path $root "preferences"
[void](New-Item -ItemType Directory -Path $env:MAYA_APP_DIR)
$env:MAYA_MODULE_PATH = $stage
$env:MAYA_SKIP_USERSETUP_PY = "1"
$env:PYTHONNOUSERSITE = "1"
$env:PYRRHA_GUI_SCALE = $Scale
$env:PYRRHA_GUI_SUITE = $Suite
if ($Snapshot) { $env:PYRRHA_GUI_SNAPSHOT = $Snapshot }
if ($Review) { $env:PYRRHA_GUI_REVIEW = $Review }
if ($Receipt) { $env:PYRRHA_GUI_RECEIPT = $Receipt }
$env:PYRRHA_GUI_FRAME = $Frame
if ($Demo) { $env:PYRRHA_GUI_DEMO = $Demo }
$env:PYRRHA_GUI_PHYSICS = [int]$Physics.IsPresent
$prefs = Join-Path $env:MAYA_APP_DIR "2022/prefs"
[void](New-Item -ItemType Directory -Path $prefs -Force)
if ($Scale -ne "auto") {
    Set-Content -LiteralPath (Join-Path $prefs "MayaInterfaceScalingConfig") -Encoding ascii -Value @("interfaceScalingMode 1", "interfaceScalingValue $Scale")
}
$env:MAYA_UI_LANGUAGE = "en_US"
Set-Content -LiteralPath $startup -Encoding ascii -Value 'python("import os, runpy; runpy.run_path(os.environ[''PYRRHA_GUI_SCRIPT''])");'
$arguments = '-noAutoloadPlugins -log "' + $log + '" -script "' + $startup.Replace('\','/') + '"'
Write-Output $root
$process = Start-Process -FilePath $Maya -ArgumentList $arguments -PassThru -WindowStyle Hidden
Write-Output ("Maya test process " + $process.Id)
if (-not $process.WaitForExit(300000)) { throw "Test did not exit. Inspect the isolated Maya process and log." }
$steps = Join-Path $root "steps.log"
if (Test-Path -LiteralPath $steps) { Get-Content -LiteralPath $steps -Encoding utf8 }
$result = Join-Path $root "result.json"
if (-not (Test-Path -LiteralPath $result)) { throw "Missing GUI test result" }
$report = Get-Content -LiteralPath $result -Raw -Encoding utf8 | ConvertFrom-Json
if (-not $report.ok) { throw $report.detail }
