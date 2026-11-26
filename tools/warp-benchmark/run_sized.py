"""Sized T-shirt render (benchmark, NOT production): the garment drawn at its real size (cm) on the body.
Round 28: sized_scale; round 29: armpit / median ppc, seam floor, fitted cuffs, collar cap (docs/06).

    docker compose cp tools/warp-benchmark/. backend:/tmp/warp-benchmark
    docker compose exec -T -e GARMENTS=110,111,112 [-e PPC=median] [-e INSET=0] backend \
        python manage.py shell < tools/warp-benchmark/run_sized.py
    docker compose cp backend:/tmp/warp_benchmark/sized_<PPC>_inset<INSET>/. tools/warp-benchmark/out/sized_<PPC>_inset<INSET>/

GARMENTS = T-shirt ids (the size clones of one T-shirt, `manage.py clone_garment`); sizes read from the DB, columns
sorted by chest_width. Every avatar whose sex matches the garment gender (unisex = all) is a row; the first column is
the current production adapt render (sizes play no part there). Each sized cell: production render_tryon with
fit_modes keep_shape and production flags; only in this runner mls.tshirt_layer gets sized_scale=s,
sized_seam_inset=INSET, base (the avatar image) and source="avatar" (collar cap), and debug_map for the fold metric.
Labelled with the apps/sizing verdict for that avatar (ok / katta / mos emas), rendered anyway.

Scale: body_ppc = (foot_bottom.y - head_top.y) / height_cm. garment_ppc (px per cm) from three sources: armpit
landmark span / chest_width (the chart chest is armpit to armpit), shoulder span / shoulder_width, (hem.y - collar.y)
/ length (the back length starts at the collar row). PPC = armpit | shoulder | length | median (default: the median
of the three); s = body_ppc / garment_ppc[PPC]. A source more than 10 % from the median is reported as a warning
naming it (results "ppc_warning").

Per cell (results_sized.json): s, garment_ppc x3 + median + spread % + warning, collar shift wanted / used, cap
(none | tank | no_base) and the avatar's top edge row, hem target row (px, cm vs the body hem-rule row), drawn hem
row on the axis column, seam targets x (left, right; width px + cm), seam floor moves, side floor moves (pairs,
|dx| px), fold ratio, uncovered px (figure px between the body shoulder row and the body hem-rule row, arms
excluded, not covered; the same band for every size), excess px (garment px outside the figure dilated by 2 % of
the shoulder span), runtime s.
Outputs: sheet_sized.png (half size), results_sized.json, table_sized.md (every cell + first vs last size per
avatar), crop_sized_av<id>.png (2x shoulders and hem, one column per size), crop_sized_worst_<n>.png.
"""
import json
import os
import statistics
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
GARMENTS = [int(v) for v in os.environ.get("GARMENTS", "").split(",") if v]
if not GARMENTS:
    raise SystemExit("GARMENTS=<id,id,...> required (the size clones of one T-shirt)")
PPC = os.environ.get("PPC", "median")
if PPC not in ("armpit", "shoulder", "length", "median"):
    raise SystemExit("PPC must be armpit, shoulder, length or median")
INSET = float(os.environ.get("INSET", "0"))
PPC_WARN = 0.10  # a source farther than this from the median is reported
OUT = f"/tmp/warp_benchmark/sized_{PPC}_inset{INSET:g}"
os.makedirs(OUT, exist_ok=True)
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
    src = {"armpit": span(glm, "armpit") / sizes["chest_width"],
           "shoulder": span(glm, "shoulder") / sizes["shoulder_width"],
           "length": (f(glm["hem"]["y"]) - f(glm["collar"]["y"])) / sizes["length"]}
    med = statistics.median(src.values())
    out = {k: round(v, 4) for k, v in src.items()}
    out["median"] = round(med, 4)
    out["spread_pct"] = round(100 * (max(src.values()) - min(src.values())) / min(src.values()), 1)
    off = {k: round(100 * (v - med) / med, 1) for k, v in src.items() if abs(v - med) > PPC_WARN * med}
    out["warning"] = (", ".join(f"{k} {d:+}% from the median" for k, d in off.items())) if off else ""
    return out


