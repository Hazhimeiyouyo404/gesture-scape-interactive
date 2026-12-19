"""Patch the backed-up v10 project with the current crowd motion callback."""

from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

import flat_scene_v10 as project
import tune_flat_layout_v10 as toe_tools


ROOT = project.ROOT
TOE = project.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_人群慢移随机游走前_20261213.toe"
APP = project.APP


def hashes(directory):
    return {p.relative_to(directory): sha256(p.read_bytes()).digest()
            for p in directory.rglob("*") if p.is_file()}


def main():
    if not BACKUP.is_file() or not TOE.is_file():
        raise FileNotFoundError("The current project and backup must both exist")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != original_hash:
        raise RuntimeError("Current project changed after backup")

    with tempfile.TemporaryDirectory(prefix="td_crowd_motion_", dir=ROOT) as scratch_name:
        scratch = Path(scratch_name)
        work = scratch / "work.toe"
        shutil.copy2(BACKUP, work)
        expanded = toe_tools.expand(work)
        before = hashes(expanded)
        callback = expanded / APP / "track" / "callbacks.text"
        old_code = toe_tools.payload(callback)
        start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
        end = old_code.index("\nimport os\nimport shutil\nimport time\n", start)
        group_source = project.read(project.HERE / "geometry_groups.py")
        new_code = old_code[:start] + group_source + old_code[end:]
        expected_code = project.callback_code()
        if new_code != expected_code:
            raise RuntimeError("Unrelated callback source changed since last build")
        compile(new_code, str(callback), "exec")
        project.set_callback(callback, new_code)

        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("Collapse failed: " + result.stdout + result.stderr)
        verify = scratch / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        if toe_tools.payload(checked / APP / "track" / "callbacks.text") != expected_code:
            raise RuntimeError("Callback changed during TOE round trip")
        after = hashes(checked)
        changed = {path for path in before.keys() | after.keys()
                   if before.get(path) != after.get(path)}
        if changed != {APP / "track" / "callbacks.text"}:
            raise RuntimeError("Unexpected expanded project changes: %r" % changed)
        if sha256(TOE.read_bytes()).digest() != original_hash:
            raise RuntimeError("Current project changed during build")

        staged = ROOT / "crowd_motion_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, TOE)
        finally:
            staged.unlink(missing_ok=True)
    print("Updated:", TOE)
    print("Backup:", BACKUP)
    print("SHA256:", sha256(TOE.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
