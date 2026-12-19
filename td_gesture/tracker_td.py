# -*- coding: utf-8 -*-
# =====================================================================
#  手势骨架 · TouchDesigner Callbacks DAT
#  这个文件由 build_project.py 与 tracker_core.py 拼接后写入 TD。
#  直接改这里，然后重新运行 build_project.py 即可更新工程。
#
#  结构：
#    1. 后台线程跑 MediaPipe（约 20fps），不阻塞 TD 主线程
#    2. 主线程每帧把骨架向最新目标插值（60fps 平滑运动）
#    3. 所有变换在这里算好，输出 24 个通道给三个 Geometry 实例化
# =====================================================================

import math
import os
import shutil
import time
import threading

import numpy as np

NUM_SAMPLES = 128          # 每个通道的采样数 = 每个 Geometry 的实例数
JOINT_CHANS = ("j_tx", "j_ty", "j_tz", "j_sx", "j_sy", "j_sz", "j_active")
BONE_CHANS = ("b_tx", "b_ty", "b_tz", "b_rx", "b_ry", "b_rz", "b_sy", "b_active")
PART_CHANS = ("p_tx", "p_ty", "p_tz", "p_s", "p_active")
INFO_CHANS = ("hands", "gesture_id", "pinch", "fps")
# 四个形状各自的 7 个通道 + 当前选中索引
SHAPE_PREFIXES = ("sq", "ci", "tr", "ba")
SHAPE_SUFFIXES = ("tx", "ty", "tz", "rz", "sx", "sy", "sz")
SHAPE_CHANS = tuple("%s_%s" % (k, sfx) for k in SHAPE_PREFIXES for sfx in SHAPE_SUFFIXES)
BOX_CHANS = SHAPE_CHANS + ("sel",)
AUDIO_CHANS = tuple("%s_%s" % (k, sfx) for k in SHAPE_PREFIXES for sfx in ("cutoff", "gain"))
TRAIL_CHANS = ("t_tx", "t_ty", "t_tz", "t_s", "t_active")
DOT_CHANS = ("d_tx", "d_ty", "d_tz", "d_s", "d_active")
REVEAL_CHANS = tuple("reveal%d_%s" % (slot, axis)
                     for slot in range(NUM_HANDS) for axis in ("x", "y", "a"))
REVEAL_WIDTH, REVEAL_HEIGHT = 1280, 720

SMOOTH_TAU = 0.055         # 主线上平滑的时间常数（秒），越大越顺滑但越拖
JOINT_SIZE = 0.018         # 仅供参考：实际半径已烘在球体 SOP 里（build_project.py 的 JOINT_RADIUS）

# TD 的 numpyArray() 第 0 行是画面底部（OpenGL 方向），
# MediaPipe 需要从上到下的图像，所以送进去之前翻一次。
SOURCE_BOTTOM_UP = True

MODEL_FILE = "gesture_recognizer.task"
MODEL_HINTS = [
    # build_project.py 会把下面这一行替换成真实绝对路径
    r"__MODEL_PATH__",
]

STATE = {
    "ready": False,
    "error": "",
    "recognizer": None,
    "mp": None,
    "smoother": None,
    "gesture": None,
    "pinch": None,
    "particles": None,
    "active": [0.0, 0.0],
    "pinch_prev": [False, False],
    "target": [None, None],        # 最新一次推理得到的世界坐标
    "current": [None, None],       # 当前渲染用的世界坐标（插值后）
    "meta": [None, None],          # 每只手的 label / pinch / 是否仍在画面
    "last_time": None,
    "fps": 0.0,
    "infer_fps": 0.0,
    "ts": 0,
    "hud_stamp": 0.0,
    "hud_text": "",
    "result": None,
    "result_seq": 0,
    "processed_seq": 0,
    "pending": None,
    "lock": threading.Lock(),
    "worker": None,
    "thread_ok": False,
    "use_cv2": False,
    "capture": None,
    "cv2_failed": False,
    "black_frames": 0,
    "source": "TD 摄像头",
    "shapes": None,
    "trail": None,
    "dots": None,
    "clock": 0.0,
}


