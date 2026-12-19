# -*- coding: utf-8 -*-
"""Restore image layout and expand hand control coverage in project 10."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_扩展手势范围前_20261207.toe"
LAYOUT_SOURCE = ROOT / "Backup" / "手势交互_手势骨架.10_交互画布缩小前_20261207.toe"
CORE = Path(__file__).with_name("tracker_core.py")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
SCENE = Path("project1/gesture_app/scene")
GEOS = ("geo_square", "geo_circle", "geo_triangle", "geo_bar")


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


def stage_block(code):
    match = re.search(r'^STAGE_SCALE_X = [^\r\n]+\nSTAGE_SCALE_Y = [^\r\n]+\nSTAGE_SCALE_Z = [^\r\n]+',
                      code, flags=re.MULTILINE)
    if match is None:
        raise ValueError("Cannot find hand stage constants")
    return match.group(0)


def expand_to(source, target):
    shutil.copy2(source, target)
    subprocess.run([str(EXPANDER), str(target)], check=False)
    directory = Path(str(target) + ".dir")
    toc = Path(str(target) + ".toc")
    if not directory.is_dir() or not toc.is_file():
        raise RuntimeError("toeexpand did not create its output")
    return directory


def edit(current, previous):
    callback = current / CALLBACK
    header, code = read_dat(callback)
    source = CORE.read_text(encoding="utf-8")
    code = replace_once(code, stage_block(code), stage_block(source), "hand stage constants")
    code = replace_once(code, shape_block(code), shape_block(source), "shape controller constants")
    compile(code, str(callback), "exec")
    payload = code.encode("utf-8")
    callback.write_bytes(header + len(payload).to_bytes(4, "big") + payload)

    for geo in GEOS:
        path = SCENE / (geo + ".parm")
        old = (current / path).read_text(encoding="utf-8")
        restored = (previous / path).read_text(encoding="utf-8")
        for axis in ("tx", "ty"):
            old_line = next(line for line in old.splitlines() if line.startswith(axis + " 17 "))
            new_line = next(line for line in restored.splitlines() if line.startswith(axis + " 17 "))
            old = replace_once(old, old_line, new_line, geo + "." + axis)
        (current / path).write_text(old, encoding="utf-8")

        path = SCENE / geo / "image_plane.parm"
        old = (current / path).read_text(encoding="utf-8")
        restored = (previous / path).read_text(encoding="utf-8")
        for axis in ("sizex", "sizey"):
            old_line = next(line for line in old.splitlines() if line.startswith(axis + " 0 "))
            new_line = next(line for line in restored.splitlines() if line.startswith(axis + " 0 "))
            old = replace_once(old, old_line, new_line, geo + "." + axis)
        (current / path).write_text(old, encoding="utf-8")


def verify(current, previous):
    _, code = read_dat(current / CALLBACK)
    compile(code, "callbacks", "exec")
    source = CORE.read_text(encoding="utf-8")
    if stage_block(code) != stage_block(source) or shape_block(code) != shape_block(source):
        raise ValueError("Embedded control constants differ from source")
    for geo in GEOS:
        for path, axes in ((SCENE / (geo + ".parm"), ("tx", "ty")),
                           (SCENE / geo / "image_plane.parm", ("sizex", "sizey"))):
            current_text = (current / path).read_text(encoding="utf-8")
            previous_text = (previous / path).read_text(encoding="utf-8")
            for axis in axes:
                current_line = next(line for line in current_text.splitlines() if line.startswith(axis + " "))
                previous_line = next(line for line in previous_text.splitlines() if line.startswith(axis + " "))
                if current_line != previous_line:
                    raise ValueError("Layout not restored: " + geo + "." + axis)


def main():
    if not all(path.is_file() for path in (PROJECT, BACKUP, LAYOUT_SOURCE)):
        raise FileNotFoundError("Project and both backups are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project changed after backup")

    with tempfile.TemporaryDirectory(prefix="td_gesture_expand_hands_") as temp:
        temp = Path(temp)
        toe = temp / "project.toe"
        source_toe = temp / "layout.toe"
        current = expand_to(PROJECT, toe)
        previous = expand_to(LAYOUT_SOURCE, source_toe)
        edit(current, previous)
        verify(current, previous)
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse did not create a project")
        check_toe = temp / "check.toe"
        check = expand_to(toe, check_toe)
        verify(check, previous)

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
