"""Focused checks for the flat scene's interaction and embedded callback."""

import ast
import math
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flat_scene_v10


class FlatSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespace = {
            "math": math,
            "random": random.Random(8127),
            "INDEX_TIP": 8,
            "index_only_pose": lambda points: True,
            "_clamp": lambda value, lo, hi: max(lo, min(value, hi)),
        }
        exec(Path(__file__).with_name("geometry_groups.py").read_text(
            encoding="utf-8"), cls.namespace)

    def hand(self, x, y):
        points = [(0.0, 0.0, 0.0)] * 21
        points[8] = (x, y, 0.0)
        return [{"slot": 0, "world": points}]

    def test_drag_audio_and_return(self):
        cls = self.namespace["CircleGroups"]
        groups = cls()
        home = groups.states["ba"]["pos"][:]
        groups.update(self.hand(home[0], home[1]), 1 / 60)
        self.assertEqual(groups.active, "ba")
        for n in range(12):
            groups.update(self.hand(home[0] + 0.02 * (n + 1), home[1]), 1 / 60)
        self.assertGreater(groups.states["ba"]["gain"], 0.38)
        self.assertEqual(groups.states["sq"]["gain"], 0.28)
        for _ in range(90):
            groups.update(self.hand(home[0] + 0.24, home[1]), 1 / 60)
        dragged = groups.states["ba"]["pos"][0]
        for _ in range(35):
            groups.update(self.hand(home[0] + 0.24, home[1]), 1 / 60)
        self.assertAlmostEqual(groups.states["ba"]["pos"][0], dragged, delta=0.01)
        self.assertAlmostEqual(groups.states["ba"]["gain"], 0.28, delta=0.02)
        for _ in range(70):
            groups.update([], 1 / 60)
        self.assertAlmostEqual(groups.states["ba"]["pos"][0], home[0], delta=0.01)
        self.assertIsNone(groups.active)

    def test_groups_and_generated_callback(self):
        spec = self.namespace["GROUPS"]
        self.assertEqual([len(spec[k]["circles"]) for k in ("sq", "ba", "tr", "ci")],
                         [18, 10, 4, 9])
        cloud = spec["ci"]
        xs = [cloud["home"][0] + x for x, _, _ in cloud["circles"]]
        ys = [cloud["home"][1] + y for _, y, _ in cloud["circles"]]
        self.assertGreater(max(xs) - min(xs), 3.0)
        self.assertGreater(max(ys) - min(ys), 0.24)
        self.assertTrue(all(0.70 <= y <= 1.12 for y in ys))
        self.assertTrue(all(0.17 <= d <= 0.28 for _, _, d in cloud["circles"]))
        crowd = spec["ba"]["circles"]
        self.assertEqual(sorted(self.namespace["CROWD_ASSETS"]),
                         [1, 2, 2, 3, 4, 5, 6, 7, 8, 9])
        self.assertEqual(len(crowd), 10)
        self.assertGreater(max(x for x, _, _ in crowd) - min(x for x, _, _ in crowd),
                           1.90)
        self.assertNotAlmostEqual(crowd[0][0] + crowd[4][0], 0.0, delta=0.02)
        self.assertNotAlmostEqual(crowd[0][1], crowd[4][1], delta=0.02)
        self.assertGreater(min(y for _, y, _ in crowd[:5]),
                           max(y for _, y, _ in crowd[5:]))
        leaves = spec["sq"]["circles"]
        self.assertEqual(len(leaves), 18)
        self.assertEqual(set(self.namespace["LEAF_ASSETS"]), set(range(1, 6)))
        self.assertEqual(self.namespace["AUDIO_MOVE_MULTIPLIER"], 2.5)
        self.assertAlmostEqual(self.namespace["AUDIO_BASE_GAIN"], 0.28)
        callback = flat_scene_v10.callback_code()
        ast.parse(callback)
        for old in ("ShapeController", "ParticleSystem", "TrailHistory", "DotField"):
            self.assertNotIn(old, callback)
        for item in ("_prepare_audio_cache", "_write_slot", "class CircleGroups"):
            self.assertIn(item, callback)

    def test_flexible_tail_settles_and_can_be_selected(self):
        groups = self.namespace["CircleGroups"]()
        key = "sq"
        home = groups.states[key]["pos"][:]
        groups.update(self.hand(*home), 1 / 60)
        for n in range(15):
            groups.update(self.hand(home[0] + 0.045 * (n + 1), home[1]), 1 / 60)
        state = groups.states[key]
        offsets = [math.hypot(px - state["pos"][0] - cx,
                              py - state["pos"][1] - cy)
                   for (px, py), (cx, cy, _) in zip(state["circle_pos"],
                                                      self.namespace["GROUPS"][key]["circles"])]
        self.assertGreater(max(offsets), 0.08)
        self.assertLessEqual(max(offsets), self.namespace["TAIL_LIMIT"] + 1e-5)
        circle = state["circle_pos"][0][:]
        groups.update([], 1 / 60)
        self.assertGreater(math.hypot(state["circle_pos"][0][0] - circle[0],
                                      state["circle_pos"][0][1] - circle[1]), 0)
        self.assertLess(math.hypot(state["circle_pos"][0][0] - circle[0],
                                   state["circle_pos"][0][1] - circle[1]), 0.08)
        self.assertEqual(groups._select(state["circle_pos"][0]), key)
        for _ in range(90):
            groups.update([], 1 / 60)
        for _ in range(90):
            groups.update([], 1 / 60)
        self.assertAlmostEqual(state["pos"][0], home[0], delta=0.01)
        self.assertGreater(state["leaf_spread"], 1.20)
        for (px, py), (cx, cy, _) in zip(state["circle_pos"],
                                         self.namespace["GROUPS"][key]["circles"]):
            self.assertAlmostEqual(px, home[0] + cx * self.namespace["LEAF_IDLE_SPREAD"],
                                   delta=0.01)
            self.assertAlmostEqual(py, home[1] + cy * self.namespace["LEAF_IDLE_SPREAD"],
                                   delta=0.01)

    def test_leaves_expand_at_rest_and_compact_when_selected(self):
        groups = self.namespace["CircleGroups"]()
        state = groups.states["sq"]
        offsets = self.namespace["GROUPS"]["sq"]["circles"]
        first = state["circle_pos"][0][:]
        home = state["pos"][:]
        self.assertAlmostEqual(state["leaf_spread"], 1.25)
        self.assertAlmostEqual(first[0], home[0] + offsets[0][0] * 1.25)
        groups.update(self.hand(*first), 1 / 60)
        self.assertEqual(groups.active, "sq")
        for _ in range(90):
            groups.update(self.hand(*first), 1 / 60)
        self.assertLess(state["leaf_spread"], 1.04)
        self.assertAlmostEqual(state["leaf_spread"], 1.0, delta=0.04)
        self.assertAlmostEqual(state["circle_pos"][0][0],
                               state["pos"][0] + offsets[0][0], delta=0.02)
        groups.update([], 1 / 60)
        self.assertGreater(state["leaf_spread"], 0.0)

    def test_audio_motion_response_is_independent_of_tail_and_more_audible(self):
        groups = self.namespace["CircleGroups"]()
        key = "sq"
        home = groups.states[key]["pos"][:]
        groups.update(self.hand(*home), 1 / 60)
        for n in range(30):
            groups.update(self.hand(home[0] + 0.004 * (n + 1), home[1]), 1 / 60)
        self.assertGreater(groups.states[key]["gain"], 0.53)
        self.assertLessEqual(groups.states[key]["gain"], 0.70)
        self.assertEqual(groups.states["ba"]["gain"], 0.28)
        for n in range(60):
            groups.update(self.hand(home[0] + 0.12 + (n + 1) * 0.40 / 60,
                                    home[1]), 1 / 60)
        self.assertAlmostEqual(groups.states[key]["gain"], 0.70, delta=0.001)
        for _ in range(50):
            groups.update(self.hand(home[0] + 0.52, home[1]), 1 / 60)
        self.assertLess(groups.states[key]["gain"], 0.30)

    def test_leaf_selection_uses_image_extent_and_tree_audio(self):
        groups = self.namespace["CircleGroups"]()
        key = "sq"
        state = groups.states[key]
        px, py = state["circle_pos"][0]
        width, height = groups.circles(key)[0][3:5]
        self.assertAlmostEqual(width / height, 620 / 1073, places=4)
        tip_x = px + width * 0.45
        tip_y = py + height * 0.40
        self.assertEqual(groups._select((tip_x, tip_y)), key)
        groups.update(self.hand(tip_x, tip_y), 1 / 60)
        for n in range(24):
            groups.update(self.hand(tip_x + n * 0.006, tip_y), 1 / 60)
        self.assertEqual(groups.active, key)
        self.assertGreater(state["gain"], self.namespace["AUDIO_BASE_GAIN"])
        self.assertAlmostEqual(groups.states["ba"]["gain"],
                               self.namespace["AUDIO_BASE_GAIN"])
        groups.update([], 1 / 60)
        for _ in range(90):
            groups.update([], 1 / 60)
        self.assertAlmostEqual(state["pos"][0], self.namespace["GROUPS"][key]["home"][0],
                               delta=0.01)

    def test_crowd_gathers_toward_fingertip_inside_rectangle(self):
        groups = self.namespace["CircleGroups"]()
        key = "ba"
        state = groups.states[key]
        initial = [tuple(pos) for pos in state["circle_pos"]]
        source_x, source_y = initial[4]
        groups.update(self.hand(source_x, source_y), 1 / 60)
        self.assertEqual(groups.active, key)
        for _ in range(120):
            groups.update(self.hand(source_x, source_y), 1 / 60)
        self.assertGreater(state["pos"][0], self.namespace["GROUPS"][key]["home"][0] + 0.3)
        self.assertGreater(state["gather"], 0.95)
        self.assertAlmostEqual(state["gain"], self.namespace["AUDIO_BASE_GAIN"],
                               delta=0.01)
        left, right, bottom, top = self.namespace["CROWD_BOUNDS"]
        for i, (px, py, _, width, height, _) in enumerate(groups.circles(key)):
            self.assertGreaterEqual(px - width / 2, left - 1e-5)
            self.assertLessEqual(px + width / 2, right + 1e-5)
            self.assertGreaterEqual(py - height / 2, bottom - 1e-5)
            self.assertLessEqual(py + height / 2, top + 1e-5)
        groups.update([], 1 / 60)
        for _ in range(120):
            groups.update([], 1 / 60)
        self.assertAlmostEqual(state["pos"][0], self.namespace["GROUPS"][key]["home"][0],
                               delta=0.01)
        self.assertLess(state["gather"], 0.02)

    def test_idle_crowd_wanders_independently_with_random_pauses(self):
        groups = self.namespace["CircleGroups"]()
        state = groups.states["ba"]
        start = [pos[0] for pos in state["circle_pos"]]
        self.assertGreaterEqual(len({round(w["remaining"], 3) for w in state["wander"]}), 9)
        for _ in range(60 * 12):
            groups.update([], 1 / 60)
        end = [pos[0] for pos in state["circle_pos"]]
        self.assertGreater(sum(abs(a - b) for a, b in zip(start, end)), 0.08)
        self.assertGreater(len({round(x - y, 3) for x, y in zip(end, start)}), 3)
        self.assertTrue(all(abs(w["offset"]) <= self.namespace["CROWD_WANDER_RANGE"] + 1e-6
                            for w in state["wander"]))
        self.assertTrue(all(0 <= w["remaining"] <= 4
                            for w in state["wander"]))

    def test_nearer_crowd_members_follow_faster_than_far_members(self):
        groups = self.namespace["CircleGroups"]()
        state = groups.states["ba"]
        # Select one figure, then hold the fingertip at an off-center point so
        # members start at different distances from their attraction targets.
        x, y = state["circle_pos"][0]
        groups.update(self.hand(x, y), 1 / 60)
        target_x, target_y = x + 0.22, y + 0.05
        groups.update(self.hand(target_x, target_y), 1 / 60)
        distances = [math.hypot(target_x - px, target_y - py)
                     for px, py in state["circle_pos"]]
        nearest, farthest = distances.index(min(distances)), distances.index(max(distances))
        follow = self.namespace["_crowd_member_follow_tau"]
        near_tau = follow(nearest, (target_x, target_y), state["circle_pos"])
        far_tau = follow(farthest, (target_x, target_y), state["circle_pos"])
        self.assertAlmostEqual(far_tau / near_tau, 2.0)
        self.assertNotEqual(nearest, farthest)

    def test_autonomous_motion_freezes_during_control_and_resumes_after_release(self):
        groups = self.namespace["CircleGroups"]()
        state = groups.states["ba"]
        # Advance until one person has an active autonomous walk.
        for _ in range(240):
            groups.update([], 1 / 60)
        x, y = state["circle_pos"][4]
        groups.update(self.hand(x, y), 1 / 60)
        self.assertEqual(groups.active, "ba")
        frozen = [(w["offset"], w["remaining"], w["target"])
                  for w in state["wander"]]
        for _ in range(30):
            groups.update(self.hand(x, y), 1 / 60)
        self.assertEqual([(w["offset"], w["remaining"], w["target"])
                          for w in state["wander"]], frozen)
        groups.update([], 1 / 60)
        for _ in range(30):
            groups.update([], 1 / 60)
        self.assertTrue(any(w["offset"] != old[0]
                            for w, old in zip(state["wander"], frozen)))

    def test_non_crowd_drag_sensitivity_and_longer_tail(self):
        groups = self.namespace["CircleGroups"]()
        key = "sq"
        state = groups.states[key]
        px, py = state["circle_pos"][0]
        groups.update(self.hand(px, py), 1 / 60)
        for _ in range(60):
            groups.update(self.hand(px + 0.5, py), 1 / 60)
        self.assertAlmostEqual(state["pos"][0],
                               self.namespace["GROUPS"][key]["home"][0] + 0.5 * 1.025,
                               delta=0.01)
        self.assertAlmostEqual(self.namespace["TAIL_LIMIT"], 0.75)

    def test_drag_bounds_keep_every_group_inside_reacquirable_area(self):
        groups = self.namespace["CircleGroups"]()
        limit_x, limit_y = self.namespace["MOVE_LIMIT"]
        for key in ("sq", "ba"):
            spec = self.namespace["GROUPS"][key]
            state = groups.states[key]
            start = state["circle_pos"][0][:]
            groups.update(self.hand(*start), 1 / 60)
            self.assertEqual(groups.active, key)
            for n in range(60):
                groups.update(self.hand(start[0] + 0.10 * (n + 1),
                                        start[1] + 0.10 * (n + 1)), 1 / 60)
            for index, ((cx, cy, size), (px, py)) in enumerate(zip(
                    spec["circles"], state["circle_pos"])):
                half_x, half_y = self.namespace["_member_half_size"](key, index, size)
                left, right, bottom, top = (self.namespace["CROWD_BOUNDS"]
                    if key == "ba" else (-limit_x, limit_x,
                                         -self.namespace["TREE_MOVE_LIMIT_Y"],
                                         self.namespace["TREE_MOVE_LIMIT_Y"]))
                self.assertGreaterEqual(px - half_x, left - 0.02)
                self.assertLessEqual(px + half_x, right + 0.02)
                self.assertGreaterEqual(py - half_y, bottom - 0.02)
                self.assertLessEqual(py + half_y, top + 0.02)
            groups.update([], 1 / 60)

    def test_reselect_during_return_and_frame_rate(self):
        cls = self.namespace["CircleGroups"]
        results = []
        for fps in (30, 60):
            groups = cls()
            home = groups.states["ba"]["pos"][:]
            groups.update(self.hand(*home), 1 / fps)
            for frame in range(fps):
                groups.update(self.hand(home[0] + 0.45 * (frame + 1) / fps,
                                        home[1]), 1 / fps)
            groups.update([], 1 / fps)
            state = groups.states["ba"]
            drifting_x = state["circle_pos"][3][0]
            drifting_y = state["circle_pos"][3][1]
            groups.update(self.hand(drifting_x, drifting_y), 1 / fps)
            self.assertEqual(groups.active, "ba")
            held_x = state["pos"][0]
            for _ in range(fps):
                groups.update(self.hand(drifting_x, drifting_y), 1 / fps)
            self.assertGreater(abs(state["pos"][0] - held_x), 0.05)
            self.assertAlmostEqual(state["gain"], self.namespace["AUDIO_BASE_GAIN"],
                                   delta=0.02)
            groups.update([], 1 / fps)
            for _ in range(fps):
                groups.update([], 1 / fps)
            results.append(state["pos"][0])
        self.assertAlmostEqual(results[0], results[1], delta=0.015)

    def test_callback_cooks_without_a_camera(self):
        namespace = {"op": lambda path: None}
        exec(flat_scene_v10.callback_code(), namespace)
        namespace["_prepare_audio_cache"] = lambda: None
        namespace["_init_tracking"] = lambda: False

        class Channel:
            vals = None

        class ScriptOp:
            def __init__(self):
                self.channels = {}
                self.ordered = []

            def clear(self):
                self.channels.clear()
                self.ordered.clear()

            def appendChan(self, name):
                self.channels[name] = Channel()
                self.ordered.append(name)
                return None

            def __getitem__(self, index):
                return self.channels[self.ordered[index]]

        script = ScriptOp()
        namespace["_cook"](script)
        self.assertEqual(float(script.channels["sq_active"].vals[0]), 1.0)
        self.assertAlmostEqual(float(script.channels["ba_gain"].vals[0]), 0.28)
        self.assertEqual(float(script.channels["ci_cutoff"].vals[0]), 14000.0)
        self.assertEqual(float(script.channels["hands"].vals[0]), 0.0)
        self.assertEqual(sum(float(v) for v in script.channels["ba_active"].vals), 10.0)
        self.assertEqual(sum(float(v) for v in script.channels["sq_active"].vals), 18.0)
        first_width = float(script.channels["ba_sx"].vals[0])
        first_height = float(script.channels["ba_sy"].vals[0])
        self.assertAlmostEqual(first_width / first_height, 215 / 469, places=4)

    def test_saved_project_round_trip(self):
        with tempfile.TemporaryDirectory(prefix="td_flat_test_",
                                         dir=flat_scene_v10.ROOT) as scratch:
            project = Path(scratch) / "check.toe"
            shutil.copy2(flat_scene_v10.PROJECT, project)
            subprocess.run([str(flat_scene_v10.EXPANDER), project.name],
                           cwd=scratch, capture_output=True, check=False)
            base = Path(str(project) + ".dir") / flat_scene_v10.APP
            self.assertTrue((base / "post" / "background_render.parm").is_file())
            self.assertTrue((base / "scene" / "geo_trunk.parm").is_file())
            def parameters(path):
                return {parts[0]: parts[2] for line in path.read_text(encoding="utf-8").splitlines()
                        if len(parts := line.split()) == 3}

            camera = parameters(base / "scene" / "cam3d.parm")
            plane = parameters(base / "scene" / "geo_trunk" / "trunk_plane.parm")
            canopy = self.namespace["GROUPS"]["sq"]
            self.assertAlmostEqual(canopy["home"][1], 0.056 + 0.647770559122264,
                                   delta=0.001)
            self.assertGreater(max(canopy["home"][1] + y *
                                   self.namespace["LEAF_IDLE_SPREAD"]
                                   for _, y, _ in canopy["circles"]), 1.10)
            self.assertAlmostEqual(float(plane["sizex"]) / float(plane["sizey"]),
                                   1304 / 1206, places=4)
            self.assertTrue((base / "scene" / "geo_trunk.gnode").is_file())
            self.assertTrue((base / "scene" / "image_trunk.parm").is_file())
            self.assertIn("image_trunk", (base / "scene" / "mat_trunk.parm")
                          .read_text(encoding="utf-8"))
            background_render = (base / "post" / "background_render.parm").read_text(
                encoding="utf-8")
            self.assertNotIn("/scene/geo_trunk", background_render)
            background_select = (base / "post" / "background_select.parm").read_text(
                encoding="utf-8")
            self.assertIn("/post/background_flat", background_select)
            flat_background = (base / "post" / "background_flat.parm").read_text(
                encoding="utf-8")
            self.assertIn("background_paper_grass_trunk_raised.png", flat_background)
            from PIL import Image
            with Image.open(flat_scene_v10.ROOT / "td_gesture" / "media" /
                            "background_paper_grass_trunk_raised.png") as artwork:
                self.assertEqual(artwork.size, (1280, 720))
                self.assertLess(min(artwork.getpixel((378, 350))), 100)
            callback = (base / "track" / "callbacks.text").read_bytes()
            payload = callback[27:]
            self.assertEqual(int.from_bytes(callback[23:27], "big"), len(payload))
            self.assertEqual(payload.decode("utf-8"), flat_scene_v10.callback_code())
            render = (base / "post" / "render.parm").read_text(encoding="utf-8")
            self.assertNotIn("geo_fx", render)
            self.assertNotIn("geo_trail", render)
            self.assertIn("geo_joints", render)
            self.assertNotIn("geo_bar", render)
            self.assertNotIn("geo_square", render)
            for i in range(1, 19):
                geo = base / "scene" / ("geo_leaf_%02d.parm" % i)
                data = geo.read_text(encoding="utf-8")
                self.assertIn("sq_tx", data)
                self.assertIn("sq_sy", data)
                self.assertIn("geo_leaf_%02d" % i, render)
            for i in range(1, 6):
                image = (base / "scene" / ("image_leaf_%02d.parm" % i)).read_text(
                    encoding="utf-8")
                material = (base / "scene" / ("mat_leaf_%02d.parm" % i)).read_text(
                    encoding="utf-8")
                self.assertIn("leaf_%02d.png" % i, image)
                self.assertIn("colormap 0 /project1/gesture_app/scene/image_leaf_%02d" % i,
                              material)
                self.assertIn("blending 0 on", material)
                self.assertIn("texture 0 rowcol", (base / "scene" /
                    ("geo_leaf_%02d" % i) / "image_plane.parm").read_text(encoding="utf-8"))
            for i in range(1, 11):
                geo = base / "scene" / ("geo_crowd_%02d.parm" % i)
                data = geo.read_text(encoding="utf-8")
                self.assertIn("ba_tx", data)
                self.assertIn("ba_sy", data)
                self.assertIn("geo_crowd_%02d" % i, render)
            for i in range(1, 10):
                image = (base / "scene" / ("image_crowd_%02d.parm" % i)).read_text(
                    encoding="utf-8")
                material = (base / "scene" / ("mat_crowd_%02d.parm" % i)).read_text(
                    encoding="utf-8")
                self.assertIn("crowd_person_%02d.png" % i, image)
                self.assertIn("colormap 0 /project1/gesture_app/scene/image_crowd_%02d" % i,
                              material)
                self.assertIn("blending 0 on", material)
            for key in ("sq", "ci", "tr", "ba"):
                material = (base / "scene" / ("mat_image_" + key + ".parm")
                            ).read_text(encoding="utf-8")
                self.assertNotIn("colormap", material)
                volume = (base / "audio" / ("audio_" + key + ".parm")
                          ).read_text(encoding="utf-8")
                self.assertIn(key + "_gain", volume)
            self.assertIn("clampoutput 0 on", (base / "audio" / "audio_out.parm")
                          .read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
