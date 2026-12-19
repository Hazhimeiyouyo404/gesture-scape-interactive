# -*- coding: utf-8 -*-
"""Place the working paper TOP behind the transparent gesture render."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.7.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.7_背景合成前_20261204.toe"
OUTPUT = ROOT / "手势交互_手势骨架.8.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"
SCENE = APP + "/scene"
POST = APP + "/post"


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected exactly one %s reference" % label)
    return data.replace(old, new)


def main():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    if not SOURCE.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Source project and backup are required")
    if sha256(SOURCE.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Source project changed after backup")

    with tempfile.TemporaryDirectory(prefix="td_gesture_composite_") as temp:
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

        def add(rel, content):
            target = file(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
            if rel not in entries:
                entries.insert(entries.index(".application"), rel)

        def set_parms(rel, updates):
            target = file(rel + ".parm")
            rows = target.read_text(encoding="utf-8").splitlines() if target.exists() else ["?", "?"]
            if rows[0] != "?" or rows[-1] != "?":
                raise ValueError("Unexpected parameter format: " + rel)
            for name, raw in updates.items():
                line = name + " " + raw
                for index, old in enumerate(rows):
                    if old.startswith(name + " "):
                        rows[index] = line
                        break
                else:
                    rows.insert(-1, line)
            add(rel + ".parm", "\n".join(rows) + "\n")

        def node(rel, kind, comment, x, y, inputs=()):
            lines = [kind, 'comment "%s"' % comment,
                     "tile %s %s 130 90" % (x, y),
                     "flags =  render on display on parlanguage 0"]
            if inputs:
                lines += ["inputs", "{"]
                lines += ["%d \t%s" % (index, name)
                          for index, name in enumerate(inputs)]
                lines += ["}"]
            lines += ["color 0.67 0.67 0.67 ", "end", ""]
            add(rel + ".n", "\n".join(lines))

        # The paper TOP is valid, but the camera-aligned paper geometry is black
        # in the saved renderer. Composite the TOP after rendering instead.
        render = POST + "/render"
        render_parms = file(render + ".parm").read_text(encoding="utf-8")
        geo_paper = "/" + SCENE + "/geo_paper "
        if render_parms.count(geo_paper) != 1:
            raise ValueError("Expected paper once in the Render TOP geometry list")
        render_parms = render_parms.replace(geo_paper, "")
        add(render + ".parm", render_parms)
        set_parms(render, {"bgcolora": "0 0"})
        set_parms(SCENE + "/cam3d", {"bgcolora": "0 0"})
        set_parms(SCENE + "/paper_fit", {"bgcolora": "0 1"})

        background = POST + "/background_select"
        node(background, "TOP:select", "paper background", 70, 320)
        set_parms(background, {"top": "0 /" + SCENE + "/paper_fit"})

        composite = POST + "/layer_background"
        node(composite, "TOP:over", "art over paper", 250, 220,
             ("render", "background_select"))
        set_parms(composite, {
            "size": "0 input2",
            "prefit": "0 fill",
            "outputresolution": "0 custom",
            "resolutionw": "0 1280",
            "resolutionh": "0 720",
        })

        title = POST + "/hud_title.n"
        title_data = file(title).read_bytes()
        file(title).write_bytes(replace_once(
            title_data, b"0 \trender", b"0 \tlayer_background", "HUD input"))

        diagnostic = file(APP + "/diagnose_layers.text")
        raw = diagnostic.read_bytes()
        if len(raw) < 27 or int.from_bytes(raw[23:27], "big") != len(raw) - 27:
            raise ValueError("Unexpected diagnostic DAT format")
        code = raw[27:].decode("utf-8")
        code = replace_once(
            code, "diagnostics v7", "diagnostics v8", "diagnostic version")
        code = replace_once(
            code,
            "'/scene/image_ba', '/post/render', '/post/out'",
            "'/scene/image_ba', '/post/render', '/post/background_select',\n"
            "             '/post/layer_background', '/post/out'",
            "diagnostic TOP list",
        )
        code = replace_once(
            code,
            "print('background decoded size', decoded, 'expected', (1329, 1774))\n"
            "print('background decode OK', decoded == (1329, 1774))",
            "print('background decoded size', decoded, 'valid',\n"
            "      decoded is not None and min(decoded) >= 512)",
            "background decode check",
        )
        code = replace_once(
            code,
            "print('render geometry', value(render, 'geometry'))",
            "print('render geometry', value(render, 'geometry'))\n"
            "layer = op(BASE + '/post/layer_background')\n"
            "print('background composite inputs',\n"
            "      [n.path for n in layer.inputs] if layer else 'MISSING')",
            "composite diagnostic",
        )
        compile(code, str(diagnostic), "exec")
        payload = code.encode("utf-8")
        diagnostic.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)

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
