"""Round 28 (benchmark, NOT production): the T-shirt drawn at its real size (cm) on the body.

    docker compose cp tools/warp-benchmark/. backend:/tmp/warp-benchmark
    docker compose exec -T -e GARMENTS=110,111,112 backend python manage.py shell < tools/warp-benchmark/run_sized.py
    docker compose cp backend:/tmp/warp_benchmark/sized/. tools/warp-benchmark/out/

GARMENTS = T-shirt ids (the S..XL clones of one T-shirt, `manage.py clone_garment`); sizes read from the DB, columns
sorted by chest_width. Every avatar whose sex matches the garment gender (unisex = all) is a row; the first column is
the current production adapt render (sizes play no part there). Each sized cell: production render_tryon with
fit_modes keep_shape and production flags; only in this runner mls.tshirt_layer gets `sized_scale=s` (and
debug_map for the fold metric). Labelled with the apps/sizing verdict for that avatar (ok / katta / mos emas),
rendered anyway.

Scale: body_ppc = (foot_bottom.y - head_top.y) / height_cm; garment_ppc from the chest landmark span / chest_width
(drives s by default; PPC=shoulder or PPC=length picks another), the shoulder span / shoulder_width and (hem.y - collar.y) / length (the chart's back length starts at the
collar row); s = body_ppc / garment_ppc_chest.

Per cell (results_sized.json): s, garment_ppc x3 + spread %, neck_dy, hem target row (px, and cm vs the body hem
rule row), drawn hem row on the axis column, shoulder seam targets x (left, right; width px + cm), floor moved
(pairs, total |dx| px), fold ratio, uncovered px (figure px between the body shoulder row and the body hem-rule row,
arms excluded, not covered; the same band for every size), excess px (garment px outside the figure dilated by 2 %
of the shoulder span), runtime s.
Outputs: sheet_sized.png (half size), results_sized.json, table_sized.md (incl. S vs XL growth per avatar),
crop_sized_<avatar>.png (2x shoulders and hem, one column per size), crop_sized_worst_<n>.png (the 3 worst cells by
fold, then uncovered; torso crop).
"""
import json
import os
import sys
import time
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, "/tmp/warp-benchmark")
import mls as bm  # noqa: E402

from apps.avatars.models import Avatar  # noqa: E402
from apps.garments.landmark_checks import engine_landmarks  # noqa: E402
from apps.garments.models import Garment  # noqa: E402
from apps.tryon_engine import fit_gate, mls as pm, warp  # noqa: E402
from apps.tryon_engine.flags import render_flags  # noqa: E402
from apps.tryon_engine.views import garment_fits_sex  # noqa: E402

H, W = 1200, 600
OUT = "/tmp/warp_benchmark/sized"
os.makedirs(OUT, exist_ok=True)
GARMENTS = [int(v) for v in os.environ.get("GARMENTS", "").split(",") if v]
PPC = os.environ.get("PPC", "chest")  # which garment px-per-cm drives s: chest (spec) / shoulder / length
if PPC not in ("chest", "shoulder", "length"):
    raise SystemExit("PPC must be chest, shoulder or length")
if not GARMENTS:
    raise SystemExit("GARMENTS=<id,id,...> required (the size clones of one T-shirt)")
flags = render_flags("avatar")
REAL_LAYER = pm.tshirt_layer
f = float


def label(img, lines, scale=0.45):
    for i, text in enumerate(lines):
        y = 16 + 17 * i
        for col, th in (((255, 255, 255), 3), ((0, 0, 0), 1)):
            cv2.putText(img, text, (5, y), cv2.FONT_HERSHEY_SIMPLEX, scale, col, th, cv2.LINE_AA)
    return img


def span(lm, row):
    return f(lm[row]["right_x"]) - f(lm[row]["left_x"])


def garment_ppc(glm, sizes):
    ppc = {"chest": span(glm, "chest") / sizes["chest_width"],
           "shoulder": span(glm, "shoulder") / sizes["shoulder_width"],
           "length": (f(glm["hem"]["y"]) - f(glm["collar"]["y"])) / sizes["length"]}
    vals = list(ppc.values())
    ppc = {k: round(v, 4) for k, v in ppc.items()}
    ppc["spread_pct"] = round(100 * (max(vals) - min(vals)) / min(vals), 1)
    return ppc


def verdict(g, av):
    r = fit_gate.check_garment(g, fit_gate.sizes_from(av))
    if r.code:
        return r.code
    return "mos emas" if not r.fits else ("katta" if r.warnings else "ok")


