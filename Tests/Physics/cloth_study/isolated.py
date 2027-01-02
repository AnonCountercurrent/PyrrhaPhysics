"""Relink selected CUDA translation units in an isolated VS 2022 test tree.

Only for local experiments with the pinned Release x64 PyrrhaPhysics build.
No edits, installs, project dependencies or generated files in the SDK.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

NS = "http://schemas.microsoft.com/developer/msbuild/2003"
ET.register_namespace("", NS)


def field(name):
    return "{"+NS+"}"+name


def short(node):
    return node.tag.split("}")[-1]


def prune(root):
    for node in list(root):
        if (short(node) in ("CustomBuild", "PostBuildEvent", "PreBuildEvent", "ProjectReference",
                             "PreLinkEvent", "ClInclude")
                or (short(node) == "ProjectConfiguration" and node.get("Include") != "Release|x64")
                or ("$(Configuration)|$(Platform)" in node.get("Condition", "")
                    and "Release|x64" not in node.get("Condition", ""))):
            root.remove(node)
        else:
            prune(node)


def modify(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Pinned SDK mismatch at "+old[:72])
    return text.replace(old, new)


def isolated(sdk, root, transforms):
    sdk = Path(sdk).resolve()
    base = sdk/"src/backends/cuda"
    root = Path(root).resolve()
    if sdk in root.parents or root in sdk.parents or root == sdk or not transforms:
        raise ValueError("Use a new test folder outside the SDK tree")
    root.mkdir(parents=True)
    out = root/"bin"
    out.mkdir()
    (root/"obj").mkdir()
    for f in (sdk/"Release/bin").glob("*.dll"):
        if f.name != "uipc_backend_cuda.dll":
            shutil.copyfile(f, out/f.name)

    def project(name):
        xml = ET.parse(base/(name+".vcxproj")).getroot()
        prune(xml)
        return xml

    xml = project("cuda")
    groups = [project("cuda_runtime_objects"), project("cuda_contact_objects")]
    records = {}
    targets = {Path(name).stem+".obj" for name in transforms}
    items = {}
    for group in xml.iter(field("ItemGroup")):
        for node in list(group):
            key = node.get("Include")
            if short(node) == "CudaCompile" and key:
                group.remove(node)
                for filename, transform in transforms.items():
                    unit, = [n for g in groups for n in g.iter(field("CudaCompile"))
                             if Path(n.get("Include", "")).name == filename]
                    src = (base/unit.get("Include")).resolve()
                    original = src.read_text("utf8")
                    patched = transform(original)
                    (root/filename).write_text(patched, "utf8")
                    records[filename] = dict(original=sha256(src.read_bytes()).hexdigest(),
                                              overlay=sha256((root/filename).read_bytes()).hexdigest())
                    local = deepcopy(unit)
                    local.set("Include", filename)
                    group.append(local)
            elif short(node) == "ClCompile":
                host = base/"cuda.dir/Release"/(Path(key).stem+".obj")
                if not host.is_file():
                    raise FileNotFoundError(host)
                node.tag = field("Object")
                node[:] = []
                node.set("Include", str(host))
            elif short(node) == "Object":
                source = Path(key.replace("$(Configuration)", "Release"))
                if not source.is_relative_to(base) or not source.is_file():
                    raise ValueError(source)
                if source.name in targets:
                    group.remove(node)
                    continue
                local = "obj/o%03d.obj" % len(items)
                items[source] = local
                shutil.copyfile(source, root/local)
                node.set("Include", local)
    if len(records) != len(targets):
        raise ValueError("Missing override")
    for node in xml.iter():
        key = short(node)
        if key == "OutDir":
            node.text = "$(ProjectDir)bin\\"
        if key == "ImportLibrary":
            node.text = "$(OutDir)uipc_backend_cuda.lib"
        if key == "ProgramDataBaseFile":
            node.text = "$(OutDir)uipc_backend_cuda.pdb"
        if key == "AdditionalDependencies":
            if "advance_ipc.obj" in node.text:
                deps = [base/t.replace("$(Configuration)", "Release") for t in node.text.split(";")]
                if len(deps) != len(items)+len(targets):
                    raise ValueError("Unexpected CUDA object layout")
                node.text = ";".join(items[v] for v in deps if v.name not in targets)
            else:
                node.text = node.text.replace("..\\..\\..\\", str(sdk)+"\\")
        if key in ("Command", "CustomBuild", "PostBuildEvent", "PreBuildEvent",
                   "ProjectReference", "PreLinkEvent"):
            raise ValueError("Unexpected build action "+key)
        if key.endswith("Dir") or key in ("ImportLibrary", "ProgramDataBaseFile", "OutputFile"):
            if Path(node.text or "").is_absolute() or ".." in Path(node.text or "").parts:
                raise ValueError("Unexpected output "+node.text)
    ET.ElementTree(xml).write(root/"local.vcxproj", encoding="utf-8", xml_declaration=True)
    shutil.copyfile(sdk/"pyrrha-cuda/engine/pyrrha_velocity_prediction.cuh",
                    root/"pyrrha_velocity_prediction.cuh")
    (root/"overrides.json").write_text(json.dumps(records, indent=2), "utf8")
    print("Reused", len(items), "objects in", root)