# ------------------------------------------------------------------ 工具
def _log(msg):
    try:
        dat = op("./status")
        if dat is not None:
            dat.text = msg
    except Exception:
        pass


def _find_model_path():
    paths = []
    try:
        folder = project.folder
        if folder:
            paths.append(os.path.join(folder, "td_gesture", "models", MODEL_FILE))
    except Exception:
        pass
    for hint in MODEL_HINTS:
        if hint and not hint.startswith("__"):
            paths.append(hint)
    for path in paths:
        try:
            if path and os.path.isfile(path):
                return path
        except Exception:
            continue
    return None


def _grab_cv2(st):
    """TD 摄像头节点没画面时的兜底：用 OpenCV 直接开摄像头。"""
    if st.get("cv2_failed"):
        return None
    cap = st.get("capture")
    if cap is None:
        try:
            import cv2
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap.release()
                cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                st["cv2_failed"] = True
                st["error"] = "OpenCV 也打不开摄像头（可能被其它软件占用）"
                return None
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            st["capture"] = cap
            st["source"] = "OpenCV 摄像头"
        except Exception as exc:  # noqa: BLE001
            st["cv2_failed"] = True
            st["error"] = "OpenCV 打开摄像头失败: %s" % exc
            return None
    ok, frame = cap.read()
    if not ok or frame is None:
        return None
    import cv2 as _cv2
    rgb = _cv2.cvtColor(frame, _cv2.COLOR_BGR2RGB)
    return np.ascontiguousarray(rgb)


def _worker_loop(st):
    """后台推理线程：只碰 numpy / mediapipe / cv2，不碰 TD 的任何节点。"""
    while True:
        item = None
        with st["lock"]:
            if st["pending"] is not None:
                item = st["pending"]
                st["pending"] = None

        if item is None and st.get("use_cv2"):
            rgb = _grab_cv2(st)
            if rgb is not None:
                item = ("cv2", rgb)
        if item is None:
            time.sleep(0.002)
            continue

        kind, payload = item
        try:
            st["ts"] += 16
            if kind == "cv2":
                rgb = payload
            else:
                rgb = _to_rgb_uint8(payload)
            if rgb is None:
                continue
            image = st["mp"].Image(image_format=st["mp"].ImageFormat.SRGB, data=rgb)
            result = st["recognizer"].recognize_for_video(image, st["ts"])
            with st["lock"]:
                st["result"] = result
                st["result_seq"] += 1
        except Exception as exc:  # noqa: BLE001
            with st["lock"]:
                st["error"] = "推理线程: %s: %s" % (type(exc).__name__, exc)


def _ensure_sys_path():
    """TD 的嵌入式 Python 不加载用户 site-packages，但 pip 常常装到那里。
    这里把用户目录补进 sys.path（追加在末尾，TD 自带的 numpy 优先）。"""
    import sys

    candidates = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(os.path.join(appdata, "Python", "Python311", "site-packages"))
    candidates.append(os.path.expanduser("~/AppData/Roaming/Python/Python311/site-packages"))

    added = []
    for path in candidates:
        if path and os.path.isdir(path) and path not in sys.path:
            sys.path.append(path)
            added.append(path)
            for sub in ("cv2", "mediapipe"):
                dll_dir = os.path.join(path, sub)
                if os.path.isdir(dll_dir):
                    try:
                        os.add_dll_directory(dll_dir)
                    except Exception:
                        pass
            break
    return added