def verdict(g, av):
    r = fit_gate.check_garment(g, fit_gate.sizes_from(av))
    if r.code:
        return r.code
    return "mos emas" if not r.fits else ("katta" if r.warnings else "ok")


def render(base, lm, gi, glm, fit_mode, s=None):
    if s is None:
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": fit_mode}, **flags)

    def sized_layer(*a, **kw):
        return REAL_LAYER(*a, **{**kw, "sized_scale": s, "sized_seam_inset": INSET, "debug_map": True,
                                 "base": cv2.resize(warp._bgra(base), (W, H)), "source": "avatar"})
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
print(f"PPC={PPC} INSET={INSET:g}")
for g in garments:
    p = garment_ppc(engine_landmarks("tshirt", g.landmarks), g.sizes)
    print(f"garment {g.pk} {g.name or ''} {g.sizes}: ppc {p}")

results, sheet_rows, cells_img = [], [], {}
for av in avatars:
    lm = av.landmarks
    base = cv2.imread(av.image.path, cv2.IMREAD_UNCHANGED)
    body_ppc = (f(lm["foot_bottom"]["y"]) - f(lm["head_top"]["y"])) / av.height_cm
    g0 = garments[0]
    img, _, _ = render(base, lm, cv2.imread(g0.image.path, cv2.IMREAD_UNCHANGED),
                       engine_landmarks("tshirt", g0.landmarks), "adapt")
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
               "verdict": v, "ppc_used": PPC, "inset": INSET, "engine": dbg.get("engine"),
               "body_ppc": round(body_ppc, 4), "garment_ppc": ppc, "ppc_warning": ppc["warning"],
               "runtime_s": round(rt, 3)}
        if sz is None:  # MLS fell back to parts: no sized render
            rec["error"] = "; ".join(warns)[:300]
        else:
            layer = dbg["tshirt_layer"]
            unc, exc = coverage(layer, base, lm, dbg)
            sl, sr = sz["shoulder_x"]
            rec.update(s=sz["s"], neck_dy_wanted=sz["neck_dy_wanted"], neck_dy=sz["neck_dy"], neck_cap=sz["neck_cap"],
                       avatar_top_edge_y=sz.get("avatar_top_edge_y"), hem_y=sz["hem_y"], body_hem_y=sz["body_hem_y"],
                       hem_vs_body_cm=round((sz["hem_y"] - sz["body_hem_y"]) / body_ppc, 1),
                       drawn_hem_y=drawn_hem(layer, lm), shoulder_x=[sl, sr],
                       shoulder_w_px=round(sr - sl, 1), shoulder_w_cm=round((sr - sl) / body_ppc, 1),
                       body_shoulder_w_px=round(span(lm, "shoulder"), 1), seam_floor_moved=sz["seam_floor_moved"],
                       floor_moved=sz["floor_moved"], floor_dx_px=sz["floor_dx_px"],
                       fold=round(bm.metrics(layer, info, lm)["fold"], 5), uncovered_px=unc, excess_px=exc,
                       rejected=info.get("rejected", []))
        results.append(rec)
        cells_img[(av.pk, g.pk)] = img
        cap = f" cap {rec['neck_cap']}" if sz and rec["neck_cap"] != "none" else ""
        row.append(label(img.copy(), [f"{name}: chest {g.sizes['chest_width']} cm", v,
                                      f"s {rec.get('s', '-')} ({PPC})" + ("" if sz else " (no sized render)"),
                                      f"collar dy {rec.get('neck_dy', '-')}/{rec.get('neck_dy_wanted', '-')}{cap}"]))
    sheet_rows.append(np.hstack(row))
    print(f"avatar {av.pk} done")

