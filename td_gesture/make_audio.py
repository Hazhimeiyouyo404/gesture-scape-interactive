# -*- coding: utf-8 -*-
"""
生成四个形状的循环音频。

优先使用 audio/24.mid：把其中四条有音符的轨道分别合成成 sq / ci / tr / ba 四段等长循环。
没有 MIDI 时，退化为原来生成的四段合成占位音。

    python make_audio.py            # 重新生成 td_gesture/audio/*.wav

设计要点：
- 44.1 kHz / 16-bit / 单声道
- 四条轨用同一个循环长度（整小节），循环点不会跑偏
- 音符尾巴折回开头，无缝循环
- 纯 Python + numpy，不需要额外的音源或工具
"""

import math
import os
import struct
import wave

import numpy as np

SR = 44100
DURATION = 4.0
PEAK = 0.22
TARGET_RMS = 0.07
PEAK_LIMIT = 0.45

MIDI_FILE = "24.mid"
MIDI_TRACK_MAP = ("sq", "ci", "tr", "ba")     # 有音符的轨道顺序 → 形状
AUDIO_LABELS = {"sq": "方形", "ci": "圆形", "tr": "三角形", "ba": "长条"}
KINDS = {0: "piano", 80: "ocarina", 116: "taiko"}


# ====================================================================== MIDI
def _read_vlq(data, i):
    value = 0
    while True:
        byte = data[i]
        i += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, i


def _parse_track(chunk):
    """返回 (notes, program, tempo_events)；notes = [(start_tick, end_tick, pitch, vel)]。"""
    i = 0
    tick = 0
    running = 0
    program = 0
    notes = []
    tempos = []
    pending = {}

    while i < len(chunk):
        delta, i = _read_vlq(chunk, i)
        tick += delta
        status = chunk[i]

        if status == 0xFF:                       # meta
            meta = chunk[i + 1]
            i += 2
            length, i = _read_vlq(chunk, i)
            payload = chunk[i:i + length]
            i += length
            if meta == 0x51 and length == 3:
                tempos.append((tick, (payload[0] << 16) | (payload[1] << 8) | payload[2]))
            elif meta == 0x2F:
                break
            continue

        if status in (0xF0, 0xF7):               # sysex
            length, i = _read_vlq(chunk, i)
            i += length
            continue

        if status & 0x80:
            running = status
            i += 1
        else:
            status = running

        kind = status & 0xF0
        channel = status & 0x0F

        if kind in (0x80, 0x90):
            pitch = chunk[i]
            velocity = chunk[i + 1]
            i += 2
            key = (channel, pitch)
            if kind == 0x90 and velocity > 0:
                pending.setdefault(key, []).append((tick, velocity))
            else:
                stack = pending.get(key)
                if stack:
                    start, vel = stack.pop()
                    notes.append((start, tick, pitch, vel))
        elif kind in (0xC0, 0xD0):
            value = chunk[i]
            i += 1
            if kind == 0xC0:
                program = value
        else:
            i += 2

    for (_ch, pitch), stack in pending.items():   # 没收到 note-off 的
        for start, vel in stack:
            notes.append((start, max(tick, start + 1), pitch, vel))

    notes.sort()
    return notes, program, tempos


def parse_midi(path):
    data = open(path, "rb").read()
    if data[:4] != b"MThd":
        raise RuntimeError("不是标准 MIDI 文件")
    header_len = struct.unpack(">I", data[4:8])[0]
    _fmt, ntrks, division = struct.unpack(">HHH", data[8:14])
    if division & 0x8000:
        raise RuntimeError("不支持 SMPTE 时间格式的 MIDI")

    pos = 8 + header_len
    tempos = [(0, 500000)]
    tracks = []
    for _ in range(ntrks):
        if data[pos:pos + 4] != b"MTrk":
            break
        length = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 8 + length
        notes, program, tempo_here = _parse_track(chunk)
        tempos.extend(tempo_here)
        if notes:
            tracks.append({"program": program, "notes": notes})

    tempos.sort()
    return {"division": division, "tempos": tempos, "tracks": tracks}


def tick_to_sec(tick, tempos, division):
    seconds = 0.0
    last_tick = 0
    last_us = 500000
    for t, us in tempos:
        if t >= tick:
            break
        seconds += (t - last_tick) / float(division) * (last_us / 1e6)
        last_tick, last_us = t, us
    seconds += (tick - last_tick) / float(division) * (last_us / 1e6)
    return seconds


