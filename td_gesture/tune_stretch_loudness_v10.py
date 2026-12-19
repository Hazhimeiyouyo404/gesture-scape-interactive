# -*- coding: utf-8 -*-
"""Apply stretch-dependent volume and a four-track gain lift to project 10."""

import ast
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_拉伸音量二次微调前_20261205.toe"
CORE = Path(__file__).with_name("tracker_core.py")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
AUDIO = Path("project1/gesture_app/audio")
KEYS = ("sq", "ci", "tr", "ba")


def audio_function(code):
    lines = code.splitlines(keepends=True)
    functions = [node for node in ast.parse(code).body
                 if isinstance(node, ast.FunctionDef) and node.name == "audio_params"]
    if len(functions) != 1:
        raise ValueError("Expected one audio_params function")
    node = functions[0]
    return "".join(lines[node.lineno - 1:node.end_lineno])


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected callbacks DAT header")
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Callbacks DAT length mismatch")
    return raw[:23], raw[27:].decode("utf-8")


def edit_expanded(directory):
    path = directory / CALLBACK
    header, code = read_dat(path)
    new_function = audio_function(CORE.read_text(encoding="utf-8"))
    old_function = audio_function(code)
    if old_function == new_function:
        raise ValueError("Embedded audio_params is already updated")
    code = code.replace(old_function, new_function, 1)
    old_constant = "AUDIO_LOW_STRETCH_GAIN = 0.25\n"
    new_constants = ("AUDIO_LOW_STRETCH_GAIN = 0.50\n"
                     "AUDIO_HIGH_STRETCH_ATTENUATION = 0.20\n")
    if code.count(old_constant) != 1:
        raise ValueError("Unexpected embedded stretch gain constant")
    code = code.replace(old_constant, new_constants, 1)
    compile(code, str(path), "exec")
    payload = code.encode("utf-8")
    path.write_bytes(header + len(payload).to_bytes(4, "big") + payload)

    for key in KEYS:
        path = directory / AUDIO / ("audio_" + key + ".parm")
        data = path.read_text(encoding="utf-8")
        base = "op('/project1/gesture_app/track/tracker')['%s_gain'][0]" % key
        old = "volume 17 1 " + base + ("*1.5" if key != "ba" else "")
        if data.count(old) != 1:
            raise ValueError("Unexpected volume expression for " + key)
        path.write_text(data.replace(old, old + "*1.15", 1), encoding="utf-8")


def verify_expanded(directory):
    _, code = read_dat(directory / CALLBACK)
    if audio_function(code) != audio_function(CORE.read_text(encoding="utf-8")):
        raise ValueError("Embedded and external audio_params differ")
    for constant in ("AUDIO_LOW_STRETCH_GAIN = 0.50",
                     "AUDIO_HIGH_STRETCH_ATTENUATION = 0.20"):
        if code.count(constant) != 1:
            raise ValueError("Embedded constant mismatch: " + constant)
    for key in KEYS:
        data = (directory / AUDIO / ("audio_" + key + ".parm")).read_text(encoding="utf-8")
        base = "op('/project1/gesture_app/track/tracker')['%s_gain'][0]" % key
        expected = "volume 17 1 " + base + ("*1.5" if key != "ba" else "") + "*1.15"
        if data.count(expected) != 1:
            raise ValueError("Volume expression mismatch for " + key)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project 10 has changed since the backup")

    with tempfile.TemporaryDirectory(prefix="td_gesture_stretch_audio_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        if not directory.is_dir() or not Path(str(toe) + ".toc").is_file():
            raise RuntimeError("toeexpand did not create its output")
        edit_expanded(directory)
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse did not create a project")

        verify_toe = Path(temp) / "verify.toe"
        shutil.copy2(toe, verify_toe)
        subprocess.run([str(EXPANDER), str(verify_toe)], check=False)
        verify_directory = Path(str(verify_toe) + ".dir")
        if not verify_directory.is_dir():
            raise RuntimeError("toeexpand did not re-open the updated project")
        verify_expanded(verify_directory)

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
