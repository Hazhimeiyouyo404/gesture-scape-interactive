# -*- coding: utf-8 -*-
"""Increase gesture drag sensitivity in the backed-up v10 project."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from enlarge_initial_art_v10 import expand, snapshot


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_移动灵敏度提高前_20261207.toe"
CORE = Path(__file__).with_name("tracker_core.py")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
OLD_GAIN = "MOVE_GAIN = 0.58"
NEW_GAIN = "MOVE_GAIN = 0.72"


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected callback DAT header")
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("Callback DAT length mismatch")
    return raw[:23], raw[27:].decode("utf-8")


def patch(directory):
    path = directory / CALLBACK
    header, code = read_dat(path)
    if code.count(OLD_GAIN) != 1 or NEW_GAIN in code:
        raise ValueError("Unexpected embedded movement gain")
    code = code.replace(OLD_GAIN, NEW_GAIN, 1)
    compile(code, str(path), "exec")
    payload = code.encode("utf-8")
    path.write_bytes(header + len(payload).to_bytes(4, "big") + payload)


def check(directory):
    _, code = read_dat(directory / CALLBACK)
    if code.count(NEW_GAIN) != 1 or OLD_GAIN in code:
        raise ValueError("Incorrect embedded movement gain")


def main():
    if not PROJECT.is_file() or not BACKUP.is_file() or not COLLAPSER.is_file():
        raise FileNotFoundError("Project, backup, or TouchDesigner CLI tool is missing")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(PROJECT.read_bytes()).digest() != original_hash:
        raise ValueError("Project changed since backup")
    core = CORE.read_text(encoding="utf-8")
    if core.count(NEW_GAIN) != 1 or OLD_GAIN in core:
        raise ValueError("External tracker core has a different movement gain")

    with tempfile.TemporaryDirectory(prefix="td_move_gain_v10_") as scratch:
        scratch = Path(scratch)
        toe = scratch / "project.toe"
        shutil.copy2(BACKUP, toe)
        directory = expand(toe)
        before = snapshot(directory)
        patch(directory)
        expected = {CALLBACK}
        after = snapshot(directory)
        changed = {path for path in before.keys() | after.keys()
                   if before.get(path) != after.get(path)}
        if changed != expected:
            raise ValueError("Unexpected expanded project edits: " + str(changed))

        result = subprocess.run([str(COLLAPSER), str(toe)], capture_output=True,
                                text=True, errors="replace")
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed: " + result.stdout + result.stderr)
        reopened = scratch / "verify.toe"
        shutil.copy2(toe, reopened)
        verified = expand(reopened)
        check(verified)
        verified_snapshot = snapshot(verified)
        if {path for path in before.keys() | verified_snapshot.keys()
            if before.get(path) != verified_snapshot.get(path)} != expected:
            raise ValueError("Unexpected changes after reopening project")

        if sha256(PROJECT.read_bytes()).digest() != original_hash:
            raise ValueError("Project changed before installation")
        with tempfile.NamedTemporaryFile(dir=ROOT, suffix=".toe", delete=False) as staged:
            staged_path = Path(staged.name)
        try:
            shutil.copy2(toe, staged_path)
            os.replace(staged_path, PROJECT)
        finally:
            staged_path.unlink(missing_ok=True)
    print("Updated:", PROJECT)


if __name__ == "__main__":
    main()
