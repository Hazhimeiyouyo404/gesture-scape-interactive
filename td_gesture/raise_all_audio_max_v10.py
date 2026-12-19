# -*- coding: utf-8 -*-
"""Raise all four track gain maxima in place in project version 10."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_全音轨上限调整前_20261204.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected one %s occurrence, found %d" %
                         (label, data.count(old)))
    return data.replace(old, new)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project 10 changed after the backup was made")

    with tempfile.TemporaryDirectory(prefix="td_gesture_gain_max_v10_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")

        path = directory / CALLBACK
        raw = path.read_bytes()
        if len(raw) < 27 or raw[:3] != b"2\n*":
            raise ValueError("Unexpected callbacks DAT header")
        if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
            raise ValueError("Callbacks DAT length mismatch")
        code = raw[27:].decode("utf-8")
        replacements = (
            ("AUDIO_GAIN_MAX = 0.65", "AUDIO_GAIN_MAX = 0.8125"),
            ("AUDIO_GAIN_IDLE_MAX = 0.62", "AUDIO_GAIN_IDLE_MAX = 0.775"),
            ("AUDIO_GAIN_LINEAR = 0.40", "AUDIO_GAIN_LINEAR = 0.58"),
            ("AUDIO_GAIN_QUADRATIC = 0.16", "AUDIO_GAIN_QUADRATIC = 0.235"),
        )
        for old, new in replacements:
            code = replace_once(code, old, new, "embedded tracker gain limit")
        compile(code, str(path), "exec")
        payload = code.encode("utf-8")
        path.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)

        diagnostic = directory / "project1/gesture_app/diagnose_layers.text"
        raw = diagnostic.read_bytes()
        if len(raw) < 27 or raw[:3] != b"2\n*":
            raise ValueError("Unexpected diagnostic DAT header")
        if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
            raise ValueError("Diagnostic DAT length mismatch")
        code = raw[27:].decode("utf-8")
        code = code.replace("diagnostics v10", "diagnostics v10 gain limits")
        compile(code, str(diagnostic), "exec")
        payload = code.encode("utf-8")
        diagnostic.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, PROJECT)
    print("Updated", PROJECT, PROJECT.stat().st_size)


if __name__ == "__main__":
    main()
