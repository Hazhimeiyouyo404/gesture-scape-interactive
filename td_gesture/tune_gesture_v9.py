# -*- coding: utf-8 -*-
"""Tune image gesture limits and audio response in the saved project."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.8.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.8_微调前_20261204.toe"
OUTPUT = ROOT / "手势交互_手势骨架.9.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"


def replace_once(data, old, new, name):
    if data.count(old) != 1:
        raise ValueError("Expected one %s occurrence, found %s" % (name, data.count(old)))
    return data.replace(old, new)


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected DAT header: " + str(path))
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("DAT length mismatch: " + str(path))
    return raw[:23], raw[27:].decode("utf-8")


def write_dat(path, header, code):
    compile(code, str(path), "exec")
    payload = code.encode("utf-8")
    path.write_bytes(header + len(payload).to_bytes(4, "big") + payload)


def main():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    if not SOURCE.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Source project and backup are required")
    if sha256(SOURCE.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Source project changed after backup")

    core = (ROOT / "td_gesture" / "tracker_core.py").read_text(encoding="utf-8")
    updates = (
        ("SCALE_RANGE = (0.25, 4.00)", "SCALE_RANGE = (0.60, 1.80)"),
        ("STRETCH_RANGE = (0.35, 2.80)", "STRETCH_RANGE = (0.70, 1.50)"),
        ("AUDIO_CUTOFF_BASE = 1600.0", "AUDIO_CUTOFF_BASE = 1800.0"),
        ("AUDIO_CUTOFF_POW = 1.8", "AUDIO_CUTOFF_POW = 3.0"),
        ("AUDIO_CUTOFF_RANGE = (200.0, 16000.0)",
         "AUDIO_CUTOFF_RANGE = (617.4, 6075.0)"),
        ("AUDIO_GAIN_BASE = 0.04", "AUDIO_GAIN_MIN = 0.055"),
        ("AUDIO_GAIN_SCALE = 0.26", "AUDIO_GAIN_PER_SCALE = 0.1375"),
        ("AUDIO_GAIN_MIN = 0.03", "AUDIO_GAIN_IDLE_MAX = 0.22"),
        ("AUDIO_GAIN_MAX = 0.30", "AUDIO_GAIN_MAX = 0.27"),
        ("AUDIO_ACTIVE_BOOST = 1.5", "AUDIO_ACTIVE_BOOST = 1.23"),
        ("AUDIO_GAIN_BASE + AUDIO_GAIN_SCALE * uniform / 4.0",
         "AUDIO_GAIN_MIN + AUDIO_GAIN_PER_SCALE * (uniform - SCALE_RANGE[0])"),
        ("AUDIO_GAIN_MIN, AUDIO_GAIN_MAX)\n    if is_active:",
         "AUDIO_GAIN_MIN, AUDIO_GAIN_IDLE_MAX)\n    if is_active:"),
    )
    for _, new in updates:
        if new not in core:
            raise ValueError("External tracker core is missing " + new)

    with tempfile.TemporaryDirectory(prefix="td_gesture_tuning_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(SOURCE, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")

        callback = directory / APP / "track/callbacks.text"
        header, code = read_dat(callback)
        for old, new in updates:
            code = replace_once(code, old, new, "tracker constant or formula")
        write_dat(callback, header, code)

        output_parms = directory / APP / "audio/audio_out.parm"
        output_parms.write_bytes(replace_once(
            output_parms.read_bytes(), b"volume 0 0.6", b"volume 0 1", "output volume"))

        keys = directory / APP / "keys_code.text"
        header, code = read_dat(keys)
        code = replace_once(
            code, "out.par.volume.eval() > 0.01 else 0.6",
            "out.par.volume.eval() > 0.01 else 1.0", "mute restore volume")
        write_dat(keys, header, code)

        diagnostic = directory / APP / "diagnose_layers.text"
        header, code = read_dat(diagnostic)
        code = replace_once(code, "diagnostics v8", "diagnostics v9", "diagnostic version")
        marker = "tracker = op(BASE + '/track/tracker')"
        extra = (
            "print('audio output volume', value(op(BASE + '/audio/audio_out'), 'volume'))\n"
            "for audio_key in ('sq', 'ci', 'tr', 'ba'):\n"
            "    print('audio', audio_key, 'gain',\n"
            "          round(float(tracker[audio_key + '_gain'][0]), 4),\n"
            "          'cutoff', round(float(tracker[audio_key + '_cutoff'][0]), 1))\n"
            "print('gesture limits', (0.60, 1.80), (0.70, 1.50))\n"
        )
        code = replace_once(code, marker, marker + "\n" + extra, "diagnostic insertion")
        write_dat(diagnostic, header, code)

        variables = directory / "local/set_variables.table"
        variables.write_bytes(replace_once(
            variables.read_bytes(), SOURCE.name.encode("utf-8"),
            OUTPUT.name.encode("utf-8"), "project name"))

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, OUTPUT)
    print("Saved", OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    main()
