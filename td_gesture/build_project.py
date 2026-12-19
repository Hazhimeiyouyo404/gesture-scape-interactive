# -*- coding: utf-8 -*-
r"""
手势骨架 · TouchDesigner 工程构建脚本
=====================================

用法：在 TouchDesigner 里按 Alt+T 打开 Textport，粘贴并回车：

    exec(open(r"E:\学校\作业\新媒体交互设计\td_gesture\build_project.py", encoding="utf-8").read())

脚本会在当前工程里新建 /project1/gesture_app，搭好全部节点，
然后另存为 手势交互_手势骨架.toe（原 手势交互.toe 不会被改动）。
"""

import math
import os

PROJECT_DIR = r"E:\学校\作业\新媒体交互设计"
TD_DIR = os.path.join(PROJECT_DIR, "td_gesture")
MODEL_PATH = os.path.join(TD_DIR, "models", "gesture_recognizer.task")
OUT_TOE = os.path.join(PROJECT_DIR, "手势交互_手势骨架.toe")
CORE_FILE = os.path.join(TD_DIR, "tracker_core.py")
TD_FILE = os.path.join(TD_DIR, "tracker_td.py")

APP_NAME = "gesture_app"
RES_W, RES_H = 1280, 720

# 关节球 / 粒子的实际半径直接烘进 SOP，实例缩放只负责相对大小和淡出
JOINT_RADIUS = 0.018
PART_RADIUS = 0.012
DOT_RADIUS = 0.020

AUDIO_DIR = os.path.join(TD_DIR, "audio")
# TD 的音频文件读取可能不认中文路径，构建时把 wav 复制到这里
AUDIO_ASCII_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local"),
    "TDGestureAudio")
AUDIO_PLAY_DIR = AUDIO_DIR          # 实际播放用的目录（prepare_audio_files 会更新）
AUDIO_KEYS = ('sq', 'ci', 'tr', 'ba')
AUDIO_LABELS = {'sq': '方形', 'ci': '圆形', 'tr': '三角形', 'ba': '长条'}
AUDIO_DEVICE_VOLUME = 1.0
AUDIO_GLOBAL_GAIN = 1.15

# 四个可操控形状（key 要跟 tracker_core.py 的 SHAPE_KEYS 一致）
SHAPE_BUILD = (
    {"key": "sq", "name": "square", "label": "方形 · 可操控", "kind": "box",
     "size": (0.80, 0.80, 0.08), "color": (0.30, 0.85, 1.00)},   # 青
    {"key": "ci", "name": "circle", "label": "圆形 · 可操控", "kind": "tube",
     "rad": 0.45, "cols": 48, "color": (1.00, 0.35, 0.75)},     # 品红
    {"key": "tr", "name": "triangle", "label": "三角形 · 可操控", "kind": "tube",
     "rad": 0.62, "cols": 3, "color": (0.62, 1.00, 0.35)},      # 黄绿
    {"key": "ba", "name": "bar", "label": "长条 · 可操控", "kind": "box",
     "size": (1.20, 0.30, 0.08), "color": (0.62, 0.45, 1.00)},   # 紫

)

# 三个 Geometry 的实例化通道映射（构建时和自检后各设一次，保证菜单已就绪）
INSTANCE_SETUP = {
    "geo_joints": dict(t=("j_tx", "j_ty", "j_tz"),
                       s=("j_sx", "j_sy", "j_sz"),
                       active="j_active"),
    "geo_bones": dict(t=("b_tx", "b_ty", "b_tz"),
                      r=("b_rx", "b_ry", "b_rz"),
                      s=(None, "b_sy", None),
                      active="b_active"),
    "geo_fx": dict(t=("p_tx", "p_ty", "p_tz"),
                   s=("p_s", "p_s", "p_s"),
                   active="p_active"),
    "geo_trail": dict(t=("t_tx", "t_ty", "t_tz"),
                      s=("t_s", "t_s", "t_s"),
                      active="t_active"),
    "geo_dots": dict(t=("d_tx", "d_ty", "d_tz"),
                     s=("d_s", "d_s", "d_s"),
                     active="d_active"),
}

LOG = []
ERRORS = []


# ------------------------------------------------------------------ 基础工具
def log(msg):
    print("[手势骨架] " + str(msg))
    LOG.append(str(msg))


def err(msg):
    print("[手势骨架][警告] " + str(msg))
    LOG.append("!! " + str(msg))
    ERRORS.append(str(msg))


def root_network():
    node = op("/project1")
    if node is not None:
        return node
    for child in op("/").children:
        if child.family == "COMP":
            return child
    return op("/")


def mk(parent, optype, name, x=0, y=0):
    node = parent.create(optype, name)
    try:
        node.nodeX = x
        node.nodeY = y
    except Exception:
        pass
    return node


def setp(node, name, value, aliases=()):
    """设置参数；主名失败时依次尝试别名，全部失败则记录，不中断构建。"""
    for key in (name,) + tuple(aliases):
        try:
            par = getattr(node.par, key)
        except Exception:
            continue
        try:
            par.val = value
            return True
        except Exception:
            try:
                setattr(node.par, key, value)
                return True
            except Exception:
                continue
    err("参数写入失败: %s.%s = %r" % (node.path, name, value))
    return False


def clear_children(node):
    """TD 新建 Geometry COMP 时会自带一个默认 torus1，必须删掉，
    否则它会跟着一起实例化，变成一个巨大的圆环。"""
    try:
        for child in list(node.children):
            child.destroy()
        return True
    except Exception as exc:  # noqa: BLE001
        err("清理 %s 的默认子节点失败: %s" % (node.path, exc))
        return False


