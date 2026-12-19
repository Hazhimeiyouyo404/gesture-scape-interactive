# -*- coding: utf-8 -*-
"""Shrink the four interactive pictures and their control area in project 10."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_交互画布缩小前_20261207.toe"
CORE = Path(__file__).with_name("tracker_core.py")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
SCENE = Path("project1/gesture_app/scene")

SHAPES = {
    "sq": ("geo_square", (-1.10, -0.08), (1.25, 1.43)),
    "ci": ("geo_circle", (0.95, 0.50), (1.12, 1.36)),
    "tr": ("geo_triangle", (-0.15, 0.65), (0.82, 0.87)),
    "ba": ("geo_bar", (0.65, -0.60), (1.45, 1.19)),
}
SCALE = 0.55


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected one %s, found %d" % (label, data.count(old)))
    return data.replace(old, new, 1)


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected callbacks DAT header")
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Callbacks DAT length mismatch")
    return raw[:23], raw[27:].decode("utf-8")


def shape_block(code):
    match = re.search(r'^SHAPE_KEYS = \("sq", "ci", "tr", "ba"\).*?^HIGHLIGHT_Z = [^\r\n]+',
                      code, flags=re.MULTILINE | re.DOTALL)
    if match is None:
        raise ValueError("Cannot find shape controller constants")
    return match.group(0)


def edit(directory):
    path = directory / CALLBACK
    header, code = read_dat(path)
    new_block = shape_block(CORE.read_text(encoding="utf-8"))
    old_block = shape_block(code)
    if old_block == new_block:
        raise ValueError("Embedded controller constants already updated")
    code = replace_once(code, old_block, new_block, "embedded controller constants")
    compile(code, str(path), "exec")
    payload = code.encode("utf-8")
    path.write_bytes(header + len(payload).to_bytes(4, "big") + payload)

    for key, (geo, old_pos, old_size) in SHAPES.items():
        geo_path = directory / SCENE / (geo + ".parm")
        data = geo_path.read_text(encoding="utf-8")
        for axis, old_value in zip(("tx", "ty"), old_pos):
            channel = "%s_%s" % (key, axis)
            new_value = old_value * SCALE
            old = "%s 17 %s op('/project1/gesture_app/track/tracker')['%s'][0]" % (
                axis, format(old_value, "g"), channel)
            new = "%s 17 %s op('/project1/gesture_app/track/tracker')['%s'][0]" % (
                axis, format(new_value, ".9g"), channel)
            data = replace_once(data, old, new, geo + "." + axis)
        geo_path.write_text(data, encoding="utf-8")

        plane_path = directory / SCENE / geo / "image_plane.parm"
        data = plane_path.read_text(encoding="utf-8")
        for axis, old_value in zip(("sizex", "sizey"), old_size):
            data = replace_once(data, "%s 0 %s" % (axis, format(old_value, "g")),
                                "%s 0 %s" % (axis, format(old_value * SCALE, ".9g")),
                                geo + "." + axis)
        plane_path.write_text(data, encoding="utf-8")


def verify(directory):
    _, code = read_dat(directory / CALLBACK)
    compile(code, "callbacks", "exec")
    if shape_block(code) != shape_block(CORE.read_text(encoding="utf-8")):
        raise ValueError("Embedded controller constants differ from source")
    for key, (geo, old_pos, old_size) in SHAPES.items():
        data = (directory / SCENE / (geo + ".parm")).read_text(encoding="utf-8")
        plane = (directory / SCENE / geo / "image_plane.parm").read_text(encoding="utf-8")
        for axis, value in zip(("tx", "ty"), old_pos):
            channel = "%s_%s" % (key, axis)
            expected = "%s 17 %s op('/project1/gesture_app/track/tracker')['%s'][0]" % (
                axis, format(value * SCALE, ".9g"), channel)
            if data.count(expected) != 1:
                raise ValueError("Wrong image center: " + geo + "." + axis)
        for axis, value in zip(("sizex", "sizey"), old_size):
            if plane.count("%s 0 %s" % (axis, format(value * SCALE, ".9g"))) != 1:
                raise ValueError("Wrong image size: " + geo + "." + axis)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project changed after backup")

    with tempfile.TemporaryDirectory(prefix="td_gesture_shrink_canvas_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        if not directory.is_dir() or not Path(str(toe) + ".toc").is_file():
            raise RuntimeError("toeexpand did not create its output")
        edit(directory)
        verify(directory)
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse did not create a project")
        check_toe = Path(temp) / "check.toe"
        shutil.copy2(toe, check_toe)
        subprocess.run([str(EXPANDER), str(check_toe)], check=False)
        check_dir = Path(str(check_toe) + ".dir")
        if not check_dir.is_dir():
            raise RuntimeError("Updated project did not re-expand")
        verify(check_dir)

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