def midi_summary(path, bars_per_loop=None):
    info = parse_midi(path)
    division = info["division"]
    tempos = info["tempos"]
    max_end = max(end for tr in info["tracks"] for (_s, end, _p, _v) in tr["notes"])
    bar_ticks = 4 * division                        # 假设 4/4
    bars = bars_per_loop or max(1, int(math.ceil(max_end / float(bar_ticks))))
    loop_sec = tick_to_sec(bars * bar_ticks, tempos, division)
    start_us = 500000
    for t, us in tempos:            # 取 tick 0 处最后一个 tempo
        if t > 0:
            break
        start_us = us
    bpm = 60.0 / (start_us / 1e6)
    return {
        "division": division,
        "bpm": bpm,
        "bars": bars,
        "loop_seconds": loop_sec,
        "tracks": [
            {"program": tr["program"], "notes": len(tr["notes"]),
             "pitches": (min(n[2] for n in tr["notes"]), max(n[2] for n in tr["notes"]))}
            for tr in info["tracks"]
        ],
    }


# ====================================================================== 合成
def _envelope(t, attack, sustain_end, release):
    env = np.ones_like(t)
    if attack > 0:
        a = t < attack
        env[a] = t[a] / attack
    r = t > sustain_end
    if np.any(r) and release > 0:
        env[r] = np.clip(1.0 - (t[r] - sustain_end) / release, 0.0, 1.0)
    return env


def _note_samples(dur, freq, velocity, kind, rng, sr=SR):
    tail = {"piano": 1.2, "ocarina": 0.20, "taiko": 0.70}.get(kind, 0.5)
    n = max(2, int((dur + tail) * sr))
    t = np.arange(n, dtype=np.float64) / sr
    amp = (max(1, min(127, velocity)) / 127.0) ** 1.4

    if kind == "piano":
        sig = np.zeros(n)
        for k, weight in enumerate((1.0, 0.50, 0.33, 0.25, 0.18), start=1):
            sig += weight * np.sin(math.tau * freq * k * t + 0.1 * k)
        sig *= np.exp(-t / 0.9)
        sig *= _envelope(t, 0.004, dur, 0.08)
        amp *= 0.90
    elif kind == "ocarina":
        vibrato = 1.0 + 0.003 * np.sin(math.tau * 5.0 * t)
        sig = (np.sin(math.tau * freq * vibrato * t)
               + 0.25 * np.sin(math.tau * 2.0 * freq * t)
               + 0.08 * np.sin(math.tau * 3.0 * freq * t))
        sig *= _envelope(t, 0.06, dur, 0.12)
        amp *= 0.70
    else:  # taiko
        pitch = freq * (1.0 + 0.6 * np.exp(-t / 0.08))
        phase = np.cumsum(math.tau * pitch / sr)
        sig = np.sin(phase) * np.exp(-t / 0.35)
        sig += 0.35 * rng.normal(0.0, 1.0, n) * np.exp(-t / 0.05)
        sig *= _envelope(t, 0.002, dur * 0.25, 0.25)
        amp *= 1.10
    return sig * amp


def synth_stems(info, sr=SR):
    """返回 ({key: numpy buffer}, loop_seconds)。"""
    division = info["division"]
    tempos = info["tempos"]
    tracks = info["tracks"][:len(MIDI_TRACK_MAP)]
    if len(tracks) < len(MIDI_TRACK_MAP):
        raise RuntimeError("MIDI 里只有 %d 条有音符的轨道，需要 %d 条"
                           % (len(tracks), len(MIDI_TRACK_MAP)))

    max_end = max(end for tr in tracks for (_s, end, _p, _v) in tr["notes"])
    bar_ticks = 4 * division
    bars = max(1, int(math.ceil(max_end / float(bar_ticks))))
    loop_ticks = bars * bar_ticks
    loop_sec = tick_to_sec(loop_ticks, tempos, division)
    total = int(round(loop_sec * sr))
    tail = int(1.5 * sr)

    rng = np.random.default_rng(11)
    stems = {}
    for key, track in zip(MIDI_TRACK_MAP, tracks):
        kind = KINDS.get(track["program"], "piano")
        buf = np.zeros(total + tail, dtype=np.float64)
        for (start_tick, end_tick, pitch, velocity) in track["notes"]:
            start = tick_to_sec(start_tick, tempos, division)
            duration = max(0.03, tick_to_sec(end_tick, tempos, division) - start)
            freq = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
            sig = _note_samples(duration, freq, velocity, kind, rng, sr)
            i0 = int(start * sr)
            if i0 >= len(buf):
                continue
            n = min(len(sig), len(buf) - i0)
            buf[i0:i0 + n] += sig[:n]

        # 尾巴折回开头 → 无缝循环
        wrapped = buf[total:total + tail]
        buf = buf[:total].copy()
        m = min(len(wrapped), total)
        buf[:m] += wrapped[:m]
        stems[key] = _level(buf)
    return stems, loop_sec


def _level(buf, target_rms=TARGET_RMS, peak_limit=PEAK_LIMIT):
    rms = float(np.sqrt(np.mean(buf * buf))) or 1.0
    buf = buf * (target_rms / rms)
    peak = float(np.max(np.abs(buf))) or 1.0
    if peak > peak_limit:
        buf = buf * (peak_limit / peak)
    return buf