def set_expr(node, name, expr):
    """给参数写表达式（例如把 CHOP 通道接到 Geometry 的变换上）。"""
    try:
        par = getattr(node.par, name)
    except Exception:
        err("找不到参数 %s.%s" % (node.path, name))
        return False
    try:
        par.expr = expr
        return True
    except Exception as exc:  # noqa: BLE001
        err("表达式写入失败 %s.%s: %s" % (node.path, name, exc))
        return False


def label(node, text):
    """节点下方的说明文字。TD 里是 OP 的 comment 属性，不是参数。"""
    try:
        node.comment = text
        return True
    except Exception:
        return setp(node, "comment", text, ("label",))


def set_rgb(node, base, red, green, blue, aliases=()):
    """颜色参数通常是三段 r/g/b。"""
    ok = True
    ok &= setp(node, base + "r", red, aliases)
    ok &= setp(node, base + "g", green, aliases)
    ok &= setp(node, base + "b", blue, aliases)
    return ok


def link(dst, src, index=0):
    """连线。
    多输入 TOP 刚建出来时只有 1 个输入口，直接取 inputConnectors[1] 会越界；
    TD 文档给出的做法是把输出端直接连到 OP，它会自动追加一个输入口。
    """
    try:
        connectors = dst.inputConnectors
        out_conn = src.outputConnectors[0]
        if index < len(connectors):
            connectors[index].connect(out_conn)
        else:
            out_conn.connect(dst)
        return True
    except Exception as exc:  # noqa: BLE001
        err("连线失败 %s -> %s: %s" % (src.path, dst.path, exc))
        return False


