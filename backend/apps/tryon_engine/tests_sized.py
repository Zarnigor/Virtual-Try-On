"""Sized render in production (docs/09 #134): mls.sized_scale_for, render_tryon(sized_scale=), the worker path.

The pixel gate (production = the run_sized ARM=1 benchmark, 0 px) is tools/tryon_check/prod_vs_bench.py (DB
garments with sizes); the task tests read testdata/tryon_neck/ (gitignored: real avatar photos).
"""
import json
from pathlib import Path
from unittest import mock, skipUnless

import cv2
import numpy as np
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings

from apps.avatars.models import Avatar
from apps.garments.models import Garment
from apps.outfits.models import Outfit
from apps.testing import MediaTestCase
from apps.tryon_engine import mls, tasks, warp

FIXTURE = Path(__file__).resolve().parent / "testdata" / "tryon_neck"
SIZES = {"chest_width": 50, "length": 70, "shoulder_width": 45}


def _glm(armpit=200.0, shoulder=180.0, length=280.0):
    return {"armpit": {"left_x": 100, "right_x": 100 + armpit}, "shoulder": {"left_x": 110, "right_x": 110 + shoulder},
            "collar": {"y": 20}, "hem": {"y": 20 + length}}


BODY = {"head_top": {"y": 50}, "foot_bottom": {"y": 1150}}


class SizedScaleTests(SimpleTestCase):
    def test_median_rule(self):
        # garment ppc: 200 / 50 = 4.0, 180 / 45 = 4.0, 280 / 70 = 4.0 -> 4.0; body ppc 1100 / 176 = 6.25
        self.assertAlmostEqual(mls.sized_scale_for(_glm(), SIZES, BODY, 176), 6.25 / 4.0)
        # 4.4, 4.0, 3.0 -> median 4.0 (the middle one, not the mean)
        self.assertAlmostEqual(mls.sized_scale_for(_glm(armpit=220, length=210), SIZES, BODY, 176), 6.25 / 4.0)

    def test_ppc_rounded_like_the_benchmark(self):
        s = mls.sized_scale_for(_glm(armpit=220, shoulder=181, length=200), SIZES, BODY, 176)  # median: shoulder
        self.assertEqual(s, 6.25 / round(181 / 45, 4))

    def test_missing_or_bad_values_give_none(self):
        for sizes, height, glm in (
                ({}, 176, _glm()), (None, 176, _glm()), ({**SIZES, "length": 0}, 176, _glm()),
                ({k: v for k, v in SIZES.items() if k != "shoulder_width"}, 176, _glm()),
                (SIZES, None, _glm()), (SIZES, 0, _glm()), (SIZES, 176, {}), (SIZES, 176, _glm(armpit=0))):
            self.assertIsNone(mls.sized_scale_for(glm, sizes, BODY, height), (sizes, height))
        self.assertIsNone(mls.sized_scale_for(_glm(), SIZES, {"head_top": {"y": 50}}, 176))


def _fake_layer(*args, **kw):
    info = {"engine": "mls", "pairs": {}, "rejected": [], "sleeve_hems": {}, "neck_opening": None,
            "tube": {"left": {"skipped": "no arm"}} if kw.get("sized_sleeve") == "arm" else {}}
    return np.zeros((1200, 600, 4), np.uint8), info


