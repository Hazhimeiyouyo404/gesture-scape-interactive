# -*- coding: utf-8 -*-
"""Patch the expanded saved TOE and collapse it back to a project file."""

from pathlib import Path
import os
import shutil
import subprocess


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.toe"
OUTPUT = ROOT / "手势交互_手势骨架.4.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"
SCENE = APP + "/scene"
POST = APP + "/post"
ASSETS = {
    "sq": ("tree.png", "leaves.mp3", "树", "geo_square", 1.25, 1.43),
    "ci": ("kite.png", "wind.mp3", "风筝", "geo_circle", 1.12, 1.36),
    "tr": ("bird.png", "birds.mp3", "鸟", "geo_triangle", 0.82, 0.87),
    "ba": ("crowd.png", "crowd.mp3", "人群", "geo_bar", 1.45, 1.19),
}


def main():
    directory = Path(str(OUTPUT) + ".dir")
    toc = Path(str(OUTPUT) + ".toc")
    if directory.is_dir():
        if directory.resolve().parent != ROOT.resolve():
            raise RuntimeError("Unexpected output location")
        shutil.rmtree(directory)
    if toc.exists():
        toc.unlink()
    shutil.copy2(SOURCE, OUTPUT)
    subprocess.run([str(EXPANDER), str(OUTPUT)], check=False)
    if not directory.is_dir():
        raise RuntimeError("toeexpand failed")
    entries = toc.read_text(encoding="utf-8").splitlines()

    def path(rel):
        return directory / rel

    def add(rel, content):
        target = path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
        if rel not in entries:
            entries.insert(entries.index(".application"), rel)

    def write_dat(rel, content):
        target = path(rel + ".text")
        raw = target.read_bytes()
        if len(raw) < 27 or raw[:2] != b"2\n" or raw[2:3] != b"*":
            raise RuntimeError("Unexpected Text DAT header: " + rel)
        payload = content.encode("utf-8")
        target.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)
        written = target.read_bytes()
        if int.from_bytes(written[23:27], "big") != len(written) - 27:
            raise RuntimeError("Text DAT length mismatch: " + rel)
        compile(payload.decode("utf-8"), rel, "exec")

    def remove(prefix):
        for rel in list(entries):
            if rel.startswith(prefix + ".") or rel.startswith(prefix + "/"):
                entries.remove(rel)
                target = path(rel)
                if target.is_file():
                    target.unlink()

    def parm(rel, names):
        target = path(rel + ".parm")
        old = target.read_text(encoding="utf-8") if target.exists() else "?\n?\n"
        rows = old.splitlines()
        if not rows or rows[0] != "?":
            raise RuntimeError("Unexpected parm file: " + rel)
        for name, value in names.items():
            row = name + (" " if str(value).startswith("17 ") else " 0 ") + str(value)
            found = False
            for idx, line in enumerate(rows):
                if line.startswith(name + " "):
                    rows[idx] = row
                    found = True
                    break
            if not found:
                rows.insert(rows.index("?", 1), row)
        add(rel + ".parm", "\n".join(rows) + "\n")

    def node(rel, kind, label, x=0, y=0, input_name=None):
        line = (kind + "\ncomment \"" + label + "\"\n" +
                "tile %s %s 130 90\n" % (x, y) +
                "flags =  render on display on parlanguage 0\n")
        if input_name:
            line += "inputs\n{\n0 \t" + input_name + "\n}\n"
        line += "color 0.67 0.67 0.67 \nend\n"
        add(rel + ".n", line)

    def reader(name, filename, y):
        rel = SCENE + "/image_" + name
        node(rel, "TOP:moviefilein", filename, -700, y)
        parm(rel, {"file": "17 \"\" \"project.folder + '/td_gesture/media/%s'\"" % filename})
        return "/" + rel

    def mat(name, texture=None, color=(1, 1, 1), transparent=False):
        rel = SCENE + "/mat_" + name
        node(rel, "MAT:constant", name, -380, -150)
        settings = {"colorr": color[0], "colorg": color[1], "colorb": color[2], "alpha": 1}
        if texture:
            settings["colormap"] = texture
        if transparent:
            settings.update({"blending": "on", "srcblend": "one", "destblend": "omsa",
                             "depthwriting": "off", "cullface": "neither"})
        parm(rel, settings)
        return "/" + rel

    def grid(rel, width, height):
        node(rel, "SOP:grid", "原图比例平面", 0, 0)
        parm(rel, {"orient": "xy", "sizex": width, "sizey": height,
                   "rows": 2, "cols": 2, "texture": "rowcol"})

    def fixed_geo(name, width, height, x, y, z, material, priority):
        rel = SCENE + "/geo_" + name
        node(rel, "COMP:geo", name, 200, -1100)
        parm(rel, {"tx": x, "ty": y, "tz": z,
                   "material": material, "drawpriority": priority})
        grid(rel + "/image_plane", width, height)

    # The saved callbacks keep the original gesture skeleton and interaction code.
    core = (ROOT / "td_gesture" / "tracker_core.py").read_text(encoding="utf-8")
    td = (ROOT / "td_gesture" / "tracker_td.py").read_text(encoding="utf-8")
    model = str(ROOT / "td_gesture" / "models" / "gesture_recognizer.task")
    td = td.replace('r"__MODEL_PATH__"', repr(model))
    callback = path(APP + "/track/callbacks.text")
    raw = callback.read_bytes()
    marker = raw.index(b"# ==== ")
    write_dat(APP + "/track/callbacks", "# ==== tracker_core.py ====\n" + core + "\n\n" + td)

    paper = reader("paper", "paper.jpeg", 380)
    fit_rel = SCENE + "/paper_fit"
    node(fit_rel, "TOP:fit", "背景等比裁切", -480, 380, "image_paper")
    parm(fit_rel, {"fit": "fitoutside", "outputresolution": "custom",
                   "resolutionw": 1280, "resolutionh": 720, "outputaspect": "resolution"})
    fixed_geo("paper", 10.35, 5.82, 0, 0, -4, mat("paper", "/" + fit_rel), 10)

    grass = reader("grass", "grass.png", 260)
    fixed_geo("grass", 6, 1.18, 0, -1.34, -1.2,
              mat("grass", grass, transparent=True), 5)

    for key, (filename, audio, label, geo_name, width, height) in ASSETS.items():
        texture = reader(key, filename, 140 - 120 * list(ASSETS).index(key))
        material = mat("image_" + key, texture, transparent=True)
        rel = SCENE + "/" + geo_name
        old_grid = "box1" if key in ("sq", "ba") else "tube1"
        remove(rel + "/" + old_grid)
        grid(rel + "/image_plane", width, height)
        parm(rel, {"material": material, "drawpriority": 2})
        initial = {"sq": (-1.10, -0.08), "ci": (0.95, 0.50),
                   "tr": (-0.15, 0.65), "ba": (0.65, -0.60)}[key]
        defaults = {"tx": initial[0], "ty": initial[1], "tz": -0.6,
                    "rz": 0, "sx": 1, "sy": 1, "sz": 1}
        geo_parm = path(rel + ".parm")
        rows = geo_parm.read_text(encoding="utf-8").splitlines()
        tracker = "/project1/gesture_app/track/tracker"
        def channel_expr(suffix, default):
            name = key + "_" + suffix
            return "next((c[0] for c in op(%r).chans() if c.name == %r), %r)" % (
                tracker, name, default)
        valid = channel_expr("sx", 0) + " > 0.001"
        for channel, default in defaults.items():
            expression = channel_expr(channel, default) + " if %s else %s" % (valid, default)
            prefix = channel + " "
            for idx, row in enumerate(rows):
                if row.startswith(prefix):
                    rows[idx] = "%s 17 %s %s" % (channel, default, expression)
                    break
            else:
                raise RuntimeError("Missing geometry channel %s.%s" % (geo_name, channel))
        add(rel + ".parm", "\n".join(rows) + "\n")
        current = path(rel + ".n").read_text(encoding="utf-8")
        current = current.replace("方形 · 可操控", "树 · 可操控").replace(
            "圆形 · 可操控", "风筝 · 可操控").replace(
            "三角形 · 可操控", "鸟 · 可操控").replace(
            "长条 · 可操控", "人群 · 可操控")
        add(rel + ".n", current)
        audio_rel = APP + "/audio/audio_" + key
        audio_path = os.path.join(os.environ.get("LOCALAPPDATA", "C:/Users/Yawen/AppData/Local"),
                                  "TDGestureAudio", key + ".mp3")
        audio_path = audio_path.replace("\\", "/")
        audio_parm = path(audio_rel + ".parm").read_text(encoding="utf-8")
        rows = audio_parm.splitlines()
        rows = [("file 16 " + audio_path + " app.samplesFolder+'/Audio/JeremyCaulfield_www.dumb-unit.com.mp3'")
                if line.startswith("file ") else line for line in rows]
        add(audio_rel + ".parm", "\n".join(rows) + "\n")
        add(audio_rel + ".n", path(audio_rel + ".n").read_text(encoding="utf-8").replace(
            key + ".wav", audio))
        remove(SCENE + "/mat_" + key)

    for geo_name, old_mat, color in (
        ("geo_joints", "mat_joint", (0.09, 0.13, 0.14)),
        ("geo_bones", "mat_bone", (0.11, 0.16, 0.17)),
        ("geo_fx", "mat_fx", (0.23, 0.29, 0.26)),
        ("geo_trail", "mat_trail", (0.38, 0.42, 0.38)),
    ):
        parm(SCENE + "/" + geo_name,
             {"material": mat("ink_" + geo_name, color=color), "drawpriority": 0})
        remove(SCENE + "/" + old_mat)
    remove(SCENE + "/geo_dots")
    remove(SCENE + "/mat_dot")
    remove(POST + "/bloom")
    title_n = path(POST + "/hud_title.n").read_text(encoding="utf-8")
    add(POST + "/hud_title.n", title_n.replace("0 \tbloom", "0 \trender"))
    parm(POST + "/hud_title", {"text": '"GESTURE LANDSCAPE"',
                               "fontcolorr": 0.15, "fontcolorg": 0.18, "fontcolorb": 0.16})
    parm(POST + "/hud_gesture", {"fontcolorr": 0.10, "fontcolorg": 0.14, "fontcolorb": 0.14})
    parm(POST + "/hud_info", {"fontcolorr": 0.25, "fontcolorg": 0.27, "fontcolorb": 0.24})
    geos = ["geo_paper", "geo_grass", "geo_square", "geo_circle",
            "geo_triangle", "geo_bar", "geo_trail", "geo_fx", "geo_bones", "geo_joints"]
    render = POST + "/render"
    parm(render, {"geometry": '"' + " ".join("/" + SCENE + "/" + g for g in geos) + '"',
                  "transparency": "sortedblending"})

    script = '''APP = "/project1/gesture_app"

def onKey(dat, key, character, alt, lAlt, rAlt, ctrl, lCtrl, rCtrl,
          shift, lShift, rShift, time, state):
    if not state:
        return
    try:
        if key == "2":
            geo = op(APP + "/scene/geo_bones")
            geo.render = not geo.render
        elif key == "0":
            op(APP + "/track/reset_flag").text = "1"
        elif key == "3":
            out = op(APP + "/audio/audio_out")
            out.par.volume = 0.0 if out.par.volume.eval() > 0.01 else 0.6
    except Exception:
        pass
'''
    write_dat(APP + "/keys_code", script)
    add(APP + "/track/reset_flag.n",
        path(APP + "/track/reset_flag.n").read_text(encoding="utf-8").replace(
            "方块重置标记", "贴图重置标记"))

    toc.write_bytes(("\n".join(entries) + "\n").encode("utf-8"))
    subprocess.run([str(COLLAPSER), str(OUTPUT)], check=False)
    if not OUTPUT.is_file() or OUTPUT.stat().st_size < 1000:
        raise RuntimeError("toecollapse failed")
    print("Saved", OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    main()