# ====================================================================== 输出
def _write_wav(path, data, sample_rate=SR, normalize=True):
    data = np.asarray(data, dtype=np.float64)
    if normalize:
        peak = float(np.max(np.abs(data))) or 1.0
        data = data / peak * PEAK
    pcm = np.clip(data * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(sample_rate)
        fh.writeframes(pcm.tobytes())


def render_midi_stems(midi_path, audio_dir, force=False):
    """把 MIDI 的四条轨渲染成 sq/ci/tr/ba.wav，返回本次生成的文件。"""
    os.makedirs(audio_dir, exist_ok=True)
    paths = {key: os.path.join(audio_dir, key + ".wav") for key in MIDI_TRACK_MAP}
    if not force and all(os.path.isfile(p) for p in paths.values()):
        return []

    info = parse_midi(midi_path)
    stems, loop_sec = synth_stems(info)
    made = []
    for key in MIDI_TRACK_MAP:
        _write_wav(paths[key], stems[key], normalize=False)
        made.append(paths[key])
    return made


# ====================================================================== 占位音（无 MIDI 时）
def _snap(freq, duration=DURATION):
    return max(1.0, round(freq * duration) / duration)


def _t(duration=DURATION, sr=SR):
    return np.arange(int(sr * duration), dtype=np.float64) / sr


def _tone(freq, t, duration=DURATION, phase=0.0):
    return np.sin(math.tau * _snap(freq, duration) * t + phase)


def _lfo(rate, t, duration=DURATION, phase=0.0):
    return np.sin(math.tau * _snap(rate, duration) * t + phase)


def make_square_voice(duration=DURATION):
    t = _t(duration)
    sig = (1.00 * _tone(220.0, t, duration)
           + 0.35 * _tone(440.0, t, duration, 0.7)
           + 0.18 * _tone(660.0, t, duration, 1.3))
    return sig * (0.85 + 0.15 * _lfo(0.5, t, duration))


def make_circle_voice(duration=DURATION):
    t = _t(duration)
    sig = np.zeros_like(t)
    for n in (1, 3, 5, 7, 9):
        sig += (1.0 / (n * n)) * _tone(165.0 * n, t, duration, phase=n * 0.3)
    return sig * (0.80 + 0.20 * _lfo(0.5, t, duration, 1.1))


def make_triangle_voice(duration=DURATION):
    t = _t(duration)
    sig = (1.00 * _tone(330.0, t, duration)
           + 0.45 * _tone(330.0 * 2.01, t, duration, 0.4)
           + 0.28 * _tone(330.0 * 3.02, t, duration, 1.7)
           + 0.16 * _tone(330.0 * 4.05, t, duration, 2.2))
    return sig * (0.75 + 0.25 * _lfo(0.25, t, duration, 0.6))


def make_bar_voice(duration=DURATION):
    t = _t(duration)
    rng = np.random.default_rng(7)
    sig = 0.60 * _tone(110.0, t, duration)
    for _ in range(48):
        freq = rng.uniform(120.0, 2600.0)
        sig += rng.uniform(0.05, 0.16) * _tone(freq, t, duration, rng.uniform(0.0, math.tau))
    return sig * (0.70 + 0.30 * _lfo(0.5, t, duration, 2.0))


VOICES = {
    "sq": make_square_voice,
    "ci": make_circle_voice,
    "tr": make_triangle_voice,
    "ba": make_bar_voice,
}


def ensure_audio(audio_dir, force=False, duration=DURATION):
    """有 MIDI 就用 MIDI 渲染，否则生成占位音。返回本次生成的文件列表。"""
    os.makedirs(audio_dir, exist_ok=True)
    midi_path = os.path.join(audio_dir, MIDI_FILE)
    if os.path.isfile(midi_path):
        return render_midi_stems(midi_path, audio_dir, force=force)

    made = []
    for key, maker in VOICES.items():
        path = os.path.join(audio_dir, key + ".wav")
        if force or not os.path.isfile(path):
            _write_wav(path, maker(duration))
            made.append(path)
    return made


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(here, "audio")
    midi = os.path.join(out_dir, MIDI_FILE)
    if os.path.isfile(midi):
        info = midi_summary(midi)
        print("MIDI: %.1f BPM, %d 小节, 循环 %.2f 秒" % (info["bpm"], info["bars"], info["loop_seconds"]))
        for i, tr in enumerate(info["tracks"]):
            print("  轨 %d: program=%d 音符=%d 音高=%s" % (
                i, tr["program"], tr["notes"], tr["pitches"]))
    created = ensure_audio(out_dir, force=True)
    print("已生成 %d 个音频文件：" % len(created))
    for path in created:
        print("  " + path)