def _init_tracking():
    """懒加载 MediaPipe + 启动后台线程。"""
    st = STATE
    if st["ready"]:
        return True
    try:
        added = _ensure_sys_path()
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        path = _find_model_path()
        if not path:
            raise RuntimeError(
                "找不到 gesture_recognizer.task。请确认 td_gesture/models 文件夹在工程旁边。")

        # 项目路径含中文时 MediaPipe 的 C++ 读文件会失败，所以读成 bytes 传进去
        with open(path, "rb") as fh:
            model_buffer = fh.read()

        options = vision.GestureRecognizerOptions(
            base_options=mp_python.BaseOptions(model_asset_buffer=model_buffer),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=NUM_HANDS,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        st["recognizer"] = vision.GestureRecognizer.create_from_options(options)
        st["mp"] = mp
        st["smoother"] = HandSmoother(tau=0.03)
        st["gesture"] = GestureStabilizer(hold=2)
        st["pinch"] = PinchDetector(on_ratio=0.45, off_ratio=0.72)
        st["particles"] = ParticleSystem(capacity=NUM_SAMPLES)
        st["shapes"] = ShapeController()
        st["trail"] = TrailHistory()
        st["dots"] = DotField()
        st["ready"] = True
        st["error"] = ""

        try:
            thread = threading.Thread(target=_worker_loop, args=(st,), daemon=True)
            thread.start()
            st["worker"] = thread
            st["thread_ok"] = True
            mode = "后台线程"
        except Exception:
            st["thread_ok"] = False
            mode = "主线程（同步）"

        _log("MediaPipe 已就绪\n模型: %s\n手数上限: %d\n推理模式: %s\n补充路径: %s"
             % (path, NUM_HANDS, mode, added or "（无，直接可导入）"))
        return True
    except Exception as exc:  # noqa: BLE001
        st["error"] = "%s: %s" % (type(exc).__name__, exc)
        return False


def _prepare_audio_cache():
    """Audio File In is unreliable with Chinese paths, so keep an ASCII cache."""
    source_dir = os.path.join(project.folder, "td_gesture", "media")
    cache_dir = os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local"),
        "TDGestureAudio")
    os.makedirs(cache_dir, exist_ok=True)
    sources = {"sq": "leaves.mp3", "ci": "wind.mp3",
               "tr": "birds.mp3", "ba": "crowd.mp3"}
    for key, filename in sources.items():
        source = os.path.join(source_dir, filename)
        target = os.path.join(cache_dir, key + ".mp3")
        if not os.path.isfile(source):
            raise FileNotFoundError(source)
        if (not os.path.isfile(target) or
                os.path.getsize(source) != os.path.getsize(target)):
            shutil.copyfile(source, target)
        audio = op("/project1/gesture_app/audio/audio_" + key)
        if audio is not None:
            run("op(%r).par.reloadpulse.pulse()" % audio.path, delayFrames=1)

def _to_rgb_uint8(arr):
    """TD numpyArray → MediaPipe 需要的 uint8 RGB（在后台线程里调用）。"""
    if arr is None or arr.size == 0:
        return None
    if arr.ndim == 3 and arr.shape[0] == 4 and arr.shape[2] != 4:
        arr = np.transpose(arr, (1, 2, 0))
    if SOURCE_BOTTOM_UP:
        arr = arr[::-1]
    if arr.dtype != np.uint8:
        # TD 给的是 0–1 的 float32；乘 255 转 uint8
        return (arr[:, :, :3] * 255.0).astype(np.uint8)
    return np.ascontiguousarray(arr[:, :, :3])


def _slot_for(handedness, used):
    """按左右手分配固定槽位，避免两只手互换导致平滑跳变。"""
    first = 0 if handedness == "Left" else 1
    if first not in used:
        return first
    other = 1 - first
    if other not in used:
        return other
    return None


ALL_CHANS = (JOINT_CHANS + BONE_CHANS + PART_CHANS + INFO_CHANS + BOX_CHANS
             + AUDIO_CHANS + TRAIL_CHANS + DOT_CHANS + REVEAL_CHANS)


def _write_channels(scriptOp, data):
    """每帧重建通道。注意：TD 里 op.chans 是方法，不能当列表用。"""
    scriptOp.clear()
    try:
        scriptOp.numSamples = NUM_SAMPLES
    except Exception:
        pass
    for name in ALL_CHANS:
        scriptOp.appendChan(name)
    for i, name in enumerate(ALL_CHANS):
        chan = scriptOp[i]
        try:
            chan.vals = data[name]
        except Exception:
            chan.vals = [float(v) for v in data[name]]


