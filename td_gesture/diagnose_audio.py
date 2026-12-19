# -*- coding: utf-8 -*-
r"""
音频诊断：在 TouchDesigner 的 Textport 里运行一次

    exec(open(r"E:\学校\作业\新媒体交互设计\td_gesture\diagnose_audio.py", encoding="utf-8").read())

它会逐级检查：文件是否存在 → Audio File In 有没有信号 → 滤波器有没有把信号滤没 → 混音 → 输出设备，
并指出信号是在哪一级变成 0 的。
"""

import math
import os

APP = "/project1/gesture_app"
AUDIO = APP + "/audio"
KEYS = ("sq", "ci", "tr", "ba")
NAMES = {"sq": "方形", "ci": "圆形", "tr": "三角形", "ba": "长条"}

PROJECT_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..") \
    if "__file__" in globals() else r"E:\学校\作业\新媒体交互设计"
ASCII_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "TDGestureAudio")
SOURCES = {"sq": "leaves.mp3", "ci": "wind.mp3", "tr": "birds.mp3", "ba": "crowd.mp3"}


def log(msg):
    print("[音频诊断] " + str(msg))


def safe(fn, default="?"):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return "%s(%s)" % (default, exc)


def rms(node):
    """强制 cook 后估算信号强度；节点不存在或出错返回 -1。"""
    if node is None:
        return -1.0
    try:
        node.cook(force=True)
        total = 0.0
        count = 0
        for i in range(min(int(node.numChans), 4)):
            for value in list(node[i].vals)[::7]:
                total += float(value) ** 2
                count += 1
        return math.sqrt(total / count) if count else -1.0
    except Exception:
        return -1.0


print("\n" + "=" * 62)
print("  音频诊断")
print("=" * 62 + "\n")

# ---------------------------------------------------------------- 1. 文件
log("--- 1. 音频文件 ---")
for folder, label, names in (
        (os.path.join(PROJECT_ROOT, "td_gesture", "media"), "项目内  ", SOURCES),
        (ASCII_DIR, "ASCII副本", {key: key + ".mp3" for key in KEYS})):
    for key, name in names.items():
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            log("%s %-8s 有    %.1f KB  %s" % (label, key, os.path.getsize(path) / 1024.0, path))
        else:
            log("%s %-8s ★没有  %s" % (label, key, path))

# ---------------------------------------------------------------- 2. 信号
log("")
log("--- 2. 各级信号（RMS；-1 表示节点不存在或出错）---")
for key in KEYS:
    fin = op(AUDIO + "/audio_" + key)
    flt = op(AUDIO + "/filter_" + key)
    log("")
    log("【%s · %s】" % (NAMES.get(key, key), key))
    if fin is None:
        log("  ★ Audio File In 不存在（audio_%s）" % key)
        continue
    log("  file      = %s" % safe(lambda: fin.par.file.eval()))
    log("  play      = %s   playmode = %s" % (
        safe(lambda: fin.par.play.eval()), safe(lambda: fin.par.playmode.eval())))
    log("  speed     = %s   volume = %r" % (
        safe(lambda: fin.par.speed.eval()), safe(lambda: fin.par.volume.eval())))
    log("  通道=%s 采样=%s  RMS=%s" % (
        safe(lambda: fin.numChans), safe(lambda: len(fin[0])), round(rms(fin), 5)))
    e = safe(lambda: fin.errors(recurse=False), "")
    if e:
        log("  ★报错: %s" % str(e)[:200])

    if flt is None:
        log("  ★ 滤波器不存在（filter_%s）" % key)
        continue
    log("  filter=%s units=%s cutoff=%s resonance=%s drywet=%s" % (
        safe(lambda: flt.par.filter.eval()), safe(lambda: flt.par.units.eval()),
        safe(lambda: flt.par.cutofffrequency.eval()),
        safe(lambda: flt.par.resonance.eval()), safe(lambda: flt.par.drywet.eval())))
    log("  滤波后 RMS=%s" % round(rms(flt), 5))
    e = safe(lambda: flt.errors(recurse=False), "")
    if e:
        log("  ★报错: %s" % str(e)[:200])

mix = op(AUDIO + "/audio_mix")
log("")
log("--- 3. 混音 / 输出 ---")
log("audio_mix 输入=%s 通道=%s RMS=%s" % (
    safe(lambda: len(mix.inputs)), safe(lambda: mix.numChans), round(rms(mix), 5)))
if mix is not None:
    e = safe(lambda: mix.errors(recurse=False), "")
    if e:
        log("  ★报错: %s" % str(e)[:200])
    log("  chopop=%s match=%s" % (
        safe(lambda: mix.par.chopop.eval()), safe(lambda: mix.par.match.eval())))

out = op(AUDIO + "/audio_out")
if out is None:
    log("★ audio_out 不存在")
else:
    log("audio_out active=%s driver=%s device=%r volume=%s" % (
        safe(lambda: out.par.active.eval()), safe(lambda: out.par.driver.eval()),
        safe(lambda: out.par.device.eval()), safe(lambda: out.par.volume.eval())))
    log("  设备列表: %r" % (safe(lambda: tuple(out.par.device.menuLabels), ()),))
    e = safe(lambda: out.errors(recurse=False), "")
    if e:
        log("  ★报错: %s" % str(e)[:200])

# ---------------------------------------------------------------- 4. 结论
log("")
log("--- 4. 结论 ---")
levels = {}
for key in KEYS:
    fin = op(AUDIO + "/audio_" + key)
    flt = op(AUDIO + "/filter_" + key)
    levels[key] = (rms(fin), rms(flt) if flt is not None else -1.0)

if all(v[0] <= 1e-5 for v in levels.values()):
    log("★ 所有音轨在 Audio File In 处就没有信号：文件没读到（路径 / 格式）或 play 没打开")
else:
    if all(v[1] <= 1e-5 for v in levels.values()):
        log("★ 文件有信号，但滤波器之后全没了：滤波参数有问题（filter / units / cutoff）")
    elif rms(mix) <= 1e-5:
        log("★ 滤波后有信号，但混音之后没了：Math CHOP 的 chopop / match 没生效")
    else:
        log("各级都有信号 → 问题在输出设备（driver / device / 系统音量 / TD 音频设置）")

print("\n" + "=" * 62)
print("  诊断结束，把上面内容发回。")
print("=" * 62 + "\n")