def render(base, lm, gi, glm, fit_mode, s=None):
    if s is None:
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": fit_mode}, **flags)

    def sized_layer(*a, **kw):
        return REAL_LAYER(*a, **{**kw, "sized_scale": s, "debug_map": True})
    with mock.patch.object(pm, "tshirt_layer", side_effect=sized_layer):
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": "keep_shape"}, **flags)


def drawn_hem(layer, lm):
    x = int(round(pm.prod._crotch_x(lm)))
    ys = np.nonzero(layer[:, x, 3] >= 128)[0]
    return int(ys.max()) if len(ys) else None


def coverage(layer, base, lm, dbg):
    mask = warp.figure_mask(cv2.resize(warp._bgra(base), (W, H)))
    cover = layer[:, :, 3] >= 128
    band = np.zeros_like(cover)
    band[int(f(lm["shoulder"]["y"])):int(pm.body_hem_y(lm)) + 1] = True
    arms = dbg.get("arm_mask")
    body = mask & ~arms if arms is not None else mask
    k = max(int(0.02 * span(lm, "shoulder")), 1) * 2 + 1
    near = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    return int((band & body & ~cover).sum()), int((cover & ~near).sum())


garments = sorted((Garment.objects.get(pk=i) for i in GARMENTS), key=lambda g: g.sizes["chest_width"])
for g in garments:
    if g.type != "tshirt" or not g.sizes:
        raise SystemExit(f"garment {g.pk}: a T-shirt with sizes is required")
avatars = [a for a in Avatar.objects.order_by("id") if all(garment_fits_sex(g.gender, a.sex) for g in garments)]

results, sheet_rows, cells_img = [], [], {}
for av in avatars:
    lm = av.landmarks
    base = cv2.imread(av.image.path, cv2.IMREAD_UNCHANGED)
    body_ppc = (f(lm["foot_bottom"]["y"]) - f(lm["head_top"]["y"])) / av.height_cm
    g0 = garments[0]
    img, _, _ = render(base, lm, cv2.imread(g0.image.path, cv2.IMREAD_UNCHANGED), engine_landmarks("tshirt", g0.landmarks),
                       "adapt")
    row = [label(img.copy(), [f"av{av.pk} {av.sex} {av.build}", "current adapt"])]
    for g in garments:
        gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
        glm = engine_landmarks("tshirt", g.landmarks)
        ppc = garment_ppc(glm, g.sizes)
        s = body_ppc / ppc[PPC]
        t0 = time.perf_counter()
        img, warns, dbg = render(base, lm, gi, glm, "keep_shape", s)
        rt = time.perf_counter() - t0
        info = dbg.get("mls") or {}
        sz = info.get("sized")
        name = g.name or f"#{g.pk}"
        v = verdict(g, av)
        rec = {"avatar": av.pk, "build": f"{av.sex} {av.build}", "garment": g.pk, "name": name, "sizes": g.sizes,
               "verdict": v, "ppc_used": PPC, "engine": dbg.get("engine"), "body_ppc": round(body_ppc, 4), "garment_ppc": ppc,
               "runtime_s": round(rt, 3)}
        if sz is None:  # MLS fell back to parts: no sized render
            rec["error"] = "; ".join(warns)[:300]
        else:
            layer = dbg["tshirt_layer"]
            unc, exc = coverage(layer, base, lm, dbg)
            sl, sr = sz["shoulder_x"]
            rec.update(s=sz["s"], neck_dy=sz["neck_dy"], hem_y=sz["hem_y"], body_hem_y=sz["body_hem_y"],
                       hem_vs_body_cm=round((sz["hem_y"] - sz["body_hem_y"]) / body_ppc, 1),
                       drawn_hem_y=drawn_hem(layer, lm), shoulder_x=[sl, sr],
                       shoulder_w_px=round(sr - sl, 1), shoulder_w_cm=round((sr - sl) / body_ppc, 1),
                       body_shoulder_w_px=round(span(lm, "shoulder"), 1),
                       floor_moved=sz["floor_moved"], floor_dx_px=sz["floor_dx_px"],
                       fold=round(bm.metrics(layer, info, lm)["fold"], 5), uncovered_px=unc, excess_px=exc,
                       rejected=info.get("rejected", []))
        results.append(rec)
        cells_img[(av.pk, g.pk)] = img
        row.append(label(img.copy(), [f"{name}: chest {g.sizes['chest_width']} cm", v,
                                      f"s {rec.get('s', '-')} ({PPC})" + ("" if sz else " (no sized render)")]))
    sheet_rows.append(np.hstack(row))
    print(f"avatar {av.pk} done")

