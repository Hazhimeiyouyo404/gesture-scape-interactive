# -*- coding: utf-8 -*-
"""
手势骨架 · 运行诊断
在 TouchDesigner 的 Textport 里运行：

    exec(open(r"E:\学校\作业\新媒体交互设计\td_gesture\diagnose.py", encoding="utf-8").read())

它会逐项检查摄像头、识别结果、渲染和 HUD，并把结果打印出来。
把打印的内容整段发回来即可。
"""

APP = "/project1/gesture_app"
OUT = []


def log(msg):
    text = str(msg)
    print("[诊断] " + text)
    OUT.append(text)


def node(rel):
    try:
        return op(APP + rel)
    except Exception:
        return None


def safe(fn, default="?"):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return "%s(%s)" % (default, exc)


def top_stats(rel, name):
    n = node(rel)
    if n is None:
        log("%-14s 节点不存在" % name)
        return None
    try:
        arr = n.numpyArray()
        if arr is None or arr.size == 0:
            log("%-14s 没有图像数据" % name)
            return None
        import numpy as np
        rgb = arr[..., :3]
        alpha = arr[..., 3] if arr.ndim == 3 and arr.shape[2] >= 4 else None
        msg = "%-14s 尺寸=%s 最大=%.3f 平均=%.4f" % (
            name, "x".join(str(v) for v in arr.shape), float(rgb.max()), float(rgb.mean()))
        if alpha is not None:
            msg += " alpha平均=%.3f" % float(alpha.mean())
        log(msg)
        return float(rgb.max())
    except Exception as exc:  # noqa: BLE001
        log("%-14s 读取失败: %s" % (name, exc))
        return None


print("\n" + "=" * 64)
print("  手势骨架 · 诊断报告")
print("=" * 64 + "\n")

# ---------------------------------------------------------------- 0. 环境
import os
import sys
log("Python: %s" % sys.version.split()[0])
log("sys.path:")
for p in sys.path:
    log("    %s" % p)

try:
    import mediapipe as mp
    log("mediapipe 直接导入成功: %s" % getattr(mp, "__version__", "?"))
except Exception as exc:  # noqa: BLE001
    log("mediapipe 直接导入失败: %s" % exc)
    user_site = os.path.join(os.environ.get("APPDATA", ""), "Python", "Python311", "site-packages")
    log("尝试用户目录: %s  存在=%s" % (user_site, os.path.isdir(user_site)))
    if os.path.isdir(user_site) and user_site not in sys.path:
        sys.path.append(user_site)
    try:
        import mediapipe as mp
        log("补充路径后导入成功: %s  (%s)" % (getattr(mp, "__version__", "?"), mp.__file__))
    except Exception as exc2:  # noqa: BLE001
        log("补充路径后仍然失败: %s" % exc2)

# ---------------------------------------------------------------- 1. 节点
log("")
log("--- 1. 节点是否存在 ---")
for rel in ("", "/src/videoin", "/src/cam_small", "/track/tracker",
            "/track/status", "/post/render", "/post/out"):
    n = node(rel)
    log("%-22s %s" % (rel or "(根)", "有" if n is not None else "★缺失"))

# ---------------------------------------------------------------- 2. 摄像头
log("")
log("--- 2. 摄像头输入 ---")
video = node("/src/videoin")
if video is not None:
    log("active=%r driver=%r device=%r" % (
        safe(lambda: video.par.active.eval()),
        safe(lambda: video.par.driver.eval()),
        safe(lambda: video.par.device.eval())))
    log("driver 可选: %r" % (safe(lambda: tuple(video.par.driver.menuNames), ()),))
    log("device 可选: %r" % (safe(lambda: tuple(video.par.device.menuLabels), ()),))
    log("videoin 报错: %r" % (safe(lambda: video.errors(), ""),))
cam_max = top_stats("/src/videoin", "videoin")
top_stats("/src/cam_small", "cam_small")
if cam_max is not None and cam_max < 0.02:
    log("★摄像头画面接近全黑：检查设备/权限/镜头盖")

# ---------------------------------------------------------------- 3. 识别
log("")
log("--- 3. 识别（Script CHOP）---")
ch = node("/track/tracker")
if ch is not None:
    def _chans():
        v = ch.chans
        return list(v() if callable(v) else v)

    log("采样数=%s 通道数=%s" % (safe(lambda: ch.numSamples), safe(lambda: len(_chans()))))
    log("timeslice=%r callbacks=%r" % (
        safe(lambda: ch.par.timeslice.eval()),
        safe(lambda: ch.par.callbacks.eval())))
    log("cook 次数=%r 最后 cook 帧=%r" % (
        safe(lambda: ch.totalCooks), safe(lambda: ch.cookFrame)))
    names = safe(lambda: [c.name for c in _chans()], [])
    log("通道: %s" % (",".join(names) if names else "无"))
    for name in ("hands", "j_active", "j_tx", "j_ty", "j_tz",
                 "b_active", "p_active", "fps"):
        try:
            c = ch[name]
            vals = list(c.vals)
            nonzero = sum(1 for v in vals if abs(v) > 1e-6)
            log("  %-9s 非零=%3d 最大=%8.3f 前三=%s" % (
                name, nonzero, max(vals), [round(v, 3) for v in vals[:3]]))
        except Exception as exc:  # noqa: BLE001
            log("  %-9s 读取失败: %s" % (name, exc))
else:
    log("★tracker 不存在")

status = node("/track/status")
if status is not None:
    log("status DAT: " + status.text.replace("\n", " | "))

