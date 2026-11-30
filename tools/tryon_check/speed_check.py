"""Speed work (2026-11-30): production renders before / after a speed-up must be pixel-identical.

    docker compose exec -T -e MODE=save backend python manage.py shell < tools/tryon_check/speed_check.py
    ... change the engine, docker compose restart backend worker ...
    docker compose exec -T -e MODE=compare backend python manage.py shell < tools/tryon_check/speed_check.py

Cases: every avatar x (T-shirts TSHIRTS in their own fit_mode, pants PANTS, outfit TSHIRTS[0] + PANTS[0]) and every
confirmed own body x the same, with render_flags("avatar" | "body") as the worker calls render_tryon, plus the
round 33 sized render (keep_shape layer with sized_scale, sized_sleeve="arm", variant C) of SIZED on every avatar.
save: writes the final images (PNG, lossless) + times to OUT. compare: diff px per case against them (exit 1 on any
diff) and the median time of RUNS renders before -> after.
"""
import json
import os
import statistics
import sys
import time
from unittest import mock

import cv2
import numpy as np

from apps.avatars.models import Avatar
from apps.bodies.models import Body
from apps.garments.landmark_checks import engine_landmarks
from apps.garments.models import Garment
from apps.tryon_engine import mls, warp
from apps.tryon_engine.flags import render_flags

MODE = os.environ.get("MODE", "compare")
OUT = os.environ.get("OUT", "/tmp/speed_base")
RUNS = int(os.environ.get("RUNS", "3"))
TSHIRTS = [int(v) for v in os.environ.get("TSHIRTS", "28,43,40,45").split(",") if v]
PANTS = [int(v) for v in os.environ.get("PANTS", "18,49").split(",") if v]
SIZED = int(os.environ.get("SIZED", "111"))
os.makedirs(OUT, exist_ok=True)


def load(pk):
    g = Garment.objects.filter(pk=pk).first()
    if g is None:
        return None
    return g, cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED), engine_landmarks(g.type, g.landmarks)


def sized_call(base, lm, item):
    g, gi, glm = item
    body_ppc = (float(lm["foot_bottom"]["y"]) - float(lm["head_top"]["y"])) / float(av.height_cm)
    spans = [(float(glm["armpit"]["right_x"]) - float(glm["armpit"]["left_x"])) / g.sizes["chest_width"],
             (float(glm["shoulder"]["right_x"]) - float(glm["shoulder"]["left_x"])) / g.sizes["shoulder_width"],
             (float(glm["hem"]["y"]) - float(glm["collar"]["y"])) / g.sizes["length"]]
    s = body_ppc / statistics.median(spans)
    real = mls.tshirt_layer
    big = cv2.resize(warp._bgra(base), (600, 1200))

    def layer(*a, **kw):
        return real(*a, **{**kw, "sized_scale": s, "sized_sleeve": "arm", "sleeve_variant": "C", "base": big,
                           "source": "avatar"})
    with mock.patch.object(mls, "tshirt_layer", side_effect=layer):
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], 1200, 600, fit_modes={"tshirt": "keep_shape"},
                                 **render_flags("avatar"))[0]


cases = []
items = {pk: load(pk) for pk in TSHIRTS + PANTS + [SIZED]}
items = {k: v for k, v in items.items() if v is not None}
bases = [(f"av{a.pk}", a, "avatar") for a in Avatar.objects.order_by("id")]
bases += [(f"body{b.pk}", b, "body") for b in Body.objects.filter(confirmed_at__isnull=False).order_by("id")[:3]]
for tag, obj, src in bases:
    base, lm = cv2.imread(obj.image.path, cv2.IMREAD_UNCHANGED), obj.landmarks
    flags = render_flags(src)
    combos = [[pk] for pk in TSHIRTS + PANTS if pk in items]
    if TSHIRTS and PANTS and TSHIRTS[0] in items and PANTS[0] in items:
        combos.append([TSHIRTS[0], PANTS[0]])
    for combo in combos:
        gs = [(items[pk][0].type, items[pk][1], items[pk][2]) for pk in combo]
        fm = {items[pk][0].type: items[pk][0].fit_mode for pk in combo}
        cases.append((f"{tag}_{'+'.join(map(str, combo))}", lambda base=base, lm=lm, gs=gs, fm=fm, flags=flags:
                      warp.render_tryon(base, lm, gs, 1200, 600, fit_modes=fm, **flags)[0]))
    if src == "avatar" and SIZED in items and items[SIZED][0].sizes:
        av = obj
        cases.append((f"{tag}_sized{SIZED}", lambda base=base, lm=lm, av=av: (globals().__setitem__("av", av),
                                                                              sized_call(base, lm, items[SIZED]))[1]))

times_path = f"{OUT}/times.json"
before = json.load(open(times_path)) if MODE == "compare" and os.path.exists(times_path) else {}
times, bad = {}, 0
for name, fn in cases:
    img = fn()  # warm-up and the image
    ts = []
    for _ in range(RUNS):
        getattr(warp, "_MEMO", {}).clear()  # a job is a fresh render: no memo from an earlier run of the same case
        t = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t)
    times[name] = round(statistics.median(ts), 3)
    path = f"{OUT}/{name}.png"
    if MODE == "save":
        cv2.imwrite(path, img)
        print(f"{name}: {times[name]} s")
    else:
        ref = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        diff = -1 if ref is None or ref.shape != img.shape else int(np.any(ref != img, axis=-1).sum())
        bad += diff != 0
        print(f"{name}: diff {diff} px, {before.get(name, '-')} -> {times[name]} s")
if MODE == "save":
    json.dump(times, open(times_path, "w"), indent=1)
else:
    tb = sum(before.get(k, 0) for k in times)
    print(f"TOTAL {round(tb, 2)} -> {round(sum(times.values()), 2)} s, cases with a diff: {bad} / {len(times)}")
    if bad:
        sys.exit(1)
