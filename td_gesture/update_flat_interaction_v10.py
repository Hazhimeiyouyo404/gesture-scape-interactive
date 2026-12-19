"""Safely patch the current v10 TouchDesigner project from a verified backup."""

from hashlib import sha256
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import tempfile

import flat_scene_v10
import tune_flat_layout_v10 as toe_tools


ROOT = flat_scene_v10.ROOT
PROJECT = flat_scene_v10.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_画面收拢音量增强前_20261210.toe"
APP = flat_scene_v10.APP
EXPANDER = flat_scene_v10.EXPANDER
COLLAPSER = flat_scene_v10.COLLAPSER
TRUNK_X = -1.432
TRUNK_Y = -0.50
TRUNK_WIDTH = 0.2295
TRUNK_HEIGHT = 1.4025


def main(expected_current_hash=None):
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Current project and verified backup are required")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    starting_hash = sha256(PROJECT.read_bytes()).digest()
    expected_hash = bytes.fromhex(expected_current_hash) if expected_current_hash else original_hash
    if starting_hash != expected_hash:
        raise RuntimeError("Project changed after backup; refusing to overwrite")

    with tempfile.TemporaryDirectory(prefix="td_v10_interaction_", dir=ROOT) as scratch_name:
        scratch = Path(scratch_name)
        work = scratch / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        app = directory / APP
        before_files = {p.relative_to(directory): sha256(p.read_bytes()).digest()
                        for p in directory.rglob("*") if p.is_file()}

        callback = app / "track" / "callbacks.text"
        old_code = toe_tools.payload(callback)
        marker = '"""Flat circle groups driven by one pointing index finger."""'
        start = old_code.index(marker)
        end = old_code.index("\nimport os\nimport shutil\nimport time\n", start)
        groups = flat_scene_v10.read(flat_scene_v10.HERE / "geometry_groups.py")
        new_code = old_code[:start] + groups + old_code[end:]
        expected = flat_scene_v10.callback_code()
        if new_code != expected:
            raise RuntimeError("Unexpected changes outside the circle-group source")
        compile(new_code, str(callback), "exec")
        flat_scene_v10.set_callback(callback, new_code)

        trunk = app / "scene" / "geo_trunk.parm"
        trunk_data = flat_scene_v10.read(trunk)
        if "tx 0 -1.66\n" not in trunk_data or "ty 0 -0.58\n" not in trunk_data:
            raise RuntimeError("Unexpected saved trunk transform")
        trunk_data = trunk_data.replace("tx 0 -1.66\n", "tx 0 %.3f\n" % TRUNK_X)
        trunk_data = trunk_data.replace("ty 0 -0.58\n", "ty 0 %.3f\n" % TRUNK_Y)
        flat_scene_v10.write(trunk, trunk_data)

        plane = app / "scene" / "geo_trunk" / "trunk_plane.parm"
        plane_data = flat_scene_v10.read(plane)
        if "sizex 0 0.27\n" not in plane_data or "sizey 0 1.65\n" not in plane_data:
            raise RuntimeError("Unexpected saved trunk dimensions")
        plane_data = plane_data.replace("sizex 0 0.27\n",
                                        "sizex 0 %.4f\n" % TRUNK_WIDTH)
        plane_data = plane_data.replace("sizey 0 1.65\n",
                                        "sizey 0 %.4f\n" % TRUNK_HEIGHT)
        flat_scene_v10.write(plane, plane_data)

        before_audio = toe_tools.audio_hashes(directory)
        result = subprocess.run([str(COLLAPSER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("Collapse failed: " + result.stdout + result.stderr)

        verify = scratch / "verify.toe"
        shutil.copy2(work, verify)
        verified = toe_tools.expand(verify)
        verified_app = verified / APP
        if toe_tools.payload(verified_app / "track" / "callbacks.text") != expected:
            raise RuntimeError("Embedded callback failed TOE round-trip verification")
        saved_trunk = flat_scene_v10.read(verified_app / "scene" / "geo_trunk.parm")
        saved_plane = flat_scene_v10.read(verified_app / "scene" / "geo_trunk" / "trunk_plane.parm")
        if "tx 0 %.3f\n" % TRUNK_X not in saved_trunk:
            raise RuntimeError("Trunk horizontal alignment did not survive round trip")
        if "ty 0 %.3f\n" % TRUNK_Y not in saved_trunk:
            raise RuntimeError("Trunk vertical alignment did not survive round trip")
        if "sizex 0 %.4f\n" % TRUNK_WIDTH not in saved_plane:
            raise RuntimeError("Trunk width did not survive round trip")
        if "sizey 0 %.4f\n" % TRUNK_HEIGHT not in saved_plane:
            raise RuntimeError("Trunk height did not survive round trip")
        if toe_tools.audio_hashes(verified) != before_audio:
            raise RuntimeError("Audio assets or network changed unexpectedly")
        after_files = {p.relative_to(verified): sha256(p.read_bytes()).digest()
                       for p in verified.rglob("*") if p.is_file()}
        changed = {p for p in before_files.keys() | after_files.keys()
                   if before_files.get(p) != after_files.get(p)}
        allowed = {APP / "track" / "callbacks.text",
                   APP / "scene" / "geo_trunk.parm",
                   APP / "scene" / "geo_trunk" / "trunk_plane.parm"}
        if changed != allowed:
            raise RuntimeError("Unexpected expanded project changes: %r" % (changed - allowed))
        if sha256(PROJECT.read_bytes()).digest() != starting_hash:
            raise RuntimeError("Project changed during build")

        staged = ROOT / "v10_interaction_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, PROJECT)
        finally:
            staged.unlink(missing_ok=True)

    print("Updated:", PROJECT)
    print("Backup:", BACKUP)
    print("SHA256:", sha256(PROJECT.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-current-sha256")
    main(parser.parse_args().expected_current_sha256)
