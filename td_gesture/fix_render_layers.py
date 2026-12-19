# -*- coding: utf-8 -*-
"""Build the layered image composite from the saved gesture project."""

from pathlib import Path
import math
import shutil
import struct
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.4.toe"
OUTPUT = ROOT / "手势交互_手势骨架.5.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"
POST = APP + "/post"
SCENE = APP + "/scene"
MEDIA = ROOT / "td_gesture" / "media"
RES_W, RES_H = 1280, 720
CAM_Z, CAM_Y, VERTICAL_FOV = 3.5, 0.05, 42.0

# filename, native world size, initial world position, world Z
ART = {
    "grass": ("grass.png", 6.0, 1.18, 0.0, -1.34, -1.2),
    "sq": ("tree.png", 1.25, 1.43, -1.10, -0.08, -0.6),
    "ci": ("kite.png", 1.12, 1.36, 0.95, 0.50, -0.6),
    "tr": ("bird.png", 0.82, 0.87, -0.15, 0.65, -0.6),
    "ba": ("crowd.png", 1.45, 1.19, 0.65, -0.60, -0.6),
}


def png_size(path):
    with path.open("rb") as source:
        header = source.read(24)
    if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("Not a PNG: %s" % path)
    return struct.unpack(">II", header[16:24])


def pixels_per_world(z):
    return RES_H / (2 * (CAM_Z - z) * math.tan(math.radians(VERTICAL_FOV / 2)))


def channel_expr(key, suffix, default):
    tracker = "/" + APP + "/track/tracker"
    name = key + "_" + suffix
    return "next((c[0] for c in op(%r).chans() if c.name == %r), %r)" % (
        tracker, name, default)