def _gesture_text(is_pinch, label):
    if is_pinch:
        return "%s  %s" % PINCH_LABEL
    cn, en = GESTURE_LABELS.get(label, ("", ""))
    if not cn and not en:
        return "追踪中  TRACKING"
    return "%s  %s" % (cn, en)


# ------------------------------------------------------------------ 结果处理
def _consume_result(st, now):
    """把最新一次推理结果变成目标坐标 / 手势 / 捏合事件。"""
    with st["lock"]:
        result = st["result"]
        seq = st["result_seq"]
    if result is None or seq == st["processed_seq"]:
        return
    st["processed_seq"] = seq

    last_infer = st.get("last_infer_time")
    st["last_infer_time"] = now
    dt_infer = 0.033 if last_infer is None else min(max(now - last_infer, 0.01), 0.2)

    used = set()
    seen = [False, False]

    for i, lms in enumerate(result.hand_landmarks):
        handedness = "Right"
        if i < len(result.handedness) and result.handedness[i]:
            handedness = result.handedness[i][0].category_name
        slot = _slot_for(handedness, used)
        if slot is None:
            continue
        used.add(slot)
        seen[slot] = True

        pts = [(float(lm.x), float(lm.y), float(lm.z)) for lm in lms]
        pts = st["smoother"].update(slot, pts, dt_infer)

        label = "None"
        if i < len(result.gestures) and result.gestures[i]:
            top = result.gestures[i][0]
            if top.score >= 0.45:
                label = top.category_name
        # 内置分类器经常把「张开手掌」判成 None，这里用几何规则兜底
        if label == "None":
            label = heuristic_gesture(pts)

        stable = st["gesture"].update(slot, label) or label
        is_pinch, pinch_r = st["pinch"].update(slot, pts)
        world = [landmark_to_world(x, y, z) for (x, y, z) in pts]

        if is_pinch and not st["pinch_prev"][slot]:
            mid = [(world[THUMB_TIP][k] + world[INDEX_TIP][k]) * 0.5 for k in range(3)]
            st["particles"].emit(mid, count=26, speed=0.7, size=1.0, life=0.9)
        st["pinch_prev"][slot] = is_pinch

        st["target"][slot] = world
        st["meta"][slot] = {"label": stable, "pinch": is_pinch,
                            "seen": True, "ratio": pinch_r}
        if st["current"][slot] is None:
            st["current"][slot] = [list(p) for p in world]

    for slot in range(NUM_HANDS):
        if not seen[slot]:
            st["pinch_prev"][slot] = False
            if st["meta"][slot] is not None:
                st["meta"][slot]["seen"] = False
            st["target"][slot] = None


def _step_current(st, dt):
    """每帧向目标插值，让 20fps 的识别结果在 60fps 下也顺滑。"""
    alpha = 1.0 - math.exp(-dt / max(1e-4, SMOOTH_TAU))
    alpha = min(max(alpha, 0.06), 1.0)
    for slot in range(NUM_HANDS):
        target = st["target"][slot]
        cur = st["current"][slot]
        if target is None:
            continue
        if cur is None or len(cur) != NUM_LMS:
            st["current"][slot] = [list(p) for p in target]
            continue
        for j in range(NUM_LMS):
            for k in range(3):
                cur[j][k] += (target[j][k] - cur[j][k]) * alpha


def _write_slot(joint, bone, slot, world, fade):
    base = slot * NUM_LMS
    for j in range(NUM_LMS):
        idx = base + j
        joint["j_tx"][idx] = world[j][0]
        joint["j_ty"][idx] = world[j][1]
        joint["j_tz"][idx] = world[j][2]
        # 半径已烘进几何体，这里只给相对倍数（指尖略大）和淡出
        scale = JOINT_SCALE[j] * fade
        joint["j_sx"][idx] = scale
        joint["j_sy"][idx] = scale
        joint["j_sz"][idx] = scale
        joint["j_active"][idx] = 1.0 if fade > 0.02 else 0.0

    bbase = slot * NUM_BONES
    for b, (pa, ch) in enumerate(BONES):
        idx = bbase + b
        res = bone_transform(world[pa], world[ch])
        if res is None:
            continue
        mid, length, (rx, ry, rz) = res
        bone["b_tx"][idx] = mid[0]
        bone["b_ty"][idx] = mid[1]
        bone["b_tz"][idx] = mid[2]
        bone["b_rx"][idx] = rx
        bone["b_ry"][idx] = ry
        bone["b_rz"][idx] = rz
        bone["b_sy"][idx] = length * fade
        bone["b_active"][idx] = 1.0 if fade > 0.02 else 0.0


