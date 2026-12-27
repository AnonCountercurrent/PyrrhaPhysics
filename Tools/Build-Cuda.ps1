# Run in a separate pwsh process. The optional SDK and all outputs stay under build/.
[CmdletBinding()]
param(
    [ValidatePattern('^[0-9]{2,3}$')][string]$Architecture = '89',
    [ValidateRange(1,32)][int]$Jobs = 4,
    [switch]$PrepareOnly,
    [switch]$UseBuiltSdk,
    [switch]$StockCuda,
    [switch]$UnweightedMas,
    [switch]$Stage
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'Source/CPP/ThirdParty/libuipc'
$vcpkg = Join-Path $root 'build/vcpkg'
$native = Join-Path $root 'build/uipc'
$deps = Join-Path $root 'build/uipc-deps'
$triplets = Join-Path $root 'build/uipc-triplets'
$worker = Join-Path $root 'build/physics'
$baseline = 'dd3097e305afa53f7b4312371f62058d2e665320'

function Invoke-PyrrhaBuildTool {
    param([string]$Tool, [string[]]$Arguments)
    & $Tool @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Tool failed with exit code $LASTEXITCODE" }
}

if ((git -C $source rev-parse HEAD) -ne '94ada6c6bf6d8c496276aa2b3561d457eda4c64a') {
    throw 'Initialize the pinned libuipc submodule first.'
}
if ($StockCuda -and $UnweightedMas) {
    throw 'Choose either StockCuda or UnweightedMas.'
}
if ($UseBuiltSdk -and ($StockCuda -or $UnweightedMas)) {
    throw 'Changing CUDA solver options requires configuring the SDK. Omit UseBuiltSdk.'
}
if (-not $UseBuiltSdk) {
    if ((git -C $vcpkg rev-parse HEAD) -ne $baseline -or
        -not (Test-Path -LiteralPath "$vcpkg/vcpkg.exe")) {
        throw "An initialized vcpkg checkout at $baseline is required under build/vcpkg."
    }
    foreach ($directory in @($native, $deps, $triplets)) {
        [void][IO.Directory]::CreateDirectory($directory)
    }
    # The upstream configure step regenerates these manifests. Keep its originals
    # unchanged and install from a sibling copy referencing the same pinned ports.
    Invoke-PyrrhaBuildTool python @('-B', "$source/scripts/gen_vcpkg_json.py", $native,
        '--dev_mode=ON', '--with_usd_support=OFF', '--with_vdb_support=OFF', '--with_cuda_backend=ON')
    $registry = Get-Content -LiteralPath "$native/vcpkg-configuration.json" -Raw | ConvertFrom-Json
    if ($registry.'default-registry'.baseline -ne $baseline) { throw 'Unexpected registry version.' }
    $registry.'default-registry' = @{kind='builtin'; baseline=$baseline}
    $registry | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath "$deps/vcpkg-configuration.json" -Encoding utf8NoBOM
    Copy-Item -LiteralPath "$native/vcpkg.json" -Destination "$deps/vcpkg.json"
    @(
        'set(VCPKG_TARGET_ARCHITECTURE x64)'
        'set(VCPKG_CRT_LINKAGE dynamic)'
        'set(VCPKG_LIBRARY_LINKAGE dynamic)'
        'set(VCPKG_PLATFORM_TOOLSET v143)'
        'set(VCPKG_BUILD_TYPE release)'
    ) | Set-Content -LiteralPath "$triplets/x64-windows.cmake" -Encoding ascii
    if ($PrepareOnly) { return }
    $env:VCPKG_ROOT = $vcpkg
    $env:VCPKG_MAX_CONCURRENCY = "$Jobs"
    $env:VCPKG_DISABLE_METRICS = '1'
    Invoke-PyrrhaBuildTool "$vcpkg/vcpkg.exe" @('install', "--overlay-triplets=$triplets",
        '--triplet=x64-windows', "--x-manifest-root=$deps",
        "--x-install-root=$native/vcpkg_installed", '--clean-after-build')
    Invoke-PyrrhaBuildTool cmake @('-S', $source, '-B', $native, '-G', 'Visual Studio 17 2022',
        '-A', 'x64', "-DCMAKE_PROJECT_uipc_INCLUDE:FILEPATH=$root/cmake/UipcCuda.cmake",
        "-DPYRRHA_STOCK_CUDA:BOOL=$($StockCuda.IsPresent)",
        "-DPYRRHA_WEIGHTED_MAS:BOOL=$(-not $UnweightedMas.IsPresent)",
        "-DCMAKE_TOOLCHAIN_FILE=$vcpkg/scripts/buildsystems/vcpkg.cmake",
        "-DCMAKE_INSTALL_PREFIX=$root/build/uipc-sdk", "-DUIPC_CUDA_ARCHITECTURES=$Architecture",
        '-DUIPC_BUILD_TESTS=OFF', '-DUIPC_BUILD_BENCHMARKS=OFF', '-DUIPC_BUILD_EXAMPLES=OFF',
        '-DUIPC_BUILD_PYBIND=OFF', '-DUIPC_WITH_CUDA_BACKEND=ON', '-DUIPC_USING_LOCAL_VCPKG=ON',
        '-DVCPKG_TARGET_TRIPLET=x64-windows', '-DUIPC_DEV_MODE=ON',
        "-DCMAKE_CXX_FLAGS=/DWIN32 /D_WINDOWS /EHsc /MP$Jobs /utf-8 /bigobj")
    Invoke-PyrrhaBuildTool cmake @('--build', $native, '--config', 'Release', '--parallel', "$Jobs")
}
elseif ($PrepareOnly) { throw 'Choose either PrepareOnly or UseBuiltSdk.' }

Invoke-PyrrhaBuildTool cmake @('-S', $root, '-B', $worker, '-G', 'Visual Studio 17 2022',
    '-A', 'x64', '-DPYRRHA_COMPONENT=worker', '-DPYRRHA_WITH_UIPC=ON', '-DBUILD_TESTING=ON',
    "-DCMAKE_INSTALL_PREFIX=$root/build/physics-stage")
Invoke-PyrrhaBuildTool cmake @('--build', $worker, '--config', 'Release', '--parallel', "$Jobs")
Invoke-PyrrhaBuildTool ctest @('--test-dir', $worker, '-C', 'Release', '--output-on-failure')
if ($Stage) {
    Invoke-PyrrhaBuildTool cmake @('--install', $worker, '--config', 'Release',
                                  '--prefix', "$root/build/stage")
}
