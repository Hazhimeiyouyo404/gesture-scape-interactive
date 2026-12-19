# -*- coding: utf-8 -*-
"""Make image scale audibility stronger and limit the four-track mix."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.9.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.9_音量曲线调整前_20261204.toe"
OUTPUT = ROOT / "手势交互_手势骨架.10.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected exactly one %s occurrence; found %d" %
                         (label, data.count(old)))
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

    with tempfile.TemporaryDirectory(prefix="td_gesture_audio_v10_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(SOURCE, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")
        entries = toc.read_text(encoding="utf-8").splitlines()

        def file(rel):
            return directory / rel

        callback = file(APP + "/track/callbacks.text")
        header, code = read_dat(callback)
        edits = (
            ("AUDIO_GAIN_MIN = 0.055", "AUDIO_GAIN_MIN = 0.02"),
            ("AUDIO_GAIN_MAX = 0.27", "AUDIO_GAIN_MAX = 0.66"),
            ("AUDIO_GAIN_IDLE_MAX = 0.22", "AUDIO_GAIN_IDLE_MAX = 0.55"),
            ("AUDIO_GAIN_PER_SCALE = 0.1375", "AUDIO_GAIN_LINEAR = 0.275"),
            ("AUDIO_ACTIVE_BOOST = 1.23", "AUDIO_GAIN_QUADRATIC = 0.255\n"
             "AUDIO_ACTIVE_BOOST = 1.2"),
            ("gain = _clamp(AUDIO_GAIN_MIN + AUDIO_GAIN_PER_SCALE * (uniform - SCALE_RANGE[0]),\n"
             "                  AUDIO_GAIN_MIN, AUDIO_GAIN_IDLE_MAX)",
             "size = _clamp((uniform - SCALE_RANGE[0]) /\n"
             "                  (SCALE_RANGE[1] - SCALE_RANGE[0]), 0.0, 1.0)\n"
             "    gain = _clamp(AUDIO_GAIN_MIN + AUDIO_GAIN_LINEAR * size +\n"
             "                  AUDIO_GAIN_QUADRATIC * size * size,\n"
             "                  AUDIO_GAIN_MIN, AUDIO_GAIN_IDLE_MAX)"),
        )
        for old, new in edits:
            code = replace_once(code, old, new, "embedded audio mapping")
        write_dat(callback, header, code)

        audio = APP + "/audio"
        limiter = audio + "/audio_limiter"
        if limiter + ".n" in entries:
            raise ValueError("Limiter node already exists")
        node_text = (
            "CHOP:audiodynamics\n"
            "comment \"Mix peak limiter\"\n"
            "tile 650 200 130 90\n"
            "flags =  parlanguage 0\n"
            "inputs\n{\n0 \taudio_mix\n}\n"
            "color 0.67 0.67 0.67 \nend\n"
        )
        file(limiter + ".n").write_text(node_text, encoding="utf-8", newline="\n")
        entries.insert(entries.index(".application"), limiter + ".n")
        file(limiter + ".parm").write_text(
            "?\nenablecompressor 0 off\nenablelimiter 0 on\n"
            "thresholdlimiter 0 -1\n?\n",
            encoding="utf-8", newline="\n")
        entries.insert(entries.index(".application"), limiter + ".parm")

        audio_out = file(audio + "/audio_out.n")
        audio_out.write_bytes(replace_once(
            audio_out.read_bytes(), b"0 \taudio_mix", b"0 \taudio_limiter",
            "Audio Device Out input"))

        diagnostic = file(APP + "/diagnose_layers.text")
        header, code = read_dat(diagnostic)
        code = replace_once(code, "diagnostics v9", "diagnostics v10", "diagnostic version")
        marker = "print('audio output volume', value(op(BASE + '/audio/audio_out'), 'volume'))"
        extra = (
            "limiter = op(BASE + '/audio/audio_limiter')\n"
            "print('audio limiter', 'enabled', value(limiter, 'enablelimiter'),\n"
            "      'threshold dB', value(limiter, 'thresholdlimiter'),\n"
            "      'errors', limiter.errors() if limiter else 'MISSING')\n"
        )
        code = replace_once(code, marker, marker + "\n" + extra, "limiter diagnostic")
        write_dat(diagnostic, header, code)

        variables = file("local/set_variables.table")
        variables.write_bytes(replace_once(
            variables.read_bytes(), SOURCE.name.encode("utf-8"),
            OUTPUT.name.encode("utf-8"), "project name"))

        toc.write_text("\n".join(entries) + "\n", encoding="utf-8", newline="\n")
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, OUTPUT)
    print("Saved", OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    main()