# ------------------------------------------------------------------ 主回调
def onSetupParameters(scriptOp):
    scriptOp.clear()


def onGetCookLevel(scriptOp):
    """粒子与插值需要每帧更新，即使推理还在后台跑。"""
    try:
        return CookLevel.ALWAYS
    except Exception:
        return None


def onCook(scriptOp):
    """总入口：任何异常都不能让 CHOP 变成空通道。"""
    try:
        _cook(scriptOp)
    except Exception as exc:  # noqa: BLE001
        import traceback

        msg = "onCook 异常 %s: %s" % (type(exc).__name__, exc)
        STATE["error"] = msg
        try:
            _log(msg + "\n" + traceback.format_exc()[-900:])
        except Exception:
            pass
        try:
            scriptOp.clear()
            for name in ALL_CHANS:
                scriptOp.appendChan(name)
        except Exception:
            pass


def _palm_screen_uv(world, camera):
    palm = [sum(world[i][axis] for i in PALM_CENTER_IDS) / len(PALM_CENTER_IDS)
            for axis in range(3)]
    depth = max(camera.par.tz.eval() - palm[2], 0.01)
    half_height = depth * math.tan(math.radians(camera.par.fov.eval()) * 0.5)
    aspect = float(REVEAL_WIDTH) / REVEAL_HEIGHT
    return (0.5 + (palm[0] - camera.par.tx.eval()) / (2.0 * half_height * aspect),
            0.5 + (palm[1] - camera.par.ty.eval()) / (2.0 * half_height))


