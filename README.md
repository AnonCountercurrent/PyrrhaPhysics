# PyrrhaPhysics

An open-source GPU-accelerated physics simulation framework for high-fidelity cloth animation and offline production workflows.

The current scaffold builds a standalone worker and a loadable Maya 2022
module. It does not yet simulate cloth. Neither build requires CUDA or a
checked-out physics backend.

## Build on Windows x64

Use CMake 3.21 or newer and the Visual Studio C++ desktop tools. Run these
commands from the repository root in PowerShell.

### 1. Standalone worker (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya module (Visual Studio 2019, v142)

Use Maya 2022 with its SDK headers and import libraries. Set `MAYA_LOCATION`
in the current shell if Maya is not installed in its default location.

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

The Maya smoke test uses `mayapy` to load, unload and reload the staged
plug-in and check its version against the installed worker. To test with
an existing Maya project, pass `-DPYRRHA_TEST_PROJECT="<project root>"`
when configuring `maya2022`. The directory must contain `workspace.mel`.

To try the module interactively, add `build/stage` to `MAYA_MODULE_PATH`
for the current Maya session before launch. In Maya's Python Script Editor:

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

## Source layout

- `Source/CPP/PyrrhaCore`: host-independent C++ shared by both builds.
- `Source/CPP/PyrrhaWorker`: standalone executable, built without Maya.
- `Source/CPP/PyrrhaMaya`: Maya SDK adapter, built without solver libraries.
- `Source/Python/pyrrha_physics` and `Source/MEL`: Maya scripts and templates.
- `Packaging`, `cmake` and `Tests`: module packaging, build rules and checks.

## Third-party source

[libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) is pinned
as a Git submodule for future worker integration. To fetch the pinned source:

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

The staged module does not bundle libuipc. Its upstream
[Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE),
[NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) and
file-specific terms, including MPL-2.0 for the Eigen-derived eigensolver,
remain applicable to that source. The Maya SDK is an external dependency.