sheet = np.vstack(sheet_rows)
cv2.imwrite(f"{OUT}/sheet_sized.png", cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
with open(f"{OUT}/results_sized.json", "w") as fh:
    json.dump(results, fh, indent=1, default=str)

# 2x crops per avatar: shoulders (top) and hem (bottom), one column per size
for av in avatars:
    lm = av.landmarks
    ny, ay = int(f(lm["neck"]["y"])), int(f(lm["armpit"]["y"]))
    hy = int(pm.body_hem_y(lm))
    cols = []
    for g in garments:
        img = cells_img[(av.pk, g.pk)]
        top = img[max(ny - 20, 0):ay + 60, 60:540]
        bot = img[max(hy - 120, 0):min(hy + 80, H), 60:540]
        col = np.vstack([top, bot])
        cols.append(label(cv2.resize(col, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
                          [g.name or f"#{g.pk}"], 0.9))
    cv2.imwrite(f"{OUT}/crop_sized_av{av.pk}.png", np.hstack(cols))

ok = [r for r in results if "fold" in r]
worst = sorted(ok, key=lambda r: (-r["fold"], -r["uncovered_px"]))[:3]
for n, r in enumerate(worst, 1):
    av = next(a for a in avatars if a.pk == r["avatar"])
    lm = av.landmarks
    img = cells_img[(r["avatar"], r["garment"])]
    crop = img[max(int(f(lm["neck"]["y"])) - 20, 0):min(int(pm.body_hem_y(lm)) + 120, H), :]
    cv2.imwrite(f"{OUT}/crop_sized_worst_{n}.png",
                label(crop.copy(), [f"av{r['avatar']} {r['name']} fold {r['fold']} unc {r['uncovered_px']}"]))

# table + S vs XL growth per avatar (first vs last column)
lines = ["| avatar | size | verdict | s | ppc chest / shoulder / length (spread %) | neck dy | hem target y "
         "(vs body hem, cm) | drawn hem y | seam x L / R (width cm) | floor moved (dx px) | fold | uncovered | "
         "excess | runtime s |", "|" + "---|" * 14]
for r in results:
    if "fold" not in r:
        lines.append(f"| av{r['avatar']} | {r['name']} | {r['verdict']} | no sized render: {r.get('error', '')} |")
        continue
    p = r["garment_ppc"]
    lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['verdict']} | {r['s']} | {p['chest']} / "
                 f"{p['shoulder']} / {p['length']} ({p['spread_pct']}) | {r['neck_dy']} | {r['hem_y']} "
                 f"({r['hem_vs_body_cm']:+}) | {r['drawn_hem_y']} | {r['shoulder_x'][0]} / {r['shoulder_x'][1]} "
                 f"({r['shoulder_w_cm']}) | {r['floor_moved']} ({r['floor_dx_px']}) | {r['fold']} | "
                 f"{r['uncovered_px']} | {r['excess_px']} | {r['runtime_s']} |")
first, last = garments[0], garments[-1]
lines += ["", f"## Growth {first.name or first.pk} -> {last.name or last.pk} per avatar", "",
          "| avatar | hem y px (cm) | drawn hem y px | seam L x px | seam R x px | seam width px (cm) |",
          "|---|---|---|---|---|---|"]
for av in avatars:
    a = next((r for r in ok if r["avatar"] == av.pk and r["garment"] == first.pk), None)
    b = next((r for r in ok if r["avatar"] == av.pk and r["garment"] == last.pk), None)
    if not a or not b:
        continue
    ppc = a["body_ppc"]
    dh = b["hem_y"] - a["hem_y"]
    dw = b["shoulder_w_px"] - a["shoulder_w_px"]
    lines.append(f"| av{av.pk} {a['build']} | {a['hem_y']} -> {b['hem_y']} ({dh:+.1f} px, {dh / ppc:+.1f} cm) | "
                 f"{a['drawn_hem_y']} -> {b['drawn_hem_y']} | {a['shoulder_x'][0]} -> {b['shoulder_x'][0]} | "
                 f"{a['shoulder_x'][1]} -> {b['shoulder_x'][1]} | {a['shoulder_w_px']} -> {b['shoulder_w_px']} "
                 f"({dw:+.1f} px, {dw / ppc:+.1f} cm) |")
with open(f"{OUT}/table_sized.md", "w") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))
