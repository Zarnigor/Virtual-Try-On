"""Round 34b (docs/06 "Shoulder lift, round 34b"): the sized T-shirt's top edge between the collar and the shoulder
point is raised onto the body's shoulder curve after the warp: tshirt_layer(sized_shoulder_lift="r34b")
(mls.shoulder_lift) against "off" (production, round 30). (Round 34, more MLS slope pairs, failed and was removed:
new holes 929-1746, collar moved, docs/06.)

    docker compose exec -T [-e GARMENTS=110,111,112,113] [-e BODIES=24] [-e TAG=] python manage.py shell \
        backend python manage.py shell < tools/warp-benchmark/run_shoulder34b.py
    docker compose cp backend:/tmp/warp_benchmark/shoulder34b<TAG>/. tools/warp-benchmark/out/shoulder34b/

Both columns = production (render_tryon with the flags and sized_scale=mls.sized_scale_for, as tasks._do_warp);
"after" only patches tshirt_layer with sized_shoulder_lift="r34b". Rows = every avatar whose sex fits + BODIES (own bodies,
source "body"). Metrics per cell:
- gap_l / gap_r: per column from the shoulder point - 15 px to the collar target (each side), the figure px between
  the figure's top edge (from neck.y down) and the T-shirt's top edge (alpha >= 128) when the T-shirt starts lower;
- new_holes: figure px the "before" layer covers (alpha >= 128) and the "after" layer does not;
- neck_diff: layer px that differ inside the collar box (neck.y .. neck_c target y + 10, x between the neck_l / neck_r
  targets), must be 0;
- fold: px inside the layer where the warp map's Jacobian determinant is <= 0 (debug_map), before -> after (the
  lift runs after the warp, so the map is the same; kept as a check that nothing else changed);
- lift: columns raised, px added, largest raise (mls.shoulder_lift report).
Outputs: shoulders_<gid>.png (rows: subjects; columns before | after, shoulders 2x), full_<gid>.png (half size),
table.md, results.json.
"""
import json
import os
from unittest import mock

import cv2
import numpy as np

from apps.avatars.models import Avatar
from apps.bodies.models import Body
from apps.garments.landmark_checks import engine_landmarks
from apps.garments.models import Garment
from apps.tryon_engine import mls, warp
from apps.tryon_engine.flags import render_flags
from apps.tryon_engine.views import garment_fits_sex

GARMENTS = [int(v) for v in os.environ.get("GARMENTS", "110,111,112,113").split(",") if v]
BODIES = [int(v) for v in os.environ.get("BODIES", "24").split(",") if v]
OUT = "/tmp/warp_benchmark/shoulder34b" + os.environ.get("TAG", "")
os.makedirs(OUT, exist_ok=True)
REAL = mls.tshirt_layer


def render(base, lm, gi, glm, g, height, source, points):
    s = mls.sized_scale_for(glm, g.sizes, lm, height)

    def layer(*a, **kw):
        return REAL(*a, **{**kw, "debug_map": True, **({"sized_shoulder_lift": points} if points else {})})
    with mock.patch.object(mls, "tshirt_layer", side_effect=layer):
        img, _, dbg = warp.render_tryon(base, lm, [("tshirt", gi, glm)], 1200, 600, fit_modes={"tshirt": g.fit_mode},
                                        sized_scale=s, **render_flags(source))
    return img, dbg


def gaps(a, mask, lm, pairs):
    ny = int(lm["neck"]["y"])
    out = []
    for x0, x1 in ((int(lm["shoulder"]["left_x"]) - 15, int(pairs["neck_l"][1][0])),
                   (int(pairs["neck_r"][1][0]) + 1, int(lm["shoulder"]["right_x"]) + 15)):  # collar columns out
        n = 0
        for x in range(max(x0, 0), min(x1, 600)):
            gy = np.nonzero(a[:, x])[0]
            fy = np.nonzero(mask[ny:, x])[0]
            if len(gy) and len(fy):
                n += max(0, int(gy[0]) - (int(fy[0]) + ny))
        out.append(n)
    return out


def fold(dbg):
    mx, my = dbg["mls"]["map"]
    dxx, dxy = np.gradient(mx.astype(np.float64), axis=1), np.gradient(mx.astype(np.float64), axis=0)
    dyx, dyy = np.gradient(my.astype(np.float64), axis=1), np.gradient(my.astype(np.float64), axis=0)
    inside = dbg["tshirt_layer"][:, :, 3] >= 128
    return int(((dxx * dyy - dxy * dyx) <= 0)[inside].sum())