sheet = np.vstack(sheet_rows)
cv2.imwrite(f"{OUT}/sheet_sized.png", cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
with open(f"{OUT}/results_sized.json", "w") as fh:
    json.dump(results, fh, indent=1, default=str)

for av in avatars:  # 2x crops: shoulders (top) and hem (bottom), one column per size
    lm = av.landmarks
    ny, ay = int(f(lm["neck"]["y"])), int(f(lm["armpit"]["y"]))
    hy = int(pm.body_hem_y(lm))
    cols = []
    for g in garments:
        img = cells_img[(av.pk, g.pk)]
        col = np.vstack([img[max(ny - 20, 0):ay + 60, 60:540], img[max(hy - 120, 0):min(hy + 80, H), 60:540]])
        cols.append(label(cv2.resize(col, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
                          [g.name or f"#{g.pk}"], 0.9))
    cv2.imwrite(f"{OUT}/crop_sized_av{av.pk}.png", np.hstack(cols))

ok = [r for r in results if "fold" in r]
for n, r in enumerate(sorted(ok, key=lambda r: (-r["fold"], -r["uncovered_px"]))[:3], 1):
    lm = next(a for a in avatars if a.pk == r["avatar"]).landmarks
    crop = cells_img[(r["avatar"], r["garment"])][max(int(f(lm["neck"]["y"])) - 20, 0):
                                                   min(int(pm.body_hem_y(lm)) + 120, H), :]
    cv2.imwrite(f"{OUT}/crop_sized_worst_{n}.png",
                label(crop.copy(), [f"av{r['avatar']} {r['name']} fold {r['fold']} unc {r['uncovered_px']}"]))

lines = [f"PPC={PPC} INSET={INSET:g}", "",
         "| avatar | size | verdict | s | ppc armpit / shoulder / length / median (spread %) | warning | collar dy "
         "(wanted, cap) | hem y (vs body hem, cm) | drawn hem y | seam x L / R (width cm) | seam floor | side floor "
         "(dx px) | fold | uncovered | excess | runtime s |", "|" + "---|" * 16]
for r in results:
    if "fold" not in r:
        lines.append(f"| av{r['avatar']} | {r['name']} | {r['verdict']} | no sized render: {r.get('error', '')} |")
        continue
    p = r["garment_ppc"]
    lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['verdict']} | {r['s']} | {p['armpit']} / "
                 f"{p['shoulder']} / {p['length']} / {p['median']} ({p['spread_pct']}) | {p['warning'] or '-'} | "
                 f"{r['neck_dy']} ({r['neck_dy_wanted']}, {r['neck_cap']}) | {r['hem_y']} ({r['hem_vs_body_cm']:+}) | "
                 f"{r['drawn_hem_y']} | {r['shoulder_x'][0]} / {r['shoulder_x'][1]} ({r['shoulder_w_cm']}) | "
                 f"{r['seam_floor_moved']} | {r['floor_moved']} ({r['floor_dx_px']}) | {r['fold']} | "
                 f"{r['uncovered_px']} | {r['excess_px']} | {r['runtime_s']} |")
first, last = garments[0], garments[-1]
lines += ["", f"## Per avatar: {first.name or first.pk} -> {last.name or last.pk}", "",
          "| avatar | hem y px (cm) | seam L x | seam R x | seam width px (cm) | uncovered | excess | "
          "seam floor | side floor | collar dy (wanted, cap) |", "|---|---|---|---|---|---|---|---|---|---|"]
for av in avatars:
    a = next((r for r in ok if r["avatar"] == av.pk and r["garment"] == first.pk), None)
    b = next((r for r in ok if r["avatar"] == av.pk and r["garment"] == last.pk), None)
    if not a or not b:
        continue
    ppc = a["body_ppc"]
    dh, dw = b["hem_y"] - a["hem_y"], b["shoulder_w_px"] - a["shoulder_w_px"]
    lines.append(
        f"| av{av.pk} {a['build']} | {a['hem_y']} -> {b['hem_y']} ({dh:+.1f} px, {dh / ppc:+.1f} cm) | "
        f"{a['shoulder_x'][0]} -> {b['shoulder_x'][0]} | {a['shoulder_x'][1]} -> {b['shoulder_x'][1]} | "
        f"{a['shoulder_w_px']} -> {b['shoulder_w_px']} ({dw:+.1f} px, {dw / ppc:+.1f} cm) | "
        f"{a['uncovered_px']} -> {b['uncovered_px']} | {a['excess_px']} -> {b['excess_px']} | "
        f"{a['seam_floor_moved']} -> {b['seam_floor_moved']} | {a['floor_moved']} -> {b['floor_moved']} | "
        f"{a['neck_dy']} ({a['neck_dy_wanted']}, {a['neck_cap']}) -> {b['neck_dy']} ({b['neck_dy_wanted']}, "
        f"{b['neck_cap']}) |")
with open(f"{OUT}/table_sized.md", "w") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))
