# -*- coding: utf-8 -*-
"""
音频自检：解析 audio/24.mid，检查四条轨、循环长度，以及四个 stem 的时长/电平/接缝。

运行：
  "D:\\工具\\TouchDesigner\\bin\\python.exe" test_audio.py
"""

import os
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import make_audio as ma

FAIL = []
MIDI = os.path.join(HERE, "audio", ma.MIDI_FILE)

print("=" * 60)
print("MIDI / 音频自检")
print("=" * 60)

if not os.path.isfile(MIDI):
    print("缺少 MIDI:", MIDI)
    sys.exit(1)

info = ma.midi_summary(MIDI)
print("BPM: %.1f   小节: %d   循环: %.2f 秒" % (info["bpm"], info["bars"], info["loop_seconds"]))
print("division:", info["division"])
for i, tr in enumerate(info["tracks"]):
    print("  轨 %d: program=%d 音符=%d 音高=%s" % (i, tr["program"], tr["notes"], tr["pitches"]))

if abs(info["bpm"] - 69.5) > 2.0:
    FAIL.append("BPM 解析不对：%.1f" % info["bpm"])
if len(info["tracks"]) < 4:
    FAIL.append("有音符的轨道不足 4 条：%d" % len(info["tracks"]))
if abs(info["loop_seconds"] - 20.72) > 0.6:
    FAIL.append("循环长度不对：%.2f" % info["loop_seconds"])

expected_notes = [90, 26, 21, 48]
for i, exp in enumerate(expected_notes):
    if i < len(info["tracks"]) and info["tracks"][i]["notes"] != exp:
        FAIL.append("轨 %d 音符数 %d，期望 %d" % (i, info["tracks"][i]["notes"], exp))

print("")
print("--- 四个 stem ---")
for key in ma.MIDI_TRACK_MAP:
    path = os.path.join(HERE, "audio", key + ".wav")
    if not os.path.isfile(path):
        FAIL.append("缺少 " + key + ".wav")
        continue
    with wave.open(path) as fh:
        n = fh.getnframes()
        sr = fh.getframerate()
        data = np.frombuffer(fh.readframes(n), dtype=np.int16).astype(np.float64) / 32768.0
    dur = n / float(sr)
    rms = float(np.sqrt(np.mean(data * data)))
    peak = float(np.max(np.abs(data)))
    seam = abs(float(data[0] - data[-1]))
    print("%-3s %.2fs  峰值=%.3f  RMS=%.3f  接缝差=%.4f" % (key, dur, peak, rms, seam))
    if abs(dur - info["loop_seconds"]) > 0.1:
        FAIL.append("%s 时长与循环长度不一致" % key)
    if rms < 0.01:
        FAIL.append("%s 几乎是静音" % key)
    if peak > 0.5:
        FAIL.append("%s 峰值过高（可能削波）：%.2f" % (key, peak))
    if seam > 0.05:
        FAIL.append("%s 接缝不连续：%.3f" % (key, seam))

# ---- ASCII 副本（构建时生成，避免中文路径问题）----
ascii_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "TDGestureAudio")
if os.path.isdir(ascii_dir):
    print("")
    print("--- ASCII 副本（TD 实际播放用的路径）---")
    for key in ma.MIDI_TRACK_MAP:
        src = os.path.join(HERE, "audio", key + ".wav")
        dst = os.path.join(ascii_dir, key + ".wav")
        good = os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src)
        print("%-3s %s  %s" % (key, "有" if good else "★缺失/大小不一致", dst))
        if not good:
            FAIL.append("ASCII 副本 %s 缺失或大小不一致" % key)
else:
    print("")
    print("ASCII 副本目录还没生成（重跑一次构建命令会生成）")

print("")
if FAIL:
    print("发现问题：")
    for item in FAIL:
        print("  ✗", item)
    sys.exit(1)
print("✓ 音频自检通过")
