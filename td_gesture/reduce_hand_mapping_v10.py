# -*- coding: utf-8 -*-
"""Reduce the embedded hand coordinate mapping in project version 10."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_映射缩小前_20261207.toe"
CORE = Path(__file__).with_name("tracker_core.py")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
OLD = "STAGE_SCALE_X = 6.20\nSTAGE_SCALE_Y = 3.50\n"
NEW = "STAGE_SCALE_X = 4.65\nSTAGE_SCALE_Y = 2.63\n"


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected callbacks DAT header")
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Callbacks DAT length mismatch")
    return raw[:23], raw[27:].decode("utf-8")


def expand(source, target):
    shutil.copy2(source, target)
    subprocess.run([str(EXPANDER), str(target)], check=False)
    directory = Path(str(target) + ".dir")
    if not directory.is_dir() or not Path(str(target) + ".toc").is_file():
        raise RuntimeError("toeexpand did not create its output")
    return directory


def verify(directory):
    _, code = read_dat(directory / CALLBACK)
    if code.count(NEW) != 1 or OLD in code:
        raise ValueError("Embedded mapping values are incorrect")
    compile(code, str(directory / CALLBACK), "exec")


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project 10 changed after the backup")
    if CORE.read_text(encoding="utf-8").count(NEW) != 1:
        raise ValueError("External mapping values differ from expected values")

    with tempfile.TemporaryDirectory(prefix="td_gesture_reduce_mapping_") as temp:
        temp = Path(temp)
        toe = temp / "project.toe"
        directory = expand(PROJECT, toe)
        callback = directory / CALLBACK
        header, code = read_dat(callback)
        if code.count(OLD) != 1:
            raise ValueError("Unexpected embedded mapping values")
        payload = code.replace(OLD, NEW, 1).encode("utf-8")
        callback.write_bytes(header + len(payload).to_bytes(4, "big") + payload)
        verify(directory)

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse did not create a project")
        check_toe = temp / "check.toe"
        verify(expand(toe, check_toe))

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
