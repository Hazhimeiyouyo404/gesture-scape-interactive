# -*- coding: utf-8 -*-
"""Repair audio directly in gesture project version 10."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_无声修复前_20261204.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected one %s occurrence, found %d" %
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
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Version 10 and its verified backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Version 10 changed after the backup was made")

    with tempfile.TemporaryDirectory(prefix="td_gesture_repair_audio_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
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
            ("AUDIO_GAIN_MIN = 0.02", "AUDIO_GAIN_MIN = 0.06"),
            ("AUDIO_GAIN_MAX = 0.66", "AUDIO_GAIN_MAX = 0.65"),
            ("AUDIO_GAIN_IDLE_MAX = 0.55", "AUDIO_GAIN_IDLE_MAX = 0.62"),
            ("AUDIO_GAIN_LINEAR = 0.275", "AUDIO_GAIN_LINEAR = 0.40"),
            ("AUDIO_GAIN_QUADRATIC = 0.255", "AUDIO_GAIN_QUADRATIC = 0.16"),
            ("AUDIO_ACTIVE_BOOST = 1.2", "AUDIO_ACTIVE_BOOST = 1.15"),
        )
        for old, new in edits:
            code = replace_once(code, old, new, "embedded gain curve")
        write_dat(callback, header, code)

        audio = APP + "/audio"
        for rel in (audio + "/audio_limiter.n", audio + "/audio_limiter.parm"):
            if rel not in entries:
                raise ValueError("Missing limiter project entry: " + rel)
            entries.remove(rel)
            path = file(rel)
            if path.exists():
                path.unlink()

        output_node = file(audio + "/audio_out.n")
        output_node.write_bytes(replace_once(
            output_node.read_bytes(), b"0 \taudio_limiter", b"0 \taudio_mix",
            "Audio Device Out input"))
        output_parms = file(audio + "/audio_out.parm")
        raw = output_parms.read_bytes()
        if b"clampoutput " in raw:
            raw = replace_once(raw, b"clampoutput 0 off", b"clampoutput 0 on",
                               "output clamp setting")
        else:
            raw = replace_once(raw, b"volume 0 1", b"volume 0 1\nclampoutput 0 on",
                               "output clamp insertion")
        output_parms.write_bytes(raw)

        diagnostic = file(APP + "/diagnose_layers.text")
        header, code = read_dat(diagnostic)
        marker = (
            "limiter = op(BASE + '/audio/audio_limiter')\n"
            "print('audio limiter', 'enabled', value(limiter, 'enablelimiter'),\n"
            "      'threshold dB', value(limiter, 'thresholdlimiter'),\n"
            "      'errors', limiter.errors() if limiter else 'MISSING')"
        )
        replacement = (
            "mix = op(BASE + '/audio/audio_mix')\n"
            "audio_out = op(BASE + '/audio/audio_out')\n"
            "print('audio path', [n.path for n in audio_out.inputs] if audio_out else 'MISSING')\n"
            "print('audio output clamp', value(audio_out, 'clampoutput'))"
        )
        code = replace_once(code, marker, replacement, "audio diagnostics")
        write_dat(diagnostic, header, code)

        toc.write_text("\n".join(entries) + "\n", encoding="utf-8", newline="\n")
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, PROJECT)
    print("Updated", PROJECT, PROJECT.stat().st_size)


if __name__ == "__main__":
    main()