@skipUnless((FIXTURE / "expected").is_dir(), "tryon_neck fixture missing (see tests_neck_hole)")
class RenderTryonSizedTests(SimpleTestCase):
    def setUp(self):
        self.base = cv2.imread(str(FIXTURE / "avatars" / "2.png"), cv2.IMREAD_UNCHANGED)
        self.lm = json.loads((FIXTURE / "avatars" / "2.json").read_text())
        self.g = np.zeros((300, 300, 4), np.uint8)

    def _render(self, **kw):
        with mock.patch.object(mls, "tshirt_layer", side_effect=_fake_layer) as layer:
            _, warns, dbg = warp.render_tryon(self.base, self.lm, [("tshirt", self.g, {})], 1200, 600,
                                              fit_modes={"tshirt": "adapt"}, warp_engine="mls", **kw)
        return layer, warns, dbg

    def test_sized_runs_the_keep_shape_path_with_round_33(self):
        layer, _, dbg = self._render(sized_scale=0.41234, source="avatar")
        first = layer.call_args_list[0]
        self.assertEqual(first.args[4], "keep_shape")
        self.assertEqual(first.kwargs["sized_scale"], 0.41234)
        self.assertEqual(first.kwargs["sized_sleeve"], "arm")
        self.assertEqual(first.kwargs["source"], "avatar")
        self.assertEqual(first.kwargs["base"].shape, (1200, 600, 4))
        self.assertEqual(first.kwargs["sized_shoulder_lift"], "r34d")  # docs/09 #136, #137
        self.assertEqual(dbg["tshirt_config"]["fit_mode"], "keep_shape")

    def test_tube_skip_falls_back_to_round_31(self):
        layer, warns, dbg = self._render(sized_scale=0.4)
        self.assertEqual(len(layer.call_args_list), 2)
        self.assertEqual(layer.call_args_list[1].kwargs["sized_sleeve"], "adapt")
        self.assertEqual(layer.call_args_list[1].kwargs["sized_scale"], 0.4)
        self.assertEqual(dbg["tshirt_config"]["sized"], {"scale": 0.4, "sleeve": "adapt", "shoulder_lift": "r34d"})
        self.assertEqual(layer.call_args_list[1].kwargs["sized_shoulder_lift"], "r34d")
        self.assertIn("tube_fallback", dbg["quality_warnings"])

    def test_none_is_the_old_call(self):
        layer, _, dbg = self._render()
        self.assertEqual(layer.call_args_list[0].args[4], "adapt")
        self.assertNotIn("sized_scale", layer.call_args_list[0].kwargs)
        self.assertNotIn("sized", dbg["tshirt_config"])

    def test_parts_ignores_it(self):
        with mock.patch.object(mls, "tshirt_layer") as layer:
            _, _, dbg = warp.render_tryon(self.base, self.lm, [], 1200, 600, warp_engine="parts", sized_scale=0.4)
        layer.assert_not_called()
        self.assertNotIn("tshirt_config", dbg)


@skipUnless((FIXTURE / "expected").is_dir(), "tryon_neck fixture missing (see tests_neck_hole)")
@override_settings(TRYON_WARP="mls")
class SizedTaskTests(MediaTestCase):
    """The worker path: every T-shirt with sizes is sized; no height -> sized_skipped."""

    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.avatar = Avatar(sex="male", build="average", height_cm=176,
                             landmarks=json.loads((FIXTURE / "avatars" / "2.json").read_text()))
        self.avatar.image.save("a.png", ContentFile((FIXTURE / "avatars" / "2.png").read_bytes()), save=True)

    def _outfit(self, sizes):
        g = Garment(owner=self.user, type="tshirt", fit_mode="adapt", gender="unisex", sizes=sizes,
                    landmarks=json.loads((FIXTURE / "garments" / "40.json").read_text()))
        g.image.save("g.png", ContentFile((FIXTURE / "garments" / "40.png").read_bytes()), save=True)
        outfit = Outfit.objects.create(user=self.user, avatar=self.avatar)
        outfit.garments.add(g)
        return Outfit.objects.get(pk=outfit.pk), str(g.pk)

    def _warp(self, outfit):
        with mock.patch.object(warp, "render_tryon", wraps=warp.render_tryon) as rt:
            report = tasks._do_warp(outfit)
        return rt.call_args.kwargs["sized_scale"], report

    def test_sizes_give_a_sized_render(self):
        outfit, gid = self._outfit(SIZES)
        scale, report = self._warp(outfit)
        self.assertIsNotNone(scale)
        self.assertEqual(report["tshirt_config"][gid]["sized"], {"scale": round(scale, 4), "sleeve": "arm", "shoulder_lift": "r34d"})
        self.assertEqual(report["tshirt_config"][gid]["fit_mode"], "keep_shape")
        self.assertNotIn("sized_skipped", report["quality_warnings"])

    def test_no_height_renders_as_before(self):
        self.avatar.height_cm = None
        self.avatar.save()
        outfit, gid = self._outfit(SIZES)
        scale, report = self._warp(outfit)
        self.assertIsNone(scale)
        self.assertIn("sized_skipped", report["quality_warnings"])
        self.assertEqual(report["tshirt_config"][gid]["fit_mode"], "adapt")

    def test_no_sizes_renders_as_before(self):
        outfit, gid = self._outfit(None)
        scale, report = self._warp(outfit)
        self.assertIsNone(scale)
        self.assertNotIn("sized_skipped", report["quality_warnings"])
        self.assertNotIn("sized", report["tshirt_config"][gid])
