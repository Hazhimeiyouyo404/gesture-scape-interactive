"""Behavior checks for automatic clouds and gesture driven birds."""

import math
import random
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent


class SkyBirdTests(unittest.TestCase):
    def setUp(self):
        self.ns = {"math": math, "random": random.Random(41),
                   "_clamp": lambda x, lo, hi: max(lo, min(x, hi))}
        exec((HERE / "geometry_groups.py").read_text(encoding="utf-8"), self.ns)
        exec((HERE / "sky_birds.py").read_text(encoding="utf-8"), self.ns)
        self.sky = self.ns["SkyBirds"]()

    def hand(self, x, y, label):
        return [{"slot": 0, "world": [(x, y, 0.0)] * 21, "label": label}]

    def step(self, count, hands=None):
        for _ in range(count):
            self.sky.update(hands or [], 1 / 60)

    def test_clouds_loop_without_finger_control(self):
        first = self.sky.clouds[0].copy()
        self.step(60, self.hand(first["x"], first["y"], "Pointing_Up"))
        self.assertLess(self.sky.clouds[0]["x"], first["x"])
        self.step(60 * 22)
        self.assertEqual(len([cloud for cloud in self.sky.clouds if cloud]), 4)
        self.assertEqual(self.sky.cloud_gain, 0.0)

    def test_palm_fist_bursts_nearby_clouds_and_wind_fades(self):
        x, y = self.sky.clouds[0]["x"], self.sky.clouds[0]["y"]
        self.sky.update(self.hand(x, y, "Open_Palm"), 1 / 60)
        self.sky.update(self.hand(x, y, "None"), 1 / 60)
        self.sky.update(self.hand(x, y, "Closed_Fist"), 1 / 60)
        self.assertTrue(any(self.sky.fragments))
        self.assertGreater(self.sky.cloud_gain, 0)
        self.assertEqual(self.sky.bird_gain, self.ns["AUDIO_BASE_GAIN"])
        alphas = self.sky.cloud_alpha()
        self.assertEqual(len(alphas), 20)
        self.assertTrue(any(0 < alpha < 1 for alpha in alphas[4:]))
        self.step(180)
        self.assertTrue(all(not fragments for fragments in self.sky.fragments))
        self.assertLess(self.sky.cloud_gain, 0.15)
        self.assertTrue(all(cloud is not None for cloud in self.sky.clouds))

    def test_open_palm_sweep_scatters_and_returns_birds(self):
        x, y = self.ns["GROUPS"]["tr"]["home"]
        self.sky.update(self.hand(x - 0.20, y, "Open_Palm"), 1 / 60)
        self.sky.update(self.hand(x + 0.20, y, "Open_Palm"), 1 / 60)
        self.assertEqual(self.sky.bird_phase, "out")
        self.step(12)
        self.assertGreater(self.sky.bird_gain, 0.5)
        self.assertEqual(self.sky.cloud_gain, 0)
        while self.sky.bird_phase == "out":
            self.sky.update([], 1 / 60)
        self.assertEqual(self.sky.bird_phase, "hidden")
        self.assertEqual(self.sky.bird_alpha(), 0.0)
        self.step(60 * 6)
        self.assertEqual(self.sky.bird_phase, "hidden")
        self.step(60)
        self.assertEqual(self.sky.bird_phase, "fade")
        self.assertEqual(self.sky.bird_alpha(), 0.0)
        self.step(60)
        self.assertAlmostEqual(self.sky.bird_alpha(), 0.5, delta=0.03)
        for bird in self.sky.birds:
            self.assertAlmostEqual(bird["pos"][0], bird["home"][0], delta=1e-5)
            self.assertAlmostEqual(bird["pos"][1], bird["home"][1], delta=1e-5)
        self.step(60)
        self.assertEqual(self.sky.bird_phase, "idle")
        self.assertEqual(self.sky.bird_alpha(), 1.0)
        self.assertLess(self.sky.bird_gain, 0.35)
        for bird in self.sky.birds:
            self.assertAlmostEqual(bird["pos"][0], bird["home"][0], delta=0.12)


if __name__ == "__main__":
    unittest.main()