def crop(img, lm):
    y0 = max(int(lm["neck"]["y"]) - 40, 0)
    x0, x1 = max(int(lm["shoulder"]["left_x"]) - 50, 0), min(int(lm["shoulder"]["right_x"]) + 50, 600)
    return cv2.resize(np.ascontiguousarray(img[y0:y0 + 170, x0:x1]), None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)


def label(img, text):
    img = img.copy()
    cv2.putText(img, text, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    return img


def pad(imgs):
    w = max(i.shape[1] for i in imgs)
    return [cv2.copyMakeBorder(i, 0, 0, 0, w - i.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for i in imgs]


subjects = [(f"av{a.pk}", a, "avatar") for a in Avatar.objects.order_by("id")] + \
           [(f"body{b.pk}", b, "body") for b in Body.objects.filter(pk__in=BODIES).order_by("id")]
results, table = [], ["| garment | subject | gap L before -> after | gap R before -> after | new holes | neck diff | "
                      "fold before -> after | lift cols / px / max |", "|---|---|---|---|---|---|---|---|"]
for gid in GARMENTS:
    g = Garment.objects.get(pk=gid)
    gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
    glm = engine_landmarks("tshirt", g.landmarks)
    crops, fulls = [], []
    for name, subj, source in subjects:
        if not garment_fits_sex(g.gender, subj.sex):
            continue
        base = cv2.imread(subj.image.path, cv2.IMREAD_UNCHANGED)
        lm = subj.landmarks
        mask = warp.figure_mask(cv2.resize(warp._bgra(base), (600, 1200)))
        (ib, db), (ia, da) = (render(base, lm, gi, glm, g, subj.height_cm, source, p)
                              for p in (None, "r34b"))
        ab, aa = db["tshirt_layer"][:, :, 3] >= 128, da["tshirt_layer"][:, :, 3] >= 128
        pb = db["mls"]["pairs"]
        gb, ga = gaps(ab, mask, lm, pb), gaps(aa, mask, lm, da["mls"]["pairs"])
        holes = int((mask & ab & ~aa).sum())
        y0, y1 = int(lm["neck"]["y"]), int(pb["neck_c"][1][1]) + 10
        x0, x1 = int(pb["neck_l"][1][0]), int(pb["neck_r"][1][0]) + 1
        neck = int((db["tshirt_layer"][y0:y1, x0:x1] != da["tshirt_layer"][y0:y1, x0:x1]).any(2).sum())
        fb, fa = fold(db), fold(da)
        rec = {"garment": gid, "subject": name, "gap_before": gb, "gap_after": ga, "new_holes": holes,
               "neck_diff": neck, "fold": [fb, fa], "lift": [da["mls"]["sized"].get(k) for k in ("lift_cols", "lift_px", "lift_max")]}
        results.append(rec)
        print(rec)
        table.append(f"| #{gid} | {name} | {gb[0]} -> {ga[0]} | {gb[1]} -> {ga[1]} | {holes} | {neck} | {fb} -> {fa} | {' / '.join(map(str, rec['lift']))} |")
        crops.append(np.hstack([label(crop(ib, lm), f"{name} #{gid} round 30"),
                                np.full((340, 6, 3), 255, np.uint8), label(crop(ia, lm), "round 34b")]))
        fulls.append(np.hstack([label(ib, f"{name} #{gid} round 30"), label(ia, "round 34b")]))
    cv2.imwrite(f"{OUT}/shoulders_{gid}.png", np.vstack([np.vstack([c, np.full((6, c.shape[1], 3), 255, np.uint8)])
                                                         for c in pad(crops)]))
    cv2.imwrite(f"{OUT}/full_{gid}.png", cv2.resize(np.vstack(pad(fulls)), None, fx=0.5, fy=0.5,
                                                    interpolation=cv2.INTER_AREA))
tot = lambda k, i: sum(r[k][i] for r in results)  # noqa: E731
summary = (f"gap total before {tot('gap_before', 0) + tot('gap_before', 1)} -> after "
           f"{tot('gap_after', 0) + tot('gap_after', 1)}; new holes {sum(r['new_holes'] for r in results)}; "
           f"neck diff {sum(r['neck_diff'] for r in results)}; fold {tot('fold', 0)} -> {tot('fold', 1)}")
print(summary)
open(f"{OUT}/table.md", "w").write("\n".join(table + ["", summary]) + "\n")
json.dump(results, open(f"{OUT}/results.json", "w"), indent=1)