# 关键：CHOP 有没有在每帧 cook？间隔 0.6 秒采样两次对比
if ch is not None:
    import time as _t

    def _sample(name):
        try:
            return round(float(ch[name].vals[0]), 3)
        except Exception:
            return None

    a = (_sample("hands"), _sample("fps"))
    _t.sleep(0.6)
    b = (_sample("hands"), _sample("fps"))
    log("0.6 秒内 hands/fps: %r → %r" % (a, b))
    if a == b and (a[1] is None or a[1] < 1.0):
        log("★CHOP 似乎没有每帧 cook（画面会停在第一帧）")

# ---------------------------------------------------------------- 4. 场景
log("")
log("--- 4. 三维场景 ---")
for name in ("geo_joints", "geo_bones", "geo_fx"):
    g = node("/scene/" + name)
    if g is None:
        log("%-11s ★缺失" % name)
        continue
    log("%-11s render=%r display=%r instancing=%r countmode=%r" % (
        name, g.render, g.display,
        safe(lambda g=g: g.par.instancing.eval()),
        safe(lambda g=g: g.par.instancecountmode.eval())))
    log("            instanceop=%r active=%r tx=%r" % (
        safe(lambda g=g: g.par.instanceop.eval()),
        safe(lambda g=g: g.par.instanceactive.eval()),
        safe(lambda g=g: g.par.instancetx.eval())))
    log("            material=%r" % safe(lambda g=g: g.par.material.eval()))

cam3d = node("/scene/cam3d")
if cam3d is not None:
    log("相机 tx=%r ty=%r tz=%r fov=%r" % (
        safe(lambda: cam3d.par.tx.eval()), safe(lambda: cam3d.par.ty.eval()),
        safe(lambda: cam3d.par.tz.eval()), safe(lambda: cam3d.par.fov.eval())))

render = node("/post/render")
if render is not None:
    log("render camera=%r res=%r" % (
        safe(lambda: render.par.camera.eval()),
        safe(lambda: (render.par.resolutionw.eval(), render.par.resolutionh.eval()))))

# ---------------------------------------------------------------- 5. 后处理
log("")
log("--- 5. 渲染与合成 ---")
for rel, name in (("/post/render", "render"),
                  ("/post/bloom", "bloom"),
                  ("/post/hud_info", "hud_info"),
                  ("/post/out", "out")):
    top_stats(rel, name)

log("")
log("--- 5b. 后处理连线（关键）---")
for name in ("bloom", "hud_title", "hud_gesture", "hud_info", "out"):
    n = node("/post/" + name)
    if n is None:
        log("%-12s ★缺失" % name)
        continue
    try:
        ins = [i.path.split("/")[-1] for i in n.inputs]
    except Exception:
        ins = "?"
    log("%-12s 输入口=%d 已连=%r" % (name, len(n.inputConnectors), ins))
    try:
        e = n.errors(recurse=False)
        if e:
            log("             报错: %s" % str(e)[:200])
    except Exception:
        pass

for name in ("hud_gesture", "hud_info"):
    t = node("/post/" + name)
    if t is not None:
        log("%-12s combineinput=%r operand=%r swap=%r" % (
            name,
            safe(lambda t=t: t.par.combineinput.eval()),
            safe(lambda t=t: t.par.operand.eval()),
            safe(lambda t=t: t.par.swaporder.eval())))

log("")
log("--- 6. HUD 文字 ---")
for name in ("hud_title", "hud_gesture", "hud_info"):
    t = node("/post/" + name)
    if t is None:
        log("%-12s ★缺失" % name)
        continue
    log("%-12s text=%r size=%r pos=(%r,%r) fontfile=%r" % (
        name,
        safe(lambda t=t: t.par.text.eval()),
        safe(lambda t=t: t.par.fontsizex.eval()),
        safe(lambda t=t: t.par.positionx.eval()),
        safe(lambda t=t: t.par.positiony.eval()),
        safe(lambda t=t: t.par.fontfile.eval())))
    top_stats("/post/" + name, "  " + name)

# ---------------------------------------------------------------- 7. 结论
log("")
log("--- 7. 结论 ---")
try:
    hands = float(ch["hands"].vals[0]) if ch is not None else -1
    active = sum(1 for v in ch["j_active"].vals if v > 0) if ch is not None else -1
    if hands > 0:
        log("识别到 %.0f 只手，%d 个关节是激活的 → 识别正常，问题在渲染/合成" % (hands, active))
    else:
        log("hands 通道 = 0 → 没有识别到手")
        log("  可能原因：手不在摄像头画面里 / 摄像头黑屏 / MediaPipe 未就绪（看 status）")
except Exception as exc:  # noqa: BLE001
    log("无法读取 hands 通道: %s" % exc)

# ---------------------------------------------------------------- 8. 节点报错
log("")
log("--- 8. 节点报错（这一段最关键）---")
root = node("")
if root is not None:
    try:
        kids = root.findChildren()
    except Exception:
        kids = []
    any_err = False
    for o in kids:
        try:
            e = o.errors(recurse=False)
        except Exception:
            e = ""
        if e:
            any_err = True
            log("%-30s %s" % (o.path.replace(APP, ""), str(e)[:300]))
    if not any_err:
        log("（没有节点报错）")

print("\n" + "=" * 64)
print("  诊断结束。请把上面全部内容复制发回来。")
print("=" * 64 + "\n")

# 顺便把摄像头画面弹出来，方便看手有没有进画面
try:
    if video is not None:
        video.openViewer(unique=False, borders=True)
except Exception:
    pass