def _cook(scriptOp):
    st = STATE

    if not st.get("audio_prepared"):
        try:
            _prepare_audio_cache()
            st["audio_prepared"] = True
        except Exception as exc:  # noqa: BLE001
            st["audio_prepared"] = True
            _log("音频素材缓存失败: %s" % exc)

    now = time.perf_counter()
    if st["last_time"] is None:
        dt = 1.0 / 60.0
    else:
        dt = min(max(now - st["last_time"], 0.0), 0.25)
    st["last_time"] = now
    st["clock"] = st.get("clock", 0.0) + dt
    if dt > 0:
        st["fps"] = st["fps"] * 0.9 + (1.0 / dt) * 0.1

    if not st["ready"] and not st["error"]:
        _init_tracking()

    # ---------------- 把最新画面丢给推理 ----------------
    cam = op("../src/cam_small")
    if st["ready"] and cam is not None and not st.get("use_cv2"):
        try:
            # 只做 GPU 回读（快），颜色转换和推理都放到后台线程
            raw = cam.numpyArray()
            has_image = raw is not None and raw.size > 0

            if has_image:
                # 正常送进推理（画面暗也照送，MediaPipe 会判断没有手）
                if st["thread_ok"]:
                    with st["lock"]:
                        st["pending"] = ("td", raw)
                else:
                    st["ts"] += 33
                    rgb = _to_rgb_uint8(raw)
                    if rgb is not None:
                        image = st["mp"].Image(image_format=st["mp"].ImageFormat.SRGB, data=rgb)
                        with st["lock"]:
                            st["result"] = st["recognizer"].recognize_for_video(image, st["ts"])
                            st["result_seq"] += 1

                # 判定「完全没有信号」：像素精确为 0（TD 无设备时就是这种）
                if float(raw[::8, ::8, :3].max()) < 1e-4:
                    st["black_frames"] = st.get("black_frames", 0) + 1
                else:
                    st["black_frames"] = 0
            else:
                st["black_frames"] = st.get("black_frames", 0) + 1

            if st["black_frames"] > 90 and not st.get("use_cv2") and not st.get("cv2_failed"):
                # 连续 1.5 秒完全没有信号 → 改用 OpenCV 直接读摄像头
                st["use_cv2"] = True
                st["source"] = "OpenCV 摄像头"
                _log("TD 摄像头没有画面，自动改用 OpenCV 直接读摄像头")
        except Exception as exc:  # noqa: BLE001
            st["error"] = "取画面失败: %s: %s" % (type(exc).__name__, exc)
            _log("取画面失败\n" + st["error"])

    # 后台线程的报错只在内容变化时写一次，避免每帧刷日志
    if st["error"] and st.get("logged_error") != st["error"]:
        st["logged_error"] = st["error"]
        _log("识别异常\n" + st["error"])

    # ---------------- 消费最新结果 ----------------
    if st["ready"]:
        _consume_result(st, now)
        _step_current(st, dt)
    if st["particles"] is not None:
        st["particles"].step(dt)

    # ---------------- 通道 ----------------
    joint = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in JOINT_CHANS}
    bone = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in BONE_CHANS}

    hands_count = 0
    hud_slot = None
    hands_info = []
    for slot in range(NUM_HANDS):
        meta = st["meta"][slot]
        world = st["current"][slot]
        present = meta is not None and meta.get("seen") and world is not None
        if present:
            st["active"][slot] = min(1.0, st["active"][slot] + dt * 8.0)
            hands_count += 1
            hands_info.append({
                "slot": slot,
                "world": world,
                "pinch": meta.get("pinch", False),
                "ratio": meta.get("ratio", 1.0),
            })
            if hud_slot is None:
                hud_slot = slot
        else:
            st["active"][slot] = max(0.0, st["active"][slot] - dt * 3.5)
            if st["active"][slot] <= 0.02:
                st["current"][slot] = None
                st["target"][slot] = None
                st["meta"][slot] = None
                if st["smoother"] is not None:
                    st["smoother"].reset(slot)

        if world is not None and st["active"][slot] > 0.02:
            _write_slot(joint, bone, slot, world, st["active"][slot])

    # 推进拖尾历史
    trail = st.get("trail")
    if trail is not None:
        for h in hands_info:
            trail.push(h["slot"], h["world"])

    part = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in PART_CHANS}
    if st["particles"] is not None:
        for i, row in enumerate(st["particles"].as_rows()):
            part["p_tx"][i], part["p_ty"][i], part["p_tz"][i] = row[0], row[1], row[2]
            part["p_s"][i] = row[3]
            part["p_active"][i] = 1.0 if row[4] > 0.0 else 0.0

    info = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in INFO_CHANS}
    info["hands"][0] = float(hands_count)
    info["fps"][0] = st["fps"] if st["fps"] < 1000 else 0.0
    info["pinch"][0] = 1.0 if (hud_slot is not None and st["meta"][hud_slot]["pinch"]) else 0.0

    # ---------------- 手势操控四个形状 ----------------
    if st["shapes"] is None:
        st["shapes"] = ShapeController()
        st["trail"] = TrailHistory()
        st["dots"] = DotField()
    _handle_reset(st)
    shapes = st["shapes"]
    shapes.update(hands_info, dt)
    shapedata = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in BOX_CHANS}
    for key, values in shapes.channels().items():
        for suffix, value in zip(SHAPE_SUFFIXES, values):
            shapedata["%s_%s" % (key, suffix)][0] = value
    shapedata["sel"][0] = float(shapes.active_index())

    # 形状 → 音频：长宽比 → 音高，大小 → 音量
    audiodata = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in AUDIO_CHANS}
    for key in SHAPE_PREFIXES:
        shp = shapes.states[key]
        cutoff, gain = audio_params(shp["stretch"], shp["uniform"],
                                    key == shapes.active)
        audiodata[key + "_cutoff"][0] = cutoff
        audiodata[key + "_gain"][0] = gain

    # ---------------- 手部拖尾重影（3 层）----------------
    traildata = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in TRAIL_CHANS}
    if trail is not None:
        for layer, steps in enumerate(TRAIL_DELAYS):
            for slot in range(NUM_HANDS):
                pts = trail.at(slot, steps)
                if pts is None:
                    continue
                base = (layer * NUM_HANDS + slot) * NUM_LMS
                for j in range(NUM_LMS):
                    idx = base + j
                    traildata["t_tx"][idx] = pts[j][0]
                    traildata["t_ty"][idx] = pts[j][1]
                    traildata["t_tz"][idx] = pts[j][2]
                    scale = JOINT_SCALE[j] * st["active"][slot] * TRAIL_SCALES[layer]
                    traildata["t_s"][idx] = scale
                    traildata["t_active"][idx] = 1.0 if scale > 0.02 else 0.0

    # ---------------- 背景光点 ----------------
    dotdata = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in DOT_CHANS}
    if st.get("dots") is not None:
        for i, row in enumerate(st["dots"].rows(st["clock"])):
            dotdata["d_tx"][i] = row[0]
            dotdata["d_ty"][i] = row[1]
            dotdata["d_tz"][i] = row[2]
            dotdata["d_s"][i] = row[3]
            dotdata["d_active"][i] = row[4]

    revealdata = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in REVEAL_CHANS}
    camera = op("../scene/cam3d")
    if camera is not None:
        for slot in range(NUM_HANDS):
            world = st["current"][slot]
            if world is not None and st["active"][slot] > 0.02:
                x, y = _palm_screen_uv(world, camera)
                revealdata["reveal%d_x" % slot][0] = x
                revealdata["reveal%d_y" % slot][0] = y
                revealdata["reveal%d_a" % slot][0] = st["active"][slot]

    data = dict(joint)
    data.update(bone)
    data.update(part)
    data.update(info)
    data.update(shapedata)
    data.update(audiodata)
    data.update(traildata)
    data.update(dotdata)
    data.update(revealdata)
    _write_channels(scriptOp, data)

    # ---------------- HUD ----------------
    st["hud_stamp"] += dt
    if st["hud_stamp"] > 0.08:
        st["hud_stamp"] = 0.0
        _update_hud(st, hands_count, hud_slot)