def load_text(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def read_td_code():
    core_src = load_text(CORE_FILE)
    td_src = load_text(TD_FILE)
    # 把模型绝对路径写进回调代码
    td_src = td_src.replace('r"__MODEL_PATH__"', repr(MODEL_PATH))
    return "# ==== 以下由 tracker_core.py 拼接 ====\n" + core_src + "\n\n" + td_src


def ensure_audio_files():
    """缺音频时用 make_audio.py 生成 4 个循环 WAV。"""
    script = os.path.join(TD_DIR, "make_audio.py")
    if not os.path.isfile(script):
        err("找不到 make_audio.py")
        return
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_audio_td", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        made = mod.ensure_audio(AUDIO_DIR)
        if made:
            log("已生成 %d 个循环音频" % len(made))
        else:
            log("音频文件已存在: %s" % AUDIO_DIR)
    except Exception as exc:  # noqa: BLE001
        err("生成音频失败: %s" % exc)


def prepare_audio_files():
    """把 wav 复制到 ASCII 路径，避免 TD 音频读取遇到中文路径静默失败。"""
    global AUDIO_PLAY_DIR
    try:
        import shutil
        os.makedirs(AUDIO_ASCII_DIR, exist_ok=True)
        copied = 0
        ok = True
        for key in AUDIO_KEYS:
            src = os.path.join(AUDIO_DIR, key + ".wav")
            if not os.path.isfile(src):
                err("缺少音频文件: %s" % src)
                ok = False
                continue
            dst = os.path.join(AUDIO_ASCII_DIR, key + ".wav")
            try:
                if (not os.path.isfile(dst)) or os.path.getsize(dst) != os.path.getsize(src):
                    shutil.copyfile(src, dst)
                    copied += 1
            except Exception as exc:  # noqa: BLE001
                err("复制 %s 到 ASCII 路径失败: %s" % (key, exc))
                ok = False
        if ok:
            AUDIO_PLAY_DIR = AUDIO_ASCII_DIR
            log("音频工作目录: %s（本次复制 %d 个）" % (AUDIO_ASCII_DIR, copied))
        else:
            log("音频仍使用项目内路径: %s" % AUDIO_DIR)
    except Exception as exc:  # noqa: BLE001
        err("准备音频文件失败: %s" % exc)


def _rms(node):
    """强制 cook 后粗略估算信号强度（抽样即可）。"""
    try:
        node.cook(force=True)
        total = 0.0
        count = 0
        for i in range(min(int(node.numChans), 4)):
            vals = node[i].vals
            for v in list(vals)[::7]:
                total += float(v) * float(v)
                count += 1
        return math.sqrt(total / count) if count else 0.0
    except Exception:
        return 0.0


def build_audio(app, tracker):
    """每个形状一路 Audio File In（正常速度播放）→ 低通滤波（长宽比控制亮度）→ 混音。"""
    audio = mk(app, "baseCOMP", "audio", 560, 220)
    label(audio, "05 音频")

    mix = mk(audio, "mathCHOP", "audio_mix", 480, 200)
    label(mix, "混音（chopop=add）")
    setp(mix, "chopop", "add", ("combine",))
    setp(mix, "match", "index")

    def gain_expr(key):
        channel = "op(%r)[%r][0]" % (tracker.path, key + "_gain")
        if key in ("sq", "ci", "tr"):
            return "(%s) * 1.5 * %g" % (channel, AUDIO_GLOBAL_GAIN)
        return "(%s) * %g" % (channel, AUDIO_GLOBAL_GAIN)

    def cutoff_expr(key):
        return "op(%r)[%r][0]" % (tracker.path, key + "_cutoff")

    fileins = {}
    for idx, key in enumerate(AUDIO_KEYS):
        node = mk(audio, "audiofileinCHOP", "audio_" + key, 0, 320 - idx * 130)
        label(node, AUDIO_LABELS.get(key, key) + " · " + key + ".wav")
        setp(node, "file", os.path.join(AUDIO_PLAY_DIR, key + ".wav"))
        setp(node, "play", 1)
        setp(node, "speed", 1)                 # 固定原速：四条轨永远同步
        setp(node, "playmode", "sequential", ("seq", "Sequential"))
        setp(node, "repeat", "on", ("loop", "On", "1"))
        setp(node, "mono", 1)
        set_expr(node, "volume", gain_expr(key))
        fileins[key] = node

    # 长宽比 → 音色亮度：每条轨一个低通滤波器
    filters = {}
    try:
        for idx, key in enumerate(AUDIO_KEYS):
            flt = mk(audio, "audiofilterCHOP", "filter_" + key,
                     230, 320 - idx * 130)
            label(flt, "音色 · " + key)
            setp(flt, "filter", "lowpass", ("lowpass", "lp", "Low Pass"))
            setp(flt, "units", "frequency", ("hz", "Frequency"))
            setp(flt, "resonance", 1.0)
            setp(flt, "drywet", 1.0)
            set_expr(flt, "cutofffrequency", cutoff_expr(key))
            link(flt, fileins[key])
            filters[key] = flt
        log("音色模式: 长宽比 → 低通截止频率（4 路）")
    except Exception as exc:  # noqa: BLE001
        err("滤波器创建失败，长宽比将不影响音色: %s" % exc)
        filters = {}

    for idx, key in enumerate(AUDIO_KEYS):
        src = filters.get(key, fileins[key])
        link(mix, src, idx)

    out = mk(audio, "audiodeviceoutCHOP", "audio_out", 800, 200)
    label(out, "音频输出")
    setp(out, "driver", "default", ("Default", "directsound"))
    setp(out, "device", "default", ("Default",))
    setp(out, "active", 1)
    setp(out, "volume", AUDIO_DEVICE_VOLUME)
    setp(out, "errormissing", 1, ("errorifmissing",))
    try:
        labels = tuple(out.par.device.menuLabels)
        log("音频输出设备列表: %r" % (labels,))
    except Exception:
        pass
    setp(out, "clampoutput", 1)
    link(out, mix)
    return audio, mix, out


# ------------------------------------------------------------------ 构建
def build_src(app):
    src = mk(app, "baseCOMP", "src", -700, 220)
    label(src, "01 摄像头输入")

    video = mk(src, "videodeviceinTOP", "videoin", 0, 0)
    setp(video, "driver", "directshow")                  # Windows 摄像头更稳
    try:
        video.par.refreshdevices.pulse()                 # 让设备列表重新枚举
    except Exception:
        pass
    setp(video, "active", 1)
    setp(video, "device", 0)
    # 把设备列表写进日志，摄像头打不开时一眼能看出
    try:
        try:
            names = tuple(video.par.device.menuLabels)
        except Exception:
            names = tuple(video.par.device.menuNames)
        log("摄像头设备列表: %r" % (names,))
        for cand in names:
            text = str(cand).strip()
            if text and text.lower() not in ("none", "no device", "off"):
                setp(video, "device", cand)
                log("使用设备: %s" % text)
                break
    except Exception as exc:  # noqa: BLE001
        log("读取摄像头设备列表失败: %s" % exc)

    mirror = mk(src, "transformTOP", "mirror", 260, 120)
    setp(mirror, "punit", "fraction")
    setp(mirror, "px", 0.5)
    setp(mirror, "py", 0.5)
    setp(mirror, "sx", -1)
    setp(mirror, "sy", 1)
    setp(mirror, "outputresolution", "custom", ("resmenu",))
    setp(mirror, "resolutionw", RES_W, ("resw",))
    setp(mirror, "resolutionh", RES_H, ("resh",))
    link(mirror, video)

    small = mk(src, "resolutionTOP", "cam_small", 260, -60)
    setp(small, "highqualresize", 1)          # 高质量缩放，识别更准
    setp(small, "outputresolution", "custom", ("resmenu",))
    setp(small, "resolutionw", 640, ("resw",))
    setp(small, "resolutionh", 480, ("resh",))
    setp(small, "inputfiltertype", "linear")
    link(small, video)

    return src, video, mirror, small


def build_track(app, small):
    track = mk(app, "baseCOMP", "track", -400, 220)
    label(track, "02 手势识别")

    callbacks = mk(track, "textDAT", "callbacks", 0, 140)
    label(callbacks, "识别回调代码")
    try:
        callbacks.text = read_td_code()
    except Exception as exc:  # noqa: BLE001
        err("读取 tracker_core.py / tracker_td.py 失败: %s" % exc)
        callbacks.text = "# 读取源码失败\n"

    status = mk(track, "textDAT", "status", 0, -110)
    label(status, "运行状态")
    status.text = "尚未启动…"

    reset_flag = mk(track, "textDAT", "reset_flag", 0, -260)
    label(reset_flag, "方块重置标记")
    reset_flag.text = "0"

    tracker = mk(track, "scriptCHOP", "tracker", 300, 0)
    label(tracker, "MediaPipe 推理")
    setp(tracker, "callbacks", callbacks.path, ("callbacksdat",))
    setp(tracker, "timeslice", 0)
    setp(tracker, "modoutsidecook", 0)

    return track, tracker, status


def build_scene(app, tracker):
    scene = mk(app, "baseCOMP", "scene", -100, 220)
    label(scene, "03 三维场景")

    # ---- 材质 ----
    mat_joint = mk(scene, "phongMAT", "mat_joint", 0, -260)
    label(mat_joint, "关节 · 暖金")
    set_rgb(mat_joint, "diff", 1.00, 0.72, 0.12)
    set_rgb(mat_joint, "amb", 0.42, 0.28, 0.05)
    set_rgb(mat_joint, "spec", 1.00, 0.92, 0.70)
    set_rgb(mat_joint, "emit", 0.70, 0.42, 0.06)
    setp(mat_joint, "shininess", 90, ("specular",))

    mat_bone = mk(scene, "phongMAT", "mat_bone", 0, -380)
    label(mat_bone, "骨骼 · 暗金")
    set_rgb(mat_bone, "diff", 0.95, 0.62, 0.10)
    set_rgb(mat_bone, "amb", 0.20, 0.12, 0.02)
    set_rgb(mat_bone, "spec", 0.80, 0.65, 0.40)
    set_rgb(mat_bone, "emit", 0.32, 0.17, 0.02)
    setp(mat_bone, "shininess", 60, ("specular",))

    mat_fx = mk(scene, "phongMAT", "mat_fx", 0, -500)
    label(mat_fx, "粒子 · 亮黄")
    set_rgb(mat_fx, "diff", 1.00, 0.88, 0.35)
    set_rgb(mat_fx, "amb", 0.60, 0.45, 0.12)
    set_rgb(mat_fx, "spec", 1.00, 0.95, 0.80)
    set_rgb(mat_fx, "emit", 0.95, 0.70, 0.22)
    setp(mat_fx, "shininess", 120, ("specular",))

    # ---- 关节球 ----
    geo_j = mk(scene, "geometryCOMP", "geo_joints", 320, 160)
    label(geo_j, "关节球 ×42")
    clear_children(geo_j)
    sph = mk(geo_j, "sphereSOP", "sphere1", 0, 0)
    setp(sph, "type", "poly", ("primtype",))
    setp(sph, "rows", 20)
    setp(sph, "cols", 24)
    # 半径直接做进几何体：这样即使实例缩放的某个轴没生效，球也不会变成巨大圆盘
    setp(sph, "radx", JOINT_RADIUS)
    setp(sph, "rady", JOINT_RADIUS)
    setp(sph, "radz", JOINT_RADIUS)
    try:
        sph.display = True
        sph.render = True
    except Exception:
        pass
    geo_j.render = True
    geo_j.display = True
    setp(geo_j, "material", mat_joint.path, ("mat",))
    _instance(geo_j, tracker, **INSTANCE_SETUP["geo_joints"])

    # ---- 骨骼 ----
    geo_b = mk(scene, "geometryCOMP", "geo_bones", 320, 20)
    label(geo_b, "骨骼 ×42")
    clear_children(geo_b)
    tube = mk(geo_b, "tubeSOP", "tube1", 0, 0)
    setp(tube, "type", "poly", ("primtype",))
    setp(tube, "orient", "y")
    setp(tube, "height", 1.0)
    setp(tube, "rad1", 0.009)
    setp(tube, "rad2", 0.009)
    setp(tube, "cols", 9, ("columns",))
    setp(tube, "rows", 2)
    try:
        tube.display = True
        tube.render = True
    except Exception:
        pass
    geo_b.render = True
    geo_b.display = True
    setp(geo_b, "material", mat_bone.path, ("mat",))
    _instance(geo_b, tracker, **INSTANCE_SETUP["geo_bones"])

    # ---- 粒子 ----
    geo_fx = mk(scene, "geometryCOMP", "geo_fx", 320, -120)
    label(geo_fx, "捏合粒子 ×128")
    clear_children(geo_fx)
    sph2 = mk(geo_fx, "sphereSOP", "sphere_fx", 0, 0)
    setp(sph2, "type", "poly", ("primtype",))
    setp(sph2, "rows", 8)
    setp(sph2, "cols", 10)
    setp(sph2, "radx", PART_RADIUS)
    setp(sph2, "rady", PART_RADIUS)
    setp(sph2, "radz", PART_RADIUS)
    try:
        sph2.display = True
        sph2.render = True
    except Exception:
        pass
    geo_fx.render = True
    geo_fx.display = True
    setp(geo_fx, "material", mat_fx.path, ("mat",))
    _instance(geo_fx, tracker, **INSTANCE_SETUP["geo_fx"])

    # ---- 相机 / 灯光 ----
    cam = mk(scene, "cameraCOMP", "cam3d", 320, -300)
    label(cam, "透视相机")
    setp(cam, "tz", 3.5)
    setp(cam, "tx", 0)
    setp(cam, "ty", 0.05)
    setp(cam, "projection", "perspective")
    setp(cam, "viewanglemethod", "vertfov", ("fovmethod",))
    setp(cam, "fov", 42, ("viewangle", "angle", "fovangle"))
    setp(cam, "near", 0.1, ("nearplane",))
    setp(cam, "far", 100, ("farplane",))

    key = mk(scene, "lightCOMP", "key", 560, -300)
    label(key, "主光")
    setp(key, "lighttype", "point")
    setp(key, "tx", 2.2)
    setp(key, "ty", 2.6)
    setp(key, "tz", 3.0)
    set_rgb(key, "c", 1.00, 0.94, 0.82)
    setp(key, "dimmer", 0.9, ("intensity", "power"))

    amb = mk(scene, "ambientlightCOMP", "amb", 560, -400)
    label(amb, "环境光")
    set_rgb(amb, "c", 0.16, 0.14, 0.11)

    # ---- 四个可操控几何形（每个一种颜色）----
    shape_geos = []
    for idx, spec in enumerate(SHAPE_BUILD):
        c = spec["color"]
        mat = mk(scene, "phongMAT", "mat_" + spec["key"], 0, -620 - idx * 110)
        label(mat, spec["label"] + " · 材质")
        set_rgb(mat, "diff", c[0] * 0.90, c[1] * 0.90, c[2] * 0.90)
        set_rgb(mat, "amb", c[0] * 0.25, c[1] * 0.25, c[2] * 0.25)
        set_rgb(mat, "spec", 0.90, 0.98, 1.00)
        set_rgb(mat, "emit", c[0] * 0.55, c[1] * 0.55, c[2] * 0.55)
        setp(mat, "shininess", 120, ("specular",))

        geo = mk(scene, "geometryCOMP", "geo_" + spec["name"],
                 320, -620 - idx * 110)
        label(geo, spec["label"])
        clear_children(geo)
        if spec["kind"] == "box":
            sop = mk(geo, "boxSOP", "box1", 0, 0)
            setp(sop, "sizex", spec["size"][0])
            setp(sop, "sizey", spec["size"][1])
            setp(sop, "sizez", spec["size"][2])
        else:
            sop = mk(geo, "tubeSOP", "tube1", 0, 0)
            setp(sop, "type", "poly", ("primtype",))
            setp(sop, "orient", "z")            # 长轴沿 Z：正面就是一个圆盘/三角盘
            setp(sop, "height", 0.08)
            setp(sop, "rad1", spec["rad"])
            setp(sop, "rad2", spec["rad"])
            setp(sop, "rows", 2)
            setp(sop, "cols", spec["cols"])
            setp(sop, "cap", 1)                 # 没有顶盖就变成空心圈了
        try:
            sop.display = True
            sop.render = True
        except Exception:
            pass
        geo.render = True
        geo.display = True
        setp(geo, "material", mat.path, ("mat",))
        # 7 条表达式把 CHOP 的通道接到几何体变换上（不在 cook 里改参数）
        for par_name in ("tx", "ty", "tz", "rz", "sx", "sy", "sz"):
            set_expr(geo, par_name,
                     "op(%r)[%r][0]" % (tracker.path, spec["key"] + "_" + par_name))
        shape_geos.append(geo)

    # ---- 手部拖尾重影（3 层历史位置的小球）----
    mat_trail = mk(scene, "phongMAT", "mat_trail", 0, -1100)
    label(mat_trail, "拖尾 · 暗金")
    set_rgb(mat_trail, "diff", 0.95, 0.62, 0.10)
    set_rgb(mat_trail, "amb", 0.10, 0.06, 0.01)
    set_rgb(mat_trail, "emit", 0.22, 0.11, 0.02)

    geo_trail = mk(scene, "geometryCOMP", "geo_trail", 640, -620)
    label(geo_trail, "手部拖尾")
    clear_children(geo_trail)
    trail_sph = mk(geo_trail, "sphereSOP", "sphere1", 0, 0)
    setp(trail_sph, "type", "poly", ("primtype",))
    setp(trail_sph, "rows", 10)
    setp(trail_sph, "cols", 14)
    setp(trail_sph, "radx", JOINT_RADIUS)
    setp(trail_sph, "rady", JOINT_RADIUS)
    setp(trail_sph, "radz", JOINT_RADIUS)
    try:
        trail_sph.display = True
        trail_sph.render = True
    except Exception:
        pass
    geo_trail.render = True
    geo_trail.display = True
    setp(geo_trail, "material", mat_trail.path, ("mat",))
    _instance(geo_trail, tracker, **INSTANCE_SETUP["geo_trail"])

    # ---- 背景小光点 ----
    mat_dot = mk(scene, "phongMAT", "mat_dot", 0, -1220)
    label(mat_dot, "背景光点")
    set_rgb(mat_dot, "diff", 0.55, 0.70, 1.00)
    set_rgb(mat_dot, "amb", 0.18, 0.24, 0.36)
    set_rgb(mat_dot, "emit", 0.42, 0.52, 0.85)

    geo_dots = mk(scene, "geometryCOMP", "geo_dots", 640, -760)
    label(geo_dots, "背景光点")
    clear_children(geo_dots)
    dot_sph = mk(geo_dots, "sphereSOP", "sphere1", 0, 0)
    setp(dot_sph, "type", "poly", ("primtype",))
    setp(dot_sph, "rows", 6)
    setp(dot_sph, "cols", 8)
    setp(dot_sph, "radx", DOT_RADIUS)
    setp(dot_sph, "rady", DOT_RADIUS)
    setp(dot_sph, "radz", DOT_RADIUS)
    try:
        dot_sph.display = True
        dot_sph.render = True
    except Exception:
        pass
    geo_dots.render = True
    geo_dots.display = True
    setp(geo_dots, "material", mat_dot.path, ("mat",))
    _instance(geo_dots, tracker, **INSTANCE_SETUP["geo_dots"])

    # Render TOP 放到 post 里（和 Bloom 同一个容器才能连线），
    # 几何体和灯光用路径参数显式指定，跨容器也可以渲染。
    return (scene, (geo_j, geo_b, geo_fx) + tuple(shape_geos) + (geo_trail, geo_dots),
            cam, (key, amb))


def _instance(geo, tracker, t=None, r=None, s=None, active=None):
    setp(geo, "instancing", 1)
    setp(geo, "instancecountmode", "oplength")
    setp(geo, "instanceop", tracker.path, ("instancechop", "instop"))
    setp(geo, "instxord", "srt")
    setp(geo, "instrord", "xyz")
    for axis, name in zip("xyz", t or (None, None, None)):
        if name:
            setp(geo, "instancet" + axis, name)
    for axis, name in zip("xyz", r or (None, None, None)):
        if name:
            setp(geo, "instancer" + axis, name)
    for axis, name in zip("xyz", s or (None, None, None)):
        if name:
            setp(geo, "instances" + axis, name)
    if active:
        setp(geo, "instanceactive", active)


def _res_custom(node):
    setp(node, "outputresolution", "custom", ("resmenu",))
    setp(node, "resolutionw", RES_W, ("resw",))
    setp(node, "resolutionh", RES_H, ("resh",))


def build_post(app, geos, cam, lights):
    """后处理链全部用单输入节点串联。
    Text TOP 自带 combineinput（把文字叠加到输入画面上），
    因此不需要任何多输入 TOP —— 这个 TD 版本里多输入节点用 Python 连第二个输入不可靠。
    Render TOP 必须和后面的节点在同一个容器里，否则连不上线。
    """
    post = mk(app, "baseCOMP", "post", 200, 220)
    label(post, "04 后处理与界面")

    render = mk(post, "renderTOP", "render", -260, 120)
    label(render, "渲染")
    setp(render, "camera", cam.path)
    setp(render, "geometry", " ".join(g.path for g in geos))
    setp(render, "lights", " ".join(l.path for l in lights))
    setp(render, "antialias", "aa8mid")
    setp(render, "bgcolora", 1)   # 不透明黑底
    setp(render, "bgcolorr", 0)
    setp(render, "bgcolorg", 0)
    setp(render, "bgcolorb", 0)
    setp(render, "outputresolution", "custom", ("resmenu",))
    setp(render, "resolutionw", RES_W, ("resw",))
    setp(render, "resolutionh", RES_H, ("resh",))

    bloom = mk(post, "bloomTOP", "bloom", 0, 120)
    label(bloom, "泛光")
    setp(bloom, "bloomthreshold", 0.32)
    setp(bloom, "bloomintensity", 1.8)
    setp(bloom, "prebrightness", 1.0)
    setp(bloom, "bloomfill", 0.5)
    link(bloom, render)

    title = mk(post, "textTOP", "hud_title", 280, 120)
    _text_top(title, "GESTURE SKELETON", 18, (1.0, 0.80, 0.42), 64, 646)
    link(title, bloom)

    hud_g = mk(post, "textTOP", "hud_gesture", 540, 120)
    _text_top(hud_g, "举起手  SHOW YOUR HAND", 52, (1.0, 0.78, 0.30), 62, 140)
    link(hud_g, title)

    hud_i = mk(post, "textTOP", "hud_info", 800, 120)
    _text_top(hud_i, "NO HAND DETECTED", 22, (0.72, 0.68, 0.58), 64, 96)
    link(hud_i, hud_g)

    out = mk(post, "nullTOP", "out", 1060, 120)
    label(out, "主输出")
    link(out, hud_i)

    return post, out


def _text_top(node, text, size, rgb, px, py):
    label(node, "文字")
    setp(node, "text", text)
    setp(node, "fontsizex", size, ("fontsize",))
    setp(node, "fontsizey", size, ("fontsize",))
    # 优先用 .ttf 单字体文件（.ttc 字体集合有的版本渲染不出字），最后退回字体菜单
    font_ok = False
    for font_file in ("C:/Windows/Fonts/simhei.ttf",      # 黑体，中文完整
                      "C:/Windows/Fonts/msyh.ttc",        # 微软雅黑
                      "C:/Windows/Fonts/Deng.ttf"):       # 等线
        if os.path.isfile(font_file):
            font_ok = setp(node, "fontfile", font_file)
            break
    if not font_ok:
        setp(node, "font", "SimHei", ("fontname",))
    setp(node, "alignx", "left")
    setp(node, "aligny", "bottom")
    setp(node, "positionunit", "pixels")
    setp(node, "positionx", px, ("position1", "posx"))
    setp(node, "positiony", py, ("position2", "posy"))
    setp(node, "bgalpha", 0)
    setp(node, "antialias", "aa8mid")
    setp(node, "premultrgbbyalpha", 1)
    # 把文字叠加到输入画面上（单输入节点的合成方式）
    setp(node, "combineinput", 1)
    setp(node, "operand", "over")
    setp(node, "swaporder", 0)
    set_rgb(node, "fontcolor", rgb[0], rgb[1], rgb[2])
    setp(node, "fontalpha", 1.0, ("alpha",))
    setp(node, "outputresolution", "custom", ("resmenu",))
    setp(node, "resolutionw", RES_W, ("resw",))
    setp(node, "resolutionh", RES_H, ("resh",))


def build_keys(app):
    # Keyboard In DAT 本身是只读的按键日志，代码要放在单独的 Callbacks DAT 里
    code = mk(app, "textDAT", "keys_code", 560, 260)
    label(code, "快捷键回调")
    code.text = '''# 键盘快捷键（需要点击一下网络编辑器让 TD 获得焦点）
APP = "%s"


def onKey(dat, key, character, alt, lAlt, rAlt, ctrl, lCtrl, rCtrl,
          shift, lShift, rShift, time, state):
    if not state:
        return
    try:
        if key == "1":
            bl = op(APP + "/post/bloom")
            cur = bl.par.bloomintensity.eval()
            bl.par.bloomintensity = 0.0 if cur > 0.01 else 1.8
        elif key == "2":
            geo = op(APP + "/scene/geo_bones")
            geo.render = 0 if geo.render else 1
        elif key == "0":
            flag = op(APP + "/track/reset_flag")
            if flag is not None:
                flag.text = "1"
        elif key == "3":
            out = op(APP + "/audio/audio_out")
            if out is not None:
                cur = out.par.volume.eval()
                out.par.volume = 0.0 if cur > 0.01 else 1.0
    except Exception:
        pass
''' % app.path

    keys = mk(app, "keyboardinDAT", "keys", 560, 420)
    label(keys, "快捷键")
    setp(keys, "callbacks", code.path, ("callbacksdat",))
    return keys


def build():
    log("开始构建手势骨架工程…")

    # 检查源码文件
    for path in (CORE_FILE, TD_FILE):
        if not os.path.isfile(path):
            err("找不到源码文件: %s" % path)
    if not os.path.isfile(MODEL_PATH):
        err("找不到模型文件: %s（请先确认 td_gesture/models 已下载）" % MODEL_PATH)

    root = root_network()
    log("根网络: %s" % root.path)

    old = op(root.path + "/" + APP_NAME)
    if old is not None:
        log("删除上一次构建的 %s" % old.path)
        old.destroy()

    app = mk(root, "baseCOMP", APP_NAME, 0, 0)
    label(app, "手势骨架 GESTURE SKELETON")

    src, video, mirror, small = build_src(app)
    track, tracker, status = build_track(app, small)
    scene, geos, cam, lights = build_scene(app, tracker)
    post, out = build_post(app, geos, cam, lights)
    try:
        ensure_audio_files()
        prepare_audio_files()
        audio_root, audio_mix, audio_out = build_audio(app, tracker)
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        err("音频模块构建失败（画面部分照常）: %s" % exc)
    keys = build_keys(app)

    # ---------------- 摄像头自检：没画面就换驱动 ----------------
    try:
        video_node = op(app.path + "/src/videoin")
        if video_node is not None:
            for driver in ("directshow", "mediafoundation"):
                setp(video_node, "driver", driver)
                try:
                    video_node.par.refreshdevices.pulse()
                except Exception:
                    pass
                # 优先按名字选第一个真实设备
                chosen = None
                try:
                    for cand in tuple(video_node.par.device.menuLabels):
                        text = str(cand).strip()
                        if text and text.lower() not in ("none", "no device", "off"):
                            chosen = cand
                            break
                except Exception:
                    pass
                setp(video_node, "device", chosen if chosen is not None else 0)
                video_node.cook(force=True)
                if (video_node.width, video_node.height) != (128, 128):
                    log("摄像头已出图（%s 驱动，%dx%d）"
                        % (driver, video_node.width, video_node.height))
                    break
            else:
                log("摄像头两种驱动都没有画面 —— 运行时会自动改用 OpenCV 读摄像头")
    except Exception as exc:  # noqa: BLE001
        err("摄像头自检失败: %s" % exc)

    # ---------------- 自检：强制 cook 一次 Script CHOP ----------------
    log("正在自检：首次加载模型大约需要 2–4 秒，TD 可能会短暂卡一下…")
    try:
        tracker.cook(force=True)
        samples = tracker.numSamples
        log("Script CHOP 采样数: %d（期望 128）" % samples)
        if samples != 128:
            err("Script CHOP 采样数不是 128，实例化可能不正常")

        # 把识别状态打印出来（MediaPipe 有没有加载成功一看便知）
        try:
            st_txt = op(app.path + "/track/status").text
            log("识别状态: " + st_txt.replace("\n", " | ")[:400])
        except Exception:
            pass

        try:
            names = set(ch.name for ch in tracker.chans())
        except Exception:
            names = set(ch.name for ch in tracker.chans)
        need = ["j_tx", "j_sx", "j_active", "b_tx", "b_rx", "b_sy",
                "p_tx", "p_s", "p_active", "hands"]
        missing = [n for n in need if n not in names]
        if missing:
            err("Script CHOP 缺少通道: %s" % missing)
        else:
            log("通道检查通过，共 %d 个通道" % len(names))

        # 通道出现后再设一次实例化选择器（菜单要等 CHOP cook 过才有通道名）
        for node_name, setup in INSTANCE_SETUP.items():
            node = op(app.path + "/scene/" + node_name)
            if node is not None:
                _instance(node, tracker, **setup)

        # 自检整条输出链（全部单输入，任何一环报错都能看到）
        for rel in ("/post/render", "/post/bloom", "/post/hud_title",
                    "/post/hud_gesture", "/post/hud_info", "/post/out"):
            try:
                n_cook = op(app.path + rel)
                if n_cook is None:
                    err("缺少节点 %s" % rel)
                    continue
                n_cook.cook(force=True)
                log("%-16s %dx%d 输入=%r 报错=%r" % (
                    rel.split("/")[-1], n_cook.width, n_cook.height,
                    [i.path.split("/")[-1] for i in n_cook.inputs],
                    str(n_cook.errors(recurse=False))[:80]))
            except Exception as exc:  # noqa: BLE001
                err("输出自检失败 %s: %s" % (rel, exc))

        # 每个 Geometry 里只应该剩下我们自己建的那一个 SOP（默认 torus 必须已删除）
        for name in ("geo_joints", "geo_bones", "geo_fx", "geo_square",
                     "geo_circle", "geo_triangle", "geo_bar",
                     "geo_trail", "geo_dots"):
            g = op(app.path + "/scene/" + name)
            if g is None:
                continue
            kids = [c.name for c in g.children]
            log("%-11s 子节点: %r" % (name, kids))
            if len(kids) != 1:
                err("%s 里子节点数量异常（应该只有 1 个）：%r" % (name, kids))

        # 方块是否被 Render TOP 渲染、表达式是否写上了
        try:
            rnd = op(app.path + "/post/render")
            if rnd is not None:
                geo_str = str(rnd.par.geometry.eval())
                required_geos = ["geo_" + g["name"] for g in SHAPE_BUILD]
                required_geos += ["geo_trail", "geo_dots"]
                missing_shapes = [g for g in required_geos if g not in geo_str]
                if missing_shapes:
                    err("Render TOP 的 geometry 列表里缺少: %s" % missing_shapes)
                else:
                    log("形状 / 拖尾 / 光点都已在渲染列表中")
            sq_node = op(app.path + "/scene/geo_square")
            if sq_node is not None:
                log("geo_square.tx 表达式: %r" % str(sq_node.par.tx.expr)[:80])
        except Exception as exc:  # noqa: BLE001
            err("方块自检失败: %s" % exc)

        # 音频自检
        try:
            mix_node = op(app.path + "/audio/audio_mix")
            out_node = op(app.path + "/audio/audio_out")
            n_inputs = len(mix_node.inputs) if mix_node is not None else -1
            log("audio_mix 输入 = %d（期望 4）" % n_inputs)
            if n_inputs != 4:
                err("音频混音输入数不对：%d" % n_inputs)
            if mix_node is not None:
                mix_node.cook(force=True)
                n_ch = int(mix_node.numChans)
                log("audio_mix 输出通道 = %d（期望 1，多路已合成一路）" % n_ch)
                if n_ch != 1:
                    err("音频没有合成一路（chopop/match 参数可能没生效）")

                # ---- 逐级信号测量 ----
                lv_in = {}
                lv_fx = {}
                for k in AUDIO_KEYS:
                    lv_in[k] = _rms(op(app.path + "/audio/audio_" + k))
                    flt_k = op(app.path + "/audio/filter_" + k)
                    lv_fx[k] = _rms(flt_k) if flt_k is not None else 0.0
                log("文件信号: " + "  ".join("%s=%.4f" % (k, lv_in[k]) for k in AUDIO_KEYS))
                log("滤波后:   " + "  ".join("%s=%.4f" % (k, lv_fx[k]) for k in AUDIO_KEYS))
                if all(v < 1e-5 for v in lv_in.values()):
                    err("所有音轨都没有信号 —— 音频文件可能没读进来（路径 / 格式）")

                # 滤波器把信号滤没了 → 自动旁路
                for idx, k in enumerate(AUDIO_KEYS):
                    if lv_in[k] > 1e-5 and lv_fx[k] < 1e-6:
                        flt_k = op(app.path + "/audio/filter_" + k)
                        fin_k = op(app.path + "/audio/audio_" + k)
                        err("%s 滤波器把信号滤没了，已旁路" % k)
                        try:
                            flt_k.inputConnectors[0].disconnect()
                        except Exception:
                            pass
                        try:
                            mix_node.inputConnectors[idx].disconnect()
                        except Exception:
                            pass
                        link(mix_node, fin_k, idx)
                log("混音 RMS = %.4f" % _rms(mix_node))
            missing_audio = [k for k in AUDIO_KEYS
                             if not os.path.isfile(os.path.join(AUDIO_DIR, k + ".wav"))]
            if missing_audio:
                err("缺少音频文件: %s" % missing_audio)
            else:
                log("音频: 4 个文件就绪")
            n_filter = sum(1 for k in AUDIO_KEYS
                           if op(app.path + "/audio/filter_" + k) is not None)
            log("音色滤波 = %d / 4（长宽比 → 亮度）" % n_filter)
            if out_node is not None:
                log("audio_out driver=%r device=%r active=%r 报错=%r" % (
                    str(out_node.par.driver.eval())[:24],
                    str(out_node.par.device.eval())[:40],
                    str(out_node.par.active.eval()),
                    str(out_node.errors(recurse=False))[:80]))
        except Exception as exc:  # noqa: BLE001
            err("音频自检失败: %s" % exc)

        # 抽查选择器是否被 TD 接受
        selectors = [
            ("geo_joints", "instancetx", "j_tx"),
            ("geo_joints", "instancesx", "j_sx"),
            ("geo_joints", "instancesy", "j_sy"),
            ("geo_joints", "instancesz", "j_sz"),
            ("geo_joints", "instanceactive", "j_active"),
            ("geo_bones", "instancerx", "b_rx"),
            ("geo_bones", "instancesy", "b_sy"),
            ("geo_fx", "instancesx", "p_s"),
        ]
        for node_name, par_name, expect in selectors:
            node = op(app.path + "/scene/" + node_name)
            if node is None:
                continue
            try:
                got = getattr(node.par, par_name).eval()
                if got != expect:
                    err("%s.%s = %r（期望 %r）" % (node_name, par_name, got, expect))
            except Exception as exc:  # noqa: BLE001
                err("读取 %s.%s 失败: %s" % (node_name, par_name, exc))
    except Exception as exc:  # noqa: BLE001
        err("自检 cook 失败: %s" % exc)

    # 把模型路径写进状态栏
    try:
        status.text = ("模型: %s\n状态: 启动中…\n\n如果这里是空的，说明 Script CHOP 还没有 cook。"
                       % MODEL_PATH)
    except Exception:
        pass

    # 构建日志
    logdat = mk(app, "textDAT", "build_log", -700, -80)
    label(logdat, "构建日志")
    logdat.text = "\n".join(LOG)

    log("节点总数: %d" % len(app.findChildren()))
    if ERRORS:
        log("有 %d 个参数没能写入（见 build_log），不影响其余部分。" % len(ERRORS))
        logdat.text = "\n".join(LOG)

    # 保存（同名旧文件先删掉，避免覆盖弹窗）
    saved = False
    try:
        if os.path.isfile(OUT_TOE) and os.path.basename(OUT_TOE).startswith("手势交互_手势骨架"):
            os.remove(OUT_TOE)
            log("已删除上一次生成的同名工程")
        saved = project.save(OUT_TOE)
    except Exception as exc:  # noqa: BLE001
        err("保存失败: %s" % exc)
    if saved:
        log("已保存: %s" % OUT_TOE)
    else:
        log("未保存到新文件（可能在弹窗里选了取消），可手动 File > Save As。")

    # 打开输出查看器
    try:
        out.openViewer(unique=False, borders=True)
    except Exception:
        pass

    log("完成。把脸/手放到摄像头前，举起手即可看到黄色骨架。")
    return app


try:
    td_app = globals().get("app")
    built_app = build()
    import shutil
    import subprocess

    if td_app is not None:
        patcher = os.path.join(TD_DIR, "patch_toe_files.py")
        patched_toe = os.path.join(PROJECT_DIR, "手势交互_手势骨架.4.toe")
        result = subprocess.run([td_app.pythonExecutable, patcher],
                                capture_output=True, text=True)
        if result.returncode or not os.path.isfile(patched_toe):
            err("素材补丁失败: %s %s" % (result.stdout[-300:], result.stderr[-300:]))
        else:
            shutil.copyfile(patched_toe, OUT_TOE)
            project.load(OUT_TOE)
except Exception as exc:  # noqa: BLE001
    import traceback
    traceback.print_exc()
    err("构建中断: %s" % exc)
