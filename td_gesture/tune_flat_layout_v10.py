"""Apply the flat layout and flexible tail changes to the current v10 TOE."""

from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

import flat_scene_v10


ROOT = flat_scene_v10.ROOT
PROJECT = flat_scene_v10.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_布局动效微调前_20261210.toe"
APP = flat_scene_v10.APP
EXPANDER = flat_scene_v10.EXPANDER
COLLAPSER = flat_scene_v10.COLLAPSER


def expand(toe):
    result = subprocess.run([str(EXPANDER), toe.name], cwd=toe.parent,
                            capture_output=True, text=True, errors="replace")
    directory = Path(str(toe) + ".dir")
    if not directory.is_dir() or not (directory / ".build").is_file():
        raise RuntimeError("Expand failed: " + result.stdout + result.stderr)
    return directory


def payload(path):
    data = path.read_bytes()
    if data[:2] != b"2\n" or len(data) < 27:
        raise ValueError("Unexpected callback header")
    size = int.from_bytes(data[23:27], "big")
    if size != len(data) - 27:
        raise ValueError("Unexpected callback length")
    return data[27:].decode("utf-8")


def audio_hashes(directory):
    audio = directory / APP / "audio"
    return {p.relative_to(audio): sha256(p.read_bytes()).digest()
            for p in audio.rglob("*") if p.is_file()}


def main():
    if not BACKUP.is_file() or not PROJECT.is_file():
        raise FileNotFoundError("Current TOE or new backup is missing")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(PROJECT.read_bytes()).digest() != original_hash:
        raise RuntimeError("The TOE changed after backup; refusing to overwrite it")

    with tempfile.TemporaryDirectory(prefix="td_flat_tune_", dir=ROOT) as scratch:
        scratch = Path(scratch)
        work = scratch / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = expand(work)
        callback = directory / APP / "track" / "callbacks.text"
        old_code = payload(callback)
        marker = '"""Flat circle groups driven by one pointing index finger."""'
        start = old_code.index(marker)
        end = old_code.index("\nimport os\nimport shutil\nimport time\n", start)
        current_groups = flat_scene_v10.read(flat_scene_v10.HERE / "geometry_groups.py")
        new_code = old_code[:start] + current_groups + old_code[end:]
        expected_code = flat_scene_v10.callback_code()
        if new_code != expected_code:
            raise RuntimeError("Other callback source changed; inspect before patching")
        compile(new_code, str(callback), "exec")
        flat_scene_v10.set_callback(callback, new_code)

        trunk = directory / APP / "scene" / "geo_trunk.parm"
        old_trunk = flat_scene_v10.read(trunk)
        if old_trunk.count("tx 0 -1.48\n") != 1:
            raise RuntimeError("Unexpected tree trunk position")
        flat_scene_v10.write(trunk, old_trunk.replace("tx 0 -1.48\n",
                                                        "tx 0 -1.66\n"))
        before_audio = audio_hashes(directory)

        result = subprocess.run([str(COLLAPSER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("Collapse failed: " + result.stdout + result.stderr)
        verify = scratch / "verify.toe"
        shutil.copy2(work, verify)
        verified = expand(verify)
        if payload(verified / APP / "track" / "callbacks.text") != expected_code:
            raise RuntimeError("Callback changed during TOE round trip")
        if "tx 0 -1.66\n" not in flat_scene_v10.read(
                verified / APP / "scene" / "geo_trunk.parm"):
            raise RuntimeError("Tree trunk position changed during TOE round trip")
        if audio_hashes(verified) != before_audio:
            raise RuntimeError("Audio network changed during TOE round trip")
        if sha256(PROJECT.read_bytes()).digest() != original_hash:
            raise RuntimeError("The TOE changed during build")
        staged = ROOT / "flat_tune_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, PROJECT)
        finally:
            staged.unlink(missing_ok=True)
    print("Updated:", PROJECT)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