def _handle_reset(st):
    """快捷键 0 会往 reset_flag 写 '1'，这里读一下把方块复位。"""
    try:
        flag = op("./reset_flag")
        if flag is not None and str(flag.text).strip() == "1":
            flag.text = "0"
            st["shapes"].reset()
    except Exception:
        pass


def _update_hud(st, hands_count, hud_slot):
    try:
        big = op("../post/hud_gesture")
        small = op("../post/hud_info")
        if st["error"] and (not st["ready"] or st.get("cv2_failed")):
            big_text = "识别未就绪"
            small_text = "查看 track/status · CAMERA / MEDIAPIPE ERROR"
        elif hands_count == 0 or hud_slot is None:
            big_text = "举起手  SHOW YOUR HAND"
            small_text = "NO HAND DETECTED"
        else:
            meta = st["meta"][hud_slot] or {}
            big_text = _gesture_text(meta.get("pinch", False), meta.get("label", "None"))
            mode = ""
            shape_name = ""
            if st.get("shapes") is not None:
                mode = {"MOVE": "MOVE 移动",
                        "SCALE": "SCALE 缩放",
                        "STRETCH": "STRETCH 拉伸"}.get(st["shapes"].mode, "")
                shape_name = st["shapes"].active_name()
            small_text = "%d HAND%s   %s%s   %d FPS" % (
                hands_count, "" if hands_count == 1 else "S",
                mode or "IDLE",
                (" · " + shape_name) if shape_name else "",
                int(st["fps"]))
        if big is not None and big.par.text.eval() != big_text:
            big.par.text = big_text
        if small is not None and small.par.text.eval() != small_text:
            small.par.text = small_text
    except Exception:
        pass
