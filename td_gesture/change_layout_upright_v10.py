# -*- coding: utf-8 -*-
"""Apply the new upright artwork layout to the backed-up v10 project."""

import ast
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_排布及锁定正向前_20261207.toe"
CORE = Path(__file__).with_name("tracker_core.py")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
SCENE = Path("project1/gesture_app/scene")
GEOS = {"sq": "geo_square", "ci": "geo_circle",
        "tr": "geo_triangle", "ba": "geo_bar"}
POSITIONS = {"sq": (-1.60, -0.70), "ci": (1.55, 0.75),
             "tr": (1.55, -0.78), "ba": (0.0, 0.05)}


def source_node(code, name, kind):
    nodes = [node for node in ast.parse(code).body
             if isinstance(node, kind) and
             (node.name == name if kind is ast.ClassDef or kind is ast.FunctionDef
              else any(isinstance(target, ast.Name) and target.id == name
                       for target in node.targets))]
    if len(nodes) != 1:
        raise ValueError("Expected one source node: " + name)
    return ast.get_source_segment(code, nodes[0])


def replace_once(code, old, new, label):
    if code.count(old) != 1:
        raise ValueError("Unexpected " + label + ": " + str(code.count(old)))
    return code.replace(old, new, 1)


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected callbacks DAT header")
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Callbacks DAT length mismatch")
    return raw[:23], raw[27:].decode("utf-8")


def write_dat(path, header, code):
    compile(code, str(path), "exec")
    payload = code.encode("utf-8")
    path.write_bytes(header + len(payload).to_bytes(4, "big") + payload)


def expand(toe):
    result = subprocess.run([str(EXPANDER), str(toe)],
                            capture_output=True, text=True, errors="replace")
    directory = Path(str(toe) + ".dir")
    if not directory.is_dir() or not Path(str(toe) + ".toc").is_file():
        raise RuntimeError("toeexpand failed: " + result.stdout + result.stderr)
    return directory


def patch_callback(directory):
    callback = directory / CALLBACK
    header, embedded = read_dat(callback)
    core = CORE.read_text(encoding="utf-8")

    old_positions = source_node(embedded, "SHAPE_DEFS", ast.Assign)
    new_positions = source_node(core, "SHAPE_DEFS", ast.Assign)
    if '"sq": {"pos": (-1.10, -0.08)' not in old_positions:
        raise ValueError("Unexpected embedded layout")
    embedded = replace_once(embedded, old_positions, new_positions, "artwork layout")

    old_controller = source_node(embedded, "ShapeController", ast.ClassDef)
    new_controller = source_node(core, "ShapeController", ast.ClassDef)
    if "ROTATE_STRETCH" not in old_controller or "ROTATE_STRETCH" in new_controller:
        raise ValueError("Unexpected shape controller version")
    embedded = replace_once(embedded, old_controller, new_controller,
                            "shape controller")

    old_wrap = source_node(embedded, "_wrap180", ast.FunctionDef)
    embedded = replace_once(embedded, old_wrap + "\n\n\n", "", "unused rotation helper")
    embedded = replace_once(embedded, 'SIZE_TAU = 0.09               # 尺寸/旋转平滑',
                            'SIZE_TAU = 0.09               # 尺寸平滑',
                            "size smoothing comment")
    embedded = replace_once(embedded, '"ROTATE_STRETCH": "ROTATE 旋转/拉伸"',
                            '"STRETCH": "STRETCH 拉伸"', "gesture mode label")
    write_dat(callback, header, embedded)


def patch_geometry(directory):
    for key, name in GEOS.items():
        path = directory / SCENE / (name + ".parm")
        data = path.read_text(encoding="utf-8")
        for axis, value in zip("xy", POSITIONS[key]):
            pattern = r"^" + "t" + axis + r" 17 [^\n]*$"
            line = re.search(pattern, data, flags=re.MULTILINE)
            if line is None or ("['%s_t%s'][0]" % (key, axis)) not in line.group():
                raise ValueError("Unexpected geometry parameter: " + name + ".t" + axis)
            replacement = line.group().replace(line.group().split()[2], str(value), 1)
            data = data[:line.start()] + replacement + data[line.end():]
        old_rotation = re.search(r"^rz 17 [^\n]*$", data, flags=re.MULTILINE)
        if old_rotation is None or ("['%s_rz'][0]" % key) not in old_rotation.group():
            raise ValueError("Unexpected geometry rotation: " + name)
        data = data[:old_rotation.start()] + "rz 0 0" + data[old_rotation.end():]
        path.write_bytes(data.encode("utf-8"))


def verify(directory):
    _, code = read_dat(directory / CALLBACK)
    core = CORE.read_text(encoding="utf-8")
    for name, kind in (("SHAPE_DEFS", ast.Assign),
                       ("ShapeController", ast.ClassDef)):
        if source_node(code, name, kind) != source_node(core, name, kind):
            raise ValueError("Embedded source differs: " + name)
    if "ROTATE_STRETCH" in code or "_wrap180" in code:
        raise ValueError("Old image rotation logic remains")
    for key, name in GEOS.items():
        data = (directory / SCENE / (name + ".parm")).read_text(encoding="utf-8")
        if "rz 0 0\n" not in data:
            raise ValueError("Geometry rotation is not locked: " + name)
        for axis, value in zip("xy", POSITIONS[key]):
            if not re.search(r"^t" + axis + r" 17 " + re.escape(str(value)) + r" ",
                             data, flags=re.MULTILINE):
                raise ValueError("Incorrect geometry default: " + name + ".t" + axis)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project and verified backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project changed after backup")

    with tempfile.TemporaryDirectory(prefix="td_layout_upright_v10_") as scratch:
        toe = Path(scratch) / "project.toe"
        shutil.copy2(PROJECT, toe)
        directory = expand(toe)
        patch_callback(directory)
        patch_geometry(directory)
        verify(directory)

        result = subprocess.run([str(COLLAPSER), str(toe)],
                                capture_output=True, text=True, errors="replace")
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed: " + result.stdout + result.stderr)
        reopened = Path(scratch) / "verify.toe"
        shutil.copy2(toe, reopened)
        verify(expand(reopened))

        with tempfile.NamedTemporaryFile(dir=ROOT, suffix=".toe", delete=False) as staged:
            staged_path = Path(staged.name)
        try:
            shutil.copy2(toe, staged_path)
            os.replace(staged_path, PROJECT)
        finally:
            staged_path.unlink(missing_ok=True)
    print("Updated", PROJECT)


if __name__ == "__main__":
    main()