def main(replace=False):
    if OUTPUT.exists() and not replace:
        raise FileExistsError("Output already exists: %s" % OUTPUT)
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)
    for filename, *_ in ART.values():
        if not (MEDIA / filename).is_file():
            raise FileNotFoundError(MEDIA / filename)
    if not (MEDIA / "paper.jpeg").is_file():
        raise FileNotFoundError(MEDIA / "paper.jpeg")

    with tempfile.TemporaryDirectory(prefix="td_gesture_layers_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(SOURCE, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand did not produce a directory and TOC")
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
                raise ValueError("Unexpected parameter format: %s" % rel)
            for name, raw in updates.items():
                line = name + " " + raw
                for index, old in enumerate(rows):
                    if old.startswith(name + " "):
                        rows[index] = line
                        break
                else:
                    rows.insert(-1, line)
            add(rel + ".parm", "\n".join(rows) + "\n")

        def node(rel, kind, label, x, y, inputs=()):
            lines = [kind, 'comment "%s"' % label, "tile %s %s 130 90" % (x, y),
                     "flags =  render on display on parlanguage 0"]
            if inputs:
                lines += ["inputs", "{"]
                lines += ["%d \t%s" % (index, name) for index, name in enumerate(inputs)]
                lines += ["}"]
            lines += ["color 0.67 0.67 0.67 ", "end", ""]
            add(rel + ".n", "\n".join(lines))

        def movie(name, filename, x, y):
            rel = POST + "/" + name
            node(rel, "TOP:moviefilein", filename, x, y)
            set_parms(rel, {
                "file": "17 \"\" \"project.folder + '/td_gesture/media/%s'\"" % filename,
            })
            return name

        def fit(name, source, mode, x, y):
            rel = POST + "/" + name
            node(rel, "TOP:fit", name, x, y, (source,))
            set_parms(rel, {
                "fit": "0 " + mode,
                "bgcolora": "0 0",
                "outputresolution": "0 custom",
                "resolutionw": "0 1280",
                "resolutionh": "0 720",
                "outputaspect": "0 resolution",
            })
            return name

        def over(name, foreground, background, x, y):
            rel = POST + "/" + name
            node(rel, "TOP:over", name, x, y, (foreground, background))
            set_parms(rel, {
                "size": "0 input2",
                "prefit": "0 fill",
                "outputresolution": "0 custom",
                "resolutionw": "0 1280",
                "resolutionh": "0 720",
            })
            return name

        background_file = movie("background_file", "paper.jpeg", -850, 500)
        background = fit("background_cover", background_file, "fitoutside", -650, 500)
        previous = background

        for index, (key, spec) in enumerate(ART.items()):
            filename, world_w, world_h, init_x, init_y, z = spec
            source_w, source_h = png_size(MEDIA / filename)
            fit_factor = min(RES_W / source_w, RES_H / source_h)
            ppu = pixels_per_world(z)
            base_sx = world_w * ppu / (source_w * fit_factor)
            base_sy = world_h * ppu / (source_h * fit_factor)
            row_y = 380 - index * 190
            raw = movie("art_file_" + key, filename, -850, row_y)
            fitted = fit("art_fit_" + key, raw, "fitbest", -650, row_y)
            transformed = "art_transform_" + key
            rel = POST + "/" + transformed
            node(rel, "TOP:transform", transformed, -450, row_y, (fitted,))
            if key == "grass":
                x_pos, y_pos, rotation = "0", repr((init_y - CAM_Y) * ppu), "0"
                scale_x, scale_y = repr(base_sx), repr(base_sy)
            else:
                valid = "(%s) > 0.001" % channel_expr(key, "sx", 0)

                def live_or_default(suffix, default):
                    return "(%s if %s else %r)" % (
                        channel_expr(key, suffix, default), valid, default)

                x_pos = "(%s) * %.12g" % (live_or_default("tx", init_x), ppu)
                y_pos = "(%s - %.12g) * %.12g" % (
                    live_or_default("ty", init_y), CAM_Y, ppu)
                rotation = live_or_default("rz", 0)
                scale_x = "(%s) * %.12g" % (live_or_default("sx", 1), base_sx)
                scale_y = "(%s) * %.12g" % (live_or_default("sy", 1), base_sy)
            set_parms(rel, {
                "xord": "0 srt",
                "tunit": "0 pixels",
                "tx": "17 %s %s" % (init_x * ppu, x_pos),
                "ty": "17 %s %s" % ((init_y - CAM_Y) * ppu, y_pos),
                "rotate": "17 0 " + rotation,
                "sx": "17 %s %s" % (base_sx, scale_x),
                "sy": "17 %s %s" % (base_sy, scale_y),
                "punit": "0 fraction",
                "px": "0 0.5",
                "py": "0 0.5",
                "bgcolora": "0 0",
                "outputresolution": "0 custom",
                "resolutionw": "0 1280",
                "resolutionh": "0 720",
            })
            previous = over("layer_" + key, transformed, previous, -150, row_y)

        # The render now contains only the hand skeleton and its existing trails.
        render = POST + "/render"
        skeleton_geos = ("geo_trail", "geo_fx", "geo_bones", "geo_joints")
        set_parms(render, {
            "geometry": "0 \"%s\"" % " ".join("/" + SCENE + "/" + g for g in skeleton_geos),
            "bgcolora": "0 0",
            "premultrgbbyalpha": "0 1",
        })
        set_parms(SCENE + "/cam3d", {"bgcolora": "0 0"})
        previous = over("layer_skeleton", "render", previous, 90, 120)
        title = POST + "/hud_title.n"
        title_text = file(title).read_text(encoding="utf-8")
        if "0 \trender" not in title_text:
            raise ValueError("Unexpected HUD connection")
        add(title, title_text.replace("0 \trender", "0 \t" + previous))

        toc.write_text("\n".join(entries) + "\n", encoding="utf-8", newline="\n")
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse produced an invalid project")
        if OUTPUT.exists() and not replace:
            raise FileExistsError("Output appeared during build: %s" % OUTPUT)
        shutil.copy2(toe, OUTPUT)
        print("Saved", OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    main(replace="--replace" in sys.argv[1:])
