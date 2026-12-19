"""TouchDesigner callback for the flat circle composition.

The camera and MediaPipe helpers are joined by flat_scene_v10.py from the
existing tracker_td.py, keeping the project's working recognition pipeline.
"""

NUM_SAMPLES = 128
JOINT_CHANS = ("j_tx", "j_ty", "j_tz", "j_sx", "j_sy", "j_sz", "j_active")
BONE_CHANS = ("b_tx", "b_ty", "b_tz", "b_rx", "b_ry", "b_rz", "b_sy", "b_active")
INFO_CHANS = ("hands", "fps")
GROUP_CHANS = tuple("%s_%s" % (key, suffix) for key in GROUP_KEYS
                    for suffix in ("tx", "ty", "tz", "sx", "sy", "active"))
CLOUD_ALPHA_CHAN = ("ci_alpha",)
BIRD_ALPHA_CHAN = ("tr_alpha",)
AUDIO_CHANS = tuple("%s_%s" % (key, suffix) for key in GROUP_KEYS
                    for suffix in ("cutoff", "gain"))
ALL_CHANS = (JOINT_CHANS + BONE_CHANS + INFO_CHANS + GROUP_CHANS +
             CLOUD_ALPHA_CHAN + BIRD_ALPHA_CHAN + AUDIO_CHANS)
SMOOTH_TAU = 0.055
SOURCE_BOTTOM_UP = True
MODEL_FILE = "gesture_recognizer.task"
MODEL_HINTS = [r"__MODEL_PATH__"]

STATE = {
    "ready": False, "error": "", "recognizer": None, "mp": None,
    "smoother": None, "gesture": None, "pinch": None,
    "active": [0.0, 0.0], "pinch_prev": [False, False],
    "target": [None, None], "current": [None, None], "meta": [None, None],
    "last_time": None, "fps": 0.0, "ts": 0,
    "result": None, "result_seq": 0, "processed_seq": 0,
    "pending": None, "lock": threading.Lock(), "worker": None,
    "thread_ok": False, "use_cv2": False, "capture": None,
    "cv2_failed": False, "black_frames": 0, "source": "TD camera",
    "groups": None, "audio_prepared": False,
    "sky_birds": None,
}


def _write_channels(scriptOp, data):
    scriptOp.clear()
    scriptOp.numSamples = NUM_SAMPLES
    for name in ALL_CHANS:
        scriptOp.appendChan(name)
    for index, name in enumerate(ALL_CHANS):
        scriptOp[index].vals = data[name]


def onSetupParameters(scriptOp):
    scriptOp.clear()


def onGetCookLevel(scriptOp):
    return CookLevel.ALWAYS


def onCook(scriptOp):
    try:
        _cook(scriptOp)
    except Exception as exc:
        import traceback
        STATE["error"] = "%s: %s" % (type(exc).__name__, exc)
        _log(STATE["error"] + "\n" + traceback.format_exc()[-1000:])
        scriptOp.clear()
        for name in ALL_CHANS:
            scriptOp.appendChan(name)


def _cook(scriptOp):
    st = STATE
    if not st["audio_prepared"]:
        try:
            _prepare_audio_cache()
            st["audio_prepared"] = True
        except Exception as exc:
            _log("Audio cache: %s" % exc)

    now = time.perf_counter()
    dt = 1.0 / 60.0 if st["last_time"] is None else min(max(now - st["last_time"], 0.0), 0.1)
    st["last_time"] = now
    if dt > 0:
        st["fps"] = st["fps"] * 0.9 + min(1.0 / dt, 240.0) * 0.1
    if not st["ready"] and not st["error"]:
        _init_tracking()

    cam = op("../src/cam_small")
    if st["ready"] and cam is not None and not st.get("use_cv2"):
        try:
            raw = cam.numpyArray()
            if raw is not None and raw.size:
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
                st["black_frames"] = st["black_frames"] + 1 if float(raw[::8, ::8, :3].max()) < 1e-4 else 0
            else:
                st["black_frames"] += 1
            if st["black_frames"] > 90 and not st["cv2_failed"]:
                st["use_cv2"] = True
                st["source"] = "OpenCV camera"
        except Exception as exc:
            st["error"] = "Camera: %s" % exc
            _log(st["error"])

    if st["ready"]:
        _consume_result(st, now)
        _step_current(st, dt)

    data = {name: np.zeros((NUM_SAMPLES,), dtype=np.float32) for name in ALL_CHANS}
    hands_info = []
    for slot in range(NUM_HANDS):
        meta = st["meta"][slot]
        world = st["current"][slot]
        present = meta is not None and meta.get("seen") and world is not None
        if present:
            st["active"][slot] = min(1.0, st["active"][slot] + dt * 8.0)
            hands_info.append({"slot": slot, "world": world,
                               "label": meta.get("label", "None")})
        else:
            st["active"][slot] = max(0.0, st["active"][slot] - dt * 3.5)
            if st["active"][slot] <= 0.02:
                st["current"][slot] = None
                st["target"][slot] = None
                st["meta"][slot] = None
                if st["smoother"] is not None:
                    st["smoother"].reset(slot)
        if world is not None and st["active"][slot] > 0.02:
            _write_slot(data, data, slot, world, st["active"][slot])

    if st["groups"] is None:
        st["groups"] = CircleGroups()
    groups = st["groups"]
    groups.update(hands_info, dt)
    if st["sky_birds"] is None:
        st["sky_birds"] = SkyBirds()
    sky_birds = st["sky_birds"]
    sky_birds.update(hands_info, dt)
    for index, value in enumerate(sky_birds.cloud_alpha()):
        data["ci_alpha"][index] = value
    for index in range(len(sky_birds.birds)):
        data["tr_alpha"][index] = sky_birds.bird_alpha()
    for key in GROUP_KEYS:
        if key == "ci":
            rows = sky_birds.clouds_and_fragments()
        elif key == "tr":
            rows = sky_birds.bird_rows()
        else:
            rows = groups.circles(key)
        for index, row in enumerate(rows):
            for suffix, value in zip(("tx", "ty", "tz", "sx", "sy", "active"), row):
                data[key + "_" + suffix][index] = value
        if key == "ci":
            gain = sky_birds.cloud_gain
        elif key == "tr":
            gain = sky_birds.bird_gain
        else:
            gain = groups.states[key]["gain"]
        data[key + "_gain"][0] = gain
        data[key + "_cutoff"][0] = 14000.0
    data["hands"][0] = len(hands_info)
    data["fps"][0] = min(st["fps"], 240.0)
    _write_channels(scriptOp, data)
