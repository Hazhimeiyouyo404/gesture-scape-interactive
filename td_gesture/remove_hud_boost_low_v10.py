# -*- coding: utf-8 -*-
"""Apply the HUD bypass and low-stretch gain compensation to project 10."""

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
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_移除文字与低频补偿前_20261205.toe"
CORE = Path(__file__).with_name("tracker_core.py")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
OUT = Path("project1/gesture_app/post/out.n")


def audio_function(code):
    lines = code.splitlines(keepends=True)
    functions = [node for node in ast.parse(code).body
                 if isinstance(node, ast.FunctionDef) and node.name == "audio_params"]
    if len(functions) != 1:
        raise ValueError("Expected one audio_params function")
    node = functions[0]
    return "".join(lines[node.lineno - 1:node.end_lineno])


def edit_expanded(directory):
    out_path = directory / OUT
    out = out_path.read_text(encoding="utf-8")
    old_input = "0 \thud_info"
    if out.count(old_input) != 1:
        raise ValueError("Unexpected post/out input")
    out_path.write_text(out.replace(old_input, "0 \tlayer_background"), encoding="utf-8")

    callback_path = directory / CALLBACK
    raw = callback_path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected callbacks DAT header")
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Callbacks DAT length mismatch")

    code = raw[27:].decode("utf-8")
    core = CORE.read_text(encoding="utf-8")
    old_function = audio_function(code)
    new_function = audio_function(core)
    if old_function == new_function:
        raise ValueError("Embedded audio_params is already updated")
    code = code.replace(old_function, new_function, 1)
    constant = "AUDIO_LOW_STRETCH_GAIN = 0.25\n"
    if constant in code:
        raise ValueError("Embedded gain compensation is already present")
    code, count = re.subn(r"^(AUDIO_ACTIVE_BOOST = [^\r\n]*\n)",
                          lambda match: match.group(1) + constant,
                          code, count=1, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Expected one AUDIO_ACTIVE_BOOST constant")
    compile(code, str(callback_path), "exec")
    payload = code.encode("utf-8")
    callback_path.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)


def verify_expanded(directory):
    out = (directory / OUT).read_text(encoding="utf-8")
    if "0 \tlayer_background" not in out or "hud_info" in out:
        raise ValueError("The HUD is still connected to post/out")
    raw = (directory / CALLBACK).read_bytes()
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Re-expanded callbacks DAT length mismatch")
    code = raw[27:].decode("utf-8")
    if audio_function(code) != audio_function(CORE.read_text(encoding="utf-8")):
        raise ValueError("Embedded and external audio_params differ")
    if code.count("AUDIO_LOW_STRETCH_GAIN = 0.25") != 1:
        raise ValueError("Embedded compensation constant mismatch")


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project 10 has changed since the backup")

    with tempfile.TemporaryDirectory(prefix="td_gesture_hud_audio_") as temp:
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
