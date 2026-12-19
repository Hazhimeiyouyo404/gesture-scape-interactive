# -*- coding: utf-8 -*-
"""Add two hand-following circular reveal windows to project version 10."""

import ast
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_双手圆形遮罩前_20261205.toe"
TD_SOURCE = Path(__file__).with_name("tracker_td.py")
SHADER_SOURCE = Path(__file__).with_name("reveal_mask.frag")
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")
POST = Path("project1/gesture_app/post")


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected one %s, found %d" % (label, data.count(old)))
    return data.replace(old, new, 1)


def read_dat(path):
    raw = path.read_bytes()
    if len(raw) < 27 or raw[:3] != b"2\n*":
        raise ValueError("Unexpected DAT header: " + str(path))
    if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
        raise ValueError("DAT payload length mismatch: " + str(path))
    return raw[:23], raw[27:].decode("utf-8")


def write_dat(path, header, code):
    payload = code.encode("utf-8")
    path.write_bytes(header + len(payload).to_bytes(4, "big") + payload)


def source_function(name):
    source = TD_SOURCE.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    matches = [node for node in ast.parse(source).body
               if isinstance(node, ast.FunctionDef) and node.name == name]
    if len(matches) != 1:
        raise ValueError("Expected one source function " + name)
    node = matches[0]
    return "".join(lines[node.lineno - 1:node.end_lineno])


def update_callback(path):
    header, code = read_dat(path)
    source = TD_SOURCE.read_text(encoding="utf-8")
    definitions = source.split("REVEAL_CHANS = ", 1)[1].split("\n\n", 1)[0]
    code = replace_once(code, 'DOT_CHANS = ("d_tx", "d_ty", "d_tz", "d_s", "d_active")\n',
                        'DOT_CHANS = ("d_tx", "d_ty", "d_tz", "d_s", "d_active")\n'
                        + "REVEAL_CHANS = " + definitions + "\n", "reveal channels")
    code = replace_once(code, "+ AUDIO_CHANS + TRAIL_CHANS + DOT_CHANS)",
                        "+ AUDIO_CHANS + TRAIL_CHANS + DOT_CHANS + REVEAL_CHANS)",
                        "all channels")
    code = replace_once(code, "def _cook(scriptOp):",
                        source_function("_palm_screen_uv") + "\n\n\ndef _cook(scriptOp):",
                        "palm projection helper")
    start = source.index("    revealdata = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32)")
    end = source.index("    data = dict(joint)", start)
    code = replace_once(code, "    data = dict(joint)",
                        source[start:end] + "    data = dict(joint)", "reveal frame data")
    code = replace_once(code, "    data.update(dotdata)\n",
                        "    data.update(dotdata)\n    data.update(revealdata)\n",
                        "reveal channel output")
    compile(code, str(path), "exec")
    write_dat(path, header, code)


def add_post_nodes(directory, toc_path):
    post = directory / POST
    out_path = post / "out.n"
    out = out_path.read_text(encoding="utf-8")
    out = replace_once(out, "0 \tlayer_background", "0 \thand_reveal", "post output")
    out_path.write_text(out, encoding="utf-8")

    node = ("TOP:glslmulti\n"
            "comment \"hand reveal: two 450px windows\"\n"
            "tile 720 220 130 90\n"
            "flags =  parlanguage 0\n"
            "inputs\n{\n0 \tlayer_background\n}\n"
            "color 0.67 0.67 0.67 \nend\n")
    (post / "hand_reveal.n").write_text(node, encoding="utf-8")
    parm = ["?", "pixeldat 0 hand_reveal_shader"]
    for slot in range(2):
        parm.append("vec%dname 0 uHand%d" % (slot, slot))
        for axis, component, default in (("x", "x", "0.5"),
                                         ("y", "y", "0.5"),
                                         ("a", "z", "0")):
            expr = "op('/project1/gesture_app/track/tracker')['reveal%d_%s'][0]" % (slot, axis)
            parm.append("vec%dvalue%s 17 %s %s" % (slot, component, default, expr))
    parm.extend(("outputresolution 0 useinput", "?", ""))
    (post / "hand_reveal.parm").write_text("\n".join(parm), encoding="utf-8")

    shader_node = ("DAT:text\n"
                   "comment \"circular reveal pixel shader\"\n"
                   "tile 720 90 130 90\n"
                   "flags =  parlanguage 0\n"
                   "color 0.67 0.67 0.67 \n"
                   "dock hand_reveal\nend\n")
    (post / "hand_reveal_shader.n").write_text(shader_node, encoding="utf-8")
    (post / "hand_reveal_shader.parm").write_text("?\nlanguage 0 glsl\nextension 0 glsl\n?\n", encoding="utf-8")
    reference = (directory / CALLBACK).read_bytes()[:23]
    write_dat(post / "hand_reveal_shader.text", reference,
              SHADER_SOURCE.read_text(encoding="utf-8"))

    toc = toc_path.read_bytes()
    if not toc.endswith(b"\n"):
        raise ValueError("Unexpected TOC line ending")
    for name in ("hand_reveal.n", "hand_reveal.parm", "hand_reveal_shader.n",
                 "hand_reveal_shader.parm", "hand_reveal_shader.text"):
        rel = (POST / name).as_posix()
        encoded = rel.encode("ascii")
        if encoded in toc:
            raise ValueError("TOC already contains " + rel)
        toc += encoded + b"\n"
    toc_path.write_bytes(toc)


def verify(directory):
    post = directory / POST
    out = (post / "out.n").read_text(encoding="utf-8")
    reveal = (post / "hand_reveal.n").read_text(encoding="utf-8")
    parm = (post / "hand_reveal.parm").read_text(encoding="utf-8")
    if "0 \thand_reveal" not in out or "0 \tlayer_background" not in reveal:
        raise ValueError("Post output chain is incomplete")
    for slot in range(2):
        for axis in ("x", "y", "a"):
            if "['reveal%d_%s'][0]" % (slot, axis) not in parm:
                raise ValueError("Missing hand uniform expression")
    _, code = read_dat(directory / CALLBACK)
    compile(code, str(directory / CALLBACK), "exec")
    for token in ("REVEAL_CHANS =", "def _palm_screen_uv(",
                  "data.update(revealdata)"):
        if code.count(token) != 1:
            raise ValueError("Missing callback code: " + token)
    _, shader = read_dat(post / "hand_reveal_shader.text")
    if shader != SHADER_SOURCE.read_text(encoding="utf-8"):
        raise ValueError("Shader DAT differs from shader source")


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project 10 changed since the backup")

    with tempfile.TemporaryDirectory(prefix="td_gesture_hand_reveal_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand did not create its output")
        update_callback(directory / CALLBACK)
        add_post_nodes(directory, toc)
        verify(directory)

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse did not create a project")
        check_toe = Path(temp) / "check.toe"
        shutil.copy2(toe, check_toe)
        subprocess.run([str(EXPANDER), str(check_toe)], check=False)
        check_dir = Path(str(check_toe) + ".dir")
        if not check_dir.is_dir():
            raise RuntimeError("Updated project did not re-expand")
        verify(check_dir)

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
