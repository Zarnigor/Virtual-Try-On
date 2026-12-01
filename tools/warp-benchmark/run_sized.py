"""Sized T-shirt render (benchmark, NOT production): the garment drawn at its real size (cm) on the body.
Round 28: sized_scale; round 29: armpit / median ppc, seam floor, fitted cuffs, collar cap; round 30: shoulders rest
on the body (seam y floor + slope pair), sleeve cap SLEEVE_RATIO; round 31: sized_sleeve="adapt" (the production adapt
sleeve rule from the final shoulder targets, armpit on the body's armpit row); round 33 (ARM=1): columns round 31 |
round 33 (sized_sleeve="arm", the sleeve redrawn along the arm by the tube) per size, gate "new holes vs r31" (docs/06).

    docker compose cp tools/warp-benchmark/. backend:/tmp/warp-benchmark
    docker compose exec -T -e GARMENTS=110,111,112 [-e PPC=median] [-e INSET=0] [-e SLEEVE_RATIO=1.35] \
        [-e SHOULDER_REST=1] [-e SLEEVE_VARIANT=r7] [-e CROP_AVATARS=4,5] \
        backend python manage.py shell < tools/warp-benchmark/run_sized.py
    docker compose cp backend:/tmp/warp_benchmark/<run>/. tools/warp-benchmark/out/<run>/
    (<run> = sized31_<PPC>_ratio<SLEEVE_RATIO>_<SLEEVE_VARIANT>, printed first)

GARMENTS = T-shirt ids (the size clones of one T-shirt, `manage.py clone_garment`); sizes read from the DB, columns
sorted by chest_width. Rows = every avatar whose sex matches the garment gender (unisex = all). Columns: the current
production adapt render | each size, round 30 (sized_sleeve="r30", the production sleeve variant) | each size,
round 31 (sized_sleeve="adapt", sleeve_variant=SLEEVE_VARIANT) | the largest size, round 31 with variant C.
Sized cell: production render_tryon with fit_modes keep_shape and production flags; only in this runner
mls.tshirt_layer gets sized_scale=s, sized_seam_inset=INSET, sized_sleeve_ratio=SLEEVE_RATIO,
sized_shoulder_rest=SHOULDER_REST, sized_sleeve, sleeve_variant (round 31 only), base (the avatar image),
source="avatar" and debug_map. Every size is rendered and labelled with the apps/sizing verdict for that avatar
(ok / katta / mos emas): the benchmark does not go through the fit gate (production refuses "mos emas" with
SIZE_MISMATCH; owner 2026-11-27: render them all, labelled).
PLAN_B=1 (round 32): the plan B comparison instead (run sized32_planB_<PPC>): compare_sized_planB.png (current adapt |
sized round 31 C per size | plan B overlay per size), planB_sleeve_check.png (per avatar: the x1.0 cell | the widest
plan B cell round 30 / split / overlay, 2x), table_planB.md, results_planB.json; see plan_b_layer.

Scale: body_ppc = (foot_bottom.y - head_top.y) / height_cm. garment_ppc from the armpit span / chest_width, the
shoulder span / shoulder_width and (hem.y - collar.y) / length; PPC = armpit | shoulder | length | median (default).
s = body_ppc / garment_ppc[PPC].
Metrics per cell and side:
- arm_band_skin_px: figure px not covered by the T-shirt (alpha < 128) outward of the body armpit x, from the round 8b
  band top (shoulder row - 0.08 x shoulder span) down to the cell's cuff line (through the cuff_out / cuff_in
  targets): the deltoid / upper-arm skin the sleeve should cover;
- cuff_wave_px: the drawn sleeve end along the arm direction, sampled at 15 points across the cuff (10-90 %), max -
  min of its offset from the cuff line (knobs / ruffles; 0 = a straight cuff);
- gap px (figure px between the shoulder row and the hem-rule row, arms excluded, not covered), excess px (garment px
  outside the figure dilated by 2 % of the shoulder span), fold, cuff / arm width ratio, sleeve length (shoulder
  target -> cuff middle target, px and cm) vs the chart's sleeve_length (when the garment has one), shoulder top
  skin (round 8b band on the body shoulder points), runtime.
Outputs: sheet_sized.png (half size), results_sized.json, table_sized.md, crop_sleeves_av<id>.png (2x shoulders +
sleeves, one row per size, columns round 30 | round 31).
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
import mls_fitted as mf  # noqa: E402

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
RATIO = float(os.environ.get("SLEEVE_RATIO", str(pm.SLEEVE_MAX_ARM_RATIO)))
REST = os.environ.get("SHOULDER_REST", "1") == "1"
VARIANT = os.environ.get("SLEEVE_VARIANT", "r7")
if VARIANT not in pm.SLEEVE_VARIANTS:
    raise SystemExit(f"SLEEVE_VARIANT must be one of {pm.SLEEVE_VARIANTS}")
CROP_AVATARS = [int(v) for v in os.environ.get("CROP_AVATARS", "4,5").split(",") if v]
PLAN_B = os.environ.get("PLAN_B", "0") == "1"
ARM = os.environ.get("ARM", "0") == "1"  # round 33: columns round 31 | round 33 (sized_sleeve="arm") per size
RUN = f"sized32_planB_{PPC}" if PLAN_B else (f"sized33_arm_{PPC}_{VARIANT}" if ARM else
                                             f"sized31_{PPC}_ratio{RATIO:g}_{VARIANT}")
OUT = f"/tmp/warp_benchmark/{RUN}"
os.makedirs(OUT, exist_ok=True)
flags = render_flags("avatar")
REAL_LAYER = pm.tshirt_layer
WAVE_SAMPLES = 15
WAVE_REACH = 40  # px along the arm direction, each way from the cuff line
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
    out = {k: round(v, 4) for k, v in src.items()}
    out["median"] = round(statistics.median(src.values()), 4)
    return out


def verdict(g, av):
    r = fit_gate.check_garment(g, fit_gate.sizes_from(av))
    if r.code:
        return r.code
    return "mos emas" if not r.fits else ("katta" if r.warnings else "ok")


def render_adapt(base, lm, gi, glm):
    return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": "adapt"}, **flags)


def render_sized(base, lm, gi, glm, s, mode, variant=None):
    extra = {"sized_sleeve": mode}
    if variant is not None:
        extra["sleeve_variant"] = variant

    def sized_layer(*a, **kw):
        return REAL_LAYER(*a, **{**kw, "sized_scale": s, "sized_seam_inset": INSET, "sized_sleeve_ratio": RATIO,
                                 "sized_shoulder_rest": REST, "debug_map": True, **extra,
                                 "base": cv2.resize(warp._bgra(base), (W, H)), "source": "avatar"})
    with mock.patch.object(pm, "tshirt_layer", side_effect=sized_layer):
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": "keep_shape"}, **flags)


def figure_mask(base):
    return warp.figure_mask(cv2.resize(warp._bgra(base), (W, H)))


def coverage(layer, mask, lm, dbg):
    cover = layer[:, :, 3] >= 128
    band = np.zeros_like(cover)
    band[int(f(lm["shoulder"]["y"])):int(pm.body_hem_y(lm)) + 1] = True
    arms = dbg.get("arm_mask")
    body = mask & ~arms if arms is not None else mask
    k = max(int(0.02 * span(lm, "shoulder")), 1) * 2 + 1
    near = cv2.dilate(mask.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    return int((band & body & ~cover).sum()), int((cover & ~near).sum())


def shoulder_top(layer, mask, lm):
    anchor = {"shoulder_l": (None, (f(lm["shoulder"]["left_x"]), f(lm["shoulder"]["y"]))),
              "shoulder_r": (None, (f(lm["shoulder"]["right_x"]), f(lm["shoulder"]["y"])))}
    return mf.shoulder_top_skin_px(layer, mask, mf.shoulder_top_boxes(anchor, lm, {}))["total"]


def cuff_geometry(P, sx):
    """(cuff middle c, unit normal d pointing away from the shoulder, out target, in target) or None."""
    if "cuff_out" + sx not in P or "cuff_in" + sx not in P or "shoulder" + sx not in P:
        return None
    o, i = np.array(P["cuff_out" + sx][1], float), np.array(P["cuff_in" + sx][1], float)
    c = (o + i) / 2
    t = i - o
    d = np.array([-t[1], t[0]]) / max(np.linalg.norm(t), 1e-6)
    if (c - np.array(P["shoulder" + sx][1], float)) @ d < 0:
        d = -d
    return c, d, o, i


def sleeve_metrics(layer, mask, lm, P, body_ppc):
    cover = layer[:, :, 3] >= 128
    yy, xx = np.mgrid[0:H, 0:W]
    top = f(lm["shoulder"]["y"]) - 0.08 * span(lm, "shoulder")
    out = {}
    for side, sx in (("left", "_l"), ("right", "_r")):
        g = cuff_geometry(P, sx)
        if g is None:
            out[side] = None
            continue
        c, d, o, i = g
        ax = f(lm["armpit"][f"{side}_x"])
        outward = xx < ax if side == "left" else xx > ax
        above = (xx - c[0]) * d[0] + (yy - c[1]) * d[1] < 0
        band = outward & above & (yy >= top)
        skin = int((band & mask & ~cover).sum())
        offs = []
        for t in np.linspace(0.1, 0.9, WAVE_SAMPLES):
            p0 = o + (i - o) * t
            last = None
            for k in range(-WAVE_REACH, WAVE_REACH + 1):
                x, y = int(round(p0[0] + d[0] * k)), int(round(p0[1] + d[1] * k))
                if 0 <= x < W and 0 <= y < H and cover[y, x]:
                    last = k
            if last is not None:
                offs.append(last)
        S = np.array(P["shoulder" + sx][1], float)
        length = float(np.linalg.norm(c - S))
        out[side] = {"arm_band_skin_px": skin, "cuff_wave_px": (max(offs) - min(offs)) if offs else None,
                     "sleeve_px": round(length, 1), "sleeve_cm": round(length / body_ppc, 1)}
    return out


def past_cuff(info, lm, mask):
    """Round 33 gate: px on the arm side of the torso edge (mls.torso_side_edges from the body armpit row down, the
    armpit x above it) and past the drawn cuff line (info["sleeve_hems"], away from the shoulder): the arm below a
    sleeve, never a hole (as round 14)."""
    yy, xx = np.mgrid[0:H, 0:W]
    out = np.zeros((H, W), bool)
    y0 = int(f(lm["armpit"]["y"]))
    te = pm.torso_side_edges(mask, lm, list(range(y0, H)), pm.prod._crotch_x(lm))
    for i, (side, (a, b, sh)) in enumerate((sd, (info.get("sleeve_hems") or {})[sd]) for sd in ("left", "right")
                                           if sd in (info.get("sleeve_hems") or {})):
        a, b, sh = (np.asarray(v, float) for v in (a, b, sh))
        n = np.array([-(b - a)[1], (b - a)[0]])
        if (sh - a) @ n > 0:
            n = -n
        edge = np.full(H, f(lm["armpit"][f"{side}_x"]), np.float32)
        for y, e, _ in te[side]:
            edge[y] = e if e is not None else pm.prod.body_span(lm, y)[0 if side == "left" else 1]
        e2 = edge[:, None]
        outward = xx < e2 if side == "left" else xx > e2
        out |= outward & (((xx - a[0]) * n[0] + (yy - a[1]) * n[1]) > 0)
    return out


def both(m, key):
    return [None if m.get(sd) is None else m[sd][key] for sd in ("left", "right")]


garments = sorted((Garment.objects.get(pk=i) for i in GARMENTS), key=lambda g: g.sizes["chest_width"])
for g in garments:
    if g.type != "tshirt" or not g.sizes:
        raise SystemExit(f"garment {g.pk}: a T-shirt with sizes is required")
avatars = [a for a in Avatar.objects.order_by("id") if all(garment_fits_sex(g.gender, a.sex) for g in garments)]
print(RUN)
for g in garments:
    print(f"garment {g.pk} {g.name or ''} {g.sizes}: ppc {garment_ppc(engine_landmarks('tshirt', g.landmarks), g.sizes)}")
cols = [("r30", g, None) for g in garments] + [("r31", g, VARIANT) for g in garments]
if ARM:  # round 33: round 31 | round 33 per size, same sleeve variant
    cols = [("r31", g, VARIANT) for g in garments] + [("r33", g, VARIANT) for g in garments]
elif VARIANT != "C":  # the extra column: the largest size, round 31 with variant C
    cols.append(("r31", garments[-1], "C"))

# ---------- Plan B (PLAN_B=1, round 32; runner only, no engine change) ----------
RAMP = 20  # plan B: rows below the armpit over which the width factor ramps in
SLEEVE_BAND = 150  # sleeve check: rows below the body armpit row
CUFF_MARGIN = 10  # fixed plan B: the vertical stretch starts this far below the lowest cuff target


def torso_edges(mask, lm):
    """{side: float array over all rows} the body torso edge (mls.torso_side_edges, the arm/torso boundary on the rows
    where the arm touches) from the armpit row down; above it the armpit-row value; a None row takes the landmark
    span."""
    axis = pm.prod._crotch_x(lm)
    y0 = int(f(lm["armpit"]["y"]))
    ys = list(range(y0, H))
    te = pm.torso_side_edges(mask, lm, ys, axis)
    out = {}
    for i, side in enumerate(("left", "right")):
        arr = np.zeros(H, np.float32)
        for y, e, _ in te[side]:
            arr[y] = e if e is not None else pm.prod.body_span(lm, y)[i]
        arr[:y0] = arr[y0]
        out[side] = arr
    return out


def ramp_factor(fac, armpit, y):
    t = min(max((y - armpit) / RAMP, 0.0), 1.0)
    return 1 + (fac - 1) * (t * t * (3 - 2 * t))


def plan_b_layer(lm, body_ppc, g, av, report, edges, fixed):
    """tshirt_layer wrapper for plan B; fills `report`. fixed=False: round 30 (rows below the chest target row remapped
    so the hem lands on collar + real length x body_ppc; from the armpit row the alpha run through the axis scaled
    around the axis by the ramped factor). fixed="split" | "overlay" (round 32): (1) hem clamp: the new hem is never
    above the production adapt hem (T-shirts have no length zone in apps/sizing, so no size is "mos emas" for length);
    (2) the vertical stretch starts below the lowest cuff target + CUFF_MARGIN (the sleeves keep their rows);
    (3) "split": per row the torso between the body torso edges (mls.torso_side_edges) is scaled around the axis,
    everything outward of them is shifted by the distance that torso edge moved; "overlay": the sleeves (outward of
    those edges, above the sleeve bottom) are cut out, the torso alone is widened, the sleeves go back on top
    unchanged."""
    fac = max(1.0, 2 * g.sizes["chest_width"] / av.measurements["chest"])
    depth = [0]

    def fn(*a, **kw):
        depth[0] += 1  # the production layer calls itself once (its last guard): only the outer call is changed
        try:
            layer, info = REAL_LAYER(*a, **kw)
        finally:
            depth[0] -= 1
        if depth[0] > 0:
            return layer, info
        P = info["pairs"]

        def my(*ks, row=None):
            have = [P[k][1][1] for k in ks if k in P]
            return sum(have) / len(have) if have else f(lm[row]["y"])
        collar, chest = my("neck_l", "neck_r", row="neck"), my("chest_l", "chest_r", row="chest")
        armpit, old_hem = my("armpit_l", "armpit_r", row="armpit"), my("hem_l", "hem_r", row="hip")
        raw_hem = collar + g.sizes["length"] * body_ppc
        new_hem = max(raw_hem, old_hem) if fixed else raw_hem
        start = chest
        if fixed:
            cuffs = [P[k][1][1] for k in ("cuff_out_l", "cuff_in_l", "cuff_out_r", "cuff_in_r") if k in P]
            start = min(max(chest, max(cuffs) + CUFF_MARGIN if cuffs else chest), old_hem - 1, new_hem - 1)
        ys = np.arange(H, dtype=np.float32)
        src_y = np.where(ys < start, ys, start + (ys - start) * (old_hem - start) / max(new_hem - start, 1e-6))
        mxv = np.tile(np.arange(W, dtype=np.float32), (H, 1))
        out = cv2.remap(layer, mxv, np.tile(src_y[:, None].astype(np.float32), (1, W)), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        axis = pm.prod._crotch_x(lm)
        xs = np.arange(W, dtype=np.float32)
        widened, shift = 0, {"left": 0.0, "right": 0.0}
        if fixed is False:
            a = out[:, :, 3] > 0
            for y in range(int(np.ceil(armpit)), H):
                fy = ramp_factor(fac, armpit, y)
                if fy <= 1.0 or not a[y, int(round(axis))]:
                    continue
                run = next((r for r in pm.prod._runs(a[y]) if r[0] <= axis <= r[1]), None)
                if run is None:
                    continue
                l, r = run[0], run[1] + 1
                nl, nr = max(int(np.floor(axis - (axis - l) * fy)), 0), min(int(np.ceil(axis + (r - axis) * fy)), W)
                src_x = axis + (xs[nl:nr] - axis) / fy
                row = out[y].astype(np.float32)
                new = row.copy()
                for c in range(4):
                    new[nl:nr, c] = np.interp(src_x, xs[l:r], row[l:r, c], left=0, right=0)
                out[y] = np.clip(np.rint(new), 0, 255).astype(np.uint8)
                widened = max(widened, (nr - nl) - (r - l))
        elif fixed == "split":
            mx = np.tile(xs, (H, 1))
            for y in range(int(np.ceil(armpit)), H):
                fy = ramp_factor(fac, armpit, y)
                if fy <= 1.0:
                    continue
                eL, eR = float(edges["left"][y]), float(edges["right"][y])
                sL, sR = (axis - eL) * (fy - 1), (eR - axis) * (fy - 1)  # how far each torso edge moves out
                dL, dR = eL - sL, eR + sR
                row = mx[y]
                inside = (xs >= dL) & (xs <= dR)
                row[inside] = axis + (xs[inside] - axis) / fy
                row[xs < dL] = xs[xs < dL] + sL
                row[xs > dR] = xs[xs > dR] - sR
                shift["left"], shift["right"] = max(shift["left"], sL), max(shift["right"], sR)
                widened = max(widened, int(round(sL + sR)))
            out = cv2.remap(out, mx, np.tile(ys[:, None], (1, W)), cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        else:  # "overlay": the sleeves (outward of the body torso edge, above the sleeve bottom) are cut out, the torso
            # alone is widened around the axis and the sleeves are put back on top, unchanged (shift 0)
            cuffs = [P[k][1][1] for k in ("cuff_out_l", "cuff_in_l", "cuff_out_r", "cuff_in_r") if k in P]
            sb = int(max(cuffs) + CUFF_MARGIN) if cuffs else int(armpit + RAMP)
            sl = np.zeros((H, W), bool)
            for y in range(0, min(sb, H)):
                sl[y] = (xs < edges["left"][y]) | (xs > edges["right"][y])
            sl &= out[:, :, 3] > 0
            sleeve = np.where(sl[:, :, None], out, 0).astype(np.uint8)
            torso = np.where(sl[:, :, None], 0, out).astype(np.uint8)
            mx = np.tile(xs, (H, 1))
            for y in range(int(np.ceil(armpit)), H):
                fy = ramp_factor(fac, armpit, y)
                if fy <= 1.0:
                    continue
                mx[y] = axis + (xs - axis) / fy
                sL, sR = (axis - edges["left"][y]) * (fy - 1), (edges["right"][y] - axis) * (fy - 1)
                shift["left"], shift["right"] = max(shift["left"], float(sL)), max(shift["right"], float(sR))
                widened = max(widened, int(round(sL + sR)))
            torso = cv2.remap(torso, mx, np.tile(ys[:, None], (1, W)), cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            a_s, a_t = sleeve[:, :, 3:4] / 255.0, torso[:, :, 3:4] / 255.0
            a = a_s + a_t * (1 - a_s)
            c = (sleeve[:, :, :3] * a_s + torso[:, :, :3] * a_t * (1 - a_s)) / np.maximum(a, 1e-6)
            out = np.dstack([np.clip(np.rint(c), 0, 255), np.clip(np.rint(a * 255), 0, 255)]).astype(np.uint8)
            report["sleeve_bottom_y"] = sb
        report.update(factor=round(fac, 3), collar_y=round(collar, 1), old_hem_y=round(old_hem, 1),
                      hem_raw_y=round(raw_hem, 1), hem_y=round(new_hem, 1), stretch_start_y=round(start, 1),
                      max_widen_px=int(widened), sleeve_shift_px=[round(shift["left"], 1), round(shift["right"], 1)],
                      armpit_y=round(armpit, 1))
        return out, info
    return fn


def sleeve_mask(layer, lm, edges, side, shift_of_row, y_end):
    """Alpha >= 128 outward of the (shifted) torso edge, rows body shoulder - 10 .. y_end (the sleeve bottom: the
    lowest cuff target of the production adapt pairs + CUFF_MARGIN)."""
    y0, y1 = int(f(lm["shoulder"]["y"])) - 10, min(int(y_end), H)
    m = np.zeros((H, W), bool)
    xs = np.arange(W)
    a = layer[:, :, 3] >= 128
    for y in range(y0, y1):
        e = edges[side][y]
        if side == "left":
            m[y] = a[y] & (xs < e - shift_of_row(y))
        else:
            m[y] = a[y] & (xs > e + shift_of_row(y))
    return m


def sleeve_diff(ref_layer, layer, lm, edges, fac, armpit, moved, y_end):
    """Sum over sides of min over a constant x shift dx of |ref sleeve XOR (cell sleeve shifted back by dx)| (px), and
    the best dx per side: "looks like the reference sleeve, only shifted outward" = a small XOR. moved: the cell's
    split line follows the moved torso edge (round 30 / split); else the body torso edge (overlay)."""
    axis = pm.prod._crotch_x(lm)
    total, best = 0, []
    for side, sgn in (("left", -1), ("right", 1)):
        def sh(y, side=side):
            return abs(edges[side][y] - axis) * (ramp_factor(fac, armpit, y) - 1) if moved else 0.0
        ref = sleeve_mask(ref_layer, lm, edges, side, lambda y: 0.0, y_end)
        cell = sleeve_mask(layer, lm, edges, side, sh, y_end)
        full = int(np.ceil(abs(edges[side][min(int(armpit) + RAMP, H - 1)] - axis) * (fac - 1)))
        res = []
        for dx in range(-3, full + 4):
            res.append((int((ref ^ np.roll(cell, -sgn * dx, axis=1)).sum()), dx))
        x, dx = min(res)
        total += x
        best.append(dx)
    return total, best


def lost_px(adapt_layer, layer, mask, lm):
    """Figure px from the chest row down covered by the production adapt layer and not by this layer."""
    y0 = int(f(lm["chest"]["y"]))
    a, b = adapt_layer[:, :, 3] >= 128, layer[:, :, 3] >= 128
    return int((a & ~b & mask)[y0:].sum())


MODES = ((False, "round 30"), ("split", "split"), ("overlay", "overlay"))


def run_plan_b():
    rows_out, sheet_rows, check_rows = [], [], []
    for av in avatars:
        lm = av.landmarks
        base = cv2.imread(av.image.path, cv2.IMREAD_UNCHANGED)
        mask = figure_mask(base)
        edges = torso_edges(mask, lm)
        body_ppc = (f(lm["foot_bottom"]["y"]) - f(lm["head_top"]["y"])) / av.height_cm
        body_hem = pm.body_hem_y(lm)
        g0 = garments[0]
        img, _, dbg = render_adapt(base, lm, cv2.imread(g0.image.path, cv2.IMREAD_UNCHANGED),
                                   engine_landmarks("tshirt", g0.landmarks))
        adapt_layer, adapt_img = dbg["tshirt_layer"], img
        row = [label(img.copy(), [f"av{av.pk} {av.sex} {av.build}", "current adapt"])]
        for g in garments:  # sized, round 31 variant C
            gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
            glm = engine_landmarks("tshirt", g.landmarks)
            s = body_ppc / garment_ppc(glm, g.sizes)[PPC]
            im, _, _ = render_sized(base, lm, gi, glm, s, "adapt", "C")
            row.append(label(im.copy(), [f"sized C: {g.name or f'#{g.pk}'}",
                                         f"chest {g.sizes['chest_width']} cm, {verdict(g, av)}"]))
        cells = []
        for g in garments:
            gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
            glm = engine_landmarks("tshirt", g.landmarks)
            out = {}
            for mode, _ in MODES:
                rep = {}
                with mock.patch.object(pm, "tshirt_layer", side_effect=plan_b_layer(lm, body_ppc, g, av, rep, edges,
                                                                                    mode)):
                    im, _, d = warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W,
                                                 fit_modes={"tshirt": "adapt"}, **flags)
                out[mode] = (im, d["tshirt_layer"], rep)
            cells.append((g, out))
        ref_g, ref_out = next(((g, o) for g, o in cells if o["overlay"][2]["factor"] == 1.0), (None, None))
        ref_layer = ref_out["overlay"][1] if ref_g else adapt_layer
        ref_img = ref_out["overlay"][0] if ref_g else adapt_img
        ref_name = f"plan B {ref_g.name or f'#{ref_g.pk}'} x1.0" if ref_g else "current adapt (no x1.0 plan B cell)"
        for g, out in cells:
            r0, rs, ro = out[False][2], out["split"][2], out["overlay"][2]
            rec = {"avatar": av.pk, "build": f"{av.sex} {av.build}", "garment": g.pk, "name": g.name or f"#{g.pk}",
                   "verdict": verdict(g, av), "factor": ro["factor"],
                   "hem_cm_before": round((r0["hem_y"] - body_hem) / body_ppc, 1),
                   "hem_cm_after": round((ro["hem_y"] - body_hem) / body_ppc, 1),
                   "adapt_hem_cm": round((ro["old_hem_y"] - body_hem) / body_ppc, 1),
                   "clamped": ro["hem_y"] > ro["hem_raw_y"], "stretch_start_y": ro["stretch_start_y"],
                   "sleeve_bottom_y": ro.get("sleeve_bottom_y"), "split_shift_px": rs["sleeve_shift_px"],
                   "torso_edge_move_px": ro["sleeve_shift_px"], "ref": ref_name,
                   "lost_px": {lbl: lost_px(adapt_layer, out[m][1], mask, lm) for m, lbl in MODES}}
            if ro["factor"] > 1.0:
                rec["sleeve_diff"], rec["best_dx"] = {}, {}
                for m, lbl in MODES:
                    rec["sleeve_diff"][lbl], rec["best_dx"][lbl] = sleeve_diff(
                        ref_layer, out[m][1], lm, edges, ro["factor"], ro["armpit_y"], moved=m != "overlay",
                        y_end=ro["sleeve_bottom_y"])
            rows_out.append(rec)
            row.append(label(out["overlay"][0].copy(), [f"plan B: {rec['name']}", f"{rec['verdict']}, width x{ro['factor']}",
                                                        f"hem {rec['hem_cm_before']} -> {rec['hem_cm_after']} cm"]))
        sheet_rows.append(np.hstack(row))
        wide = max(cells, key=lambda c: c[1]["overlay"][2]["factor"])
        ny, ay = int(f(lm["neck"]["y"])), int(f(lm["armpit"]["y"]))
        crop = lambda im: im[max(ny - 20, 0):min(ay + SLEEVE_BAND, H), :]  # noqa: E731
        quad = [label(cv2.resize(crop(ref_img), None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
                      [f"av{av.pk}: {ref_name}"], 0.8)]
        wf = wide[1]["overlay"][2]["factor"]
        for m, lbl in MODES:
            quad.append(label(cv2.resize(crop(wide[1][m][0]), None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
                              [f"plan B {wide[0].name or f'#{wide[0].pk}'} x{wf} {lbl}"], 0.8))
        check_rows.append(np.hstack(quad))
        print(f"avatar {av.pk} done")

    sheet = np.vstack(sheet_rows)
    cv2.imwrite(f"{OUT}/compare_sized_planB.png", cv2.resize(sheet, None, fx=0.5, fy=0.5,
                                                             interpolation=cv2.INTER_AREA))
    check = np.vstack(check_rows)
    cv2.imwrite(f"{OUT}/planB_sleeve_check.png", cv2.resize(check, None, fx=0.5, fy=0.5,
                                                            interpolation=cv2.INTER_AREA))
    with open(f"{OUT}/results_planB.json", "w") as fh:
        json.dump(rows_out, fh, indent=1, default=str)
    lines = [RUN, "", "| avatar | size | verdict | width factor | hem cm before -> after clamp (adapt) | "
             "sleeve shape diff px round 30 / split / overlay | split: ramp shift L / R px | "
             "lost px round 30 / split / overlay |", "|" + "---|" * 8]
    for r in rows_out:
        sd = " / ".join(str(r["sleeve_diff"][l]) for _, l in MODES) if "sleeve_diff" in r else "- (x1.0)"
        lp = " / ".join(str(r["lost_px"][l]) for _, l in MODES)
        lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['verdict']} | {r['factor']} | "
                     f"{r['hem_cm_before']:+} -> {r['hem_cm_after']:+} ({r['adapt_hem_cm']:+}) | {sd} | "
                     f"{r['split_shift_px'][0]} / {r['split_shift_px'][1]} | {lp} |")
    with open(f"{OUT}/table_planB.md", "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def run_sized():
    results, sheet_rows, cells_img, layers = [], [], {}, {}
    for av in avatars:
        lm = av.landmarks
        base = cv2.imread(av.image.path, cv2.IMREAD_UNCHANGED)
        mask = figure_mask(base)
        body_ppc = (f(lm["foot_bottom"]["y"]) - f(lm["head_top"]["y"])) / av.height_cm
        g0 = garments[0]
        img, _, _ = render_adapt(base, lm, cv2.imread(g0.image.path, cv2.IMREAD_UNCHANGED),
                                 engine_landmarks("tshirt", g0.landmarks))
        row = [label(img.copy(), [f"av{av.pk} {av.sex} {av.build}", "current adapt"])]
        for rnd, g, variant in cols:
            name, var, v = g.name or f"#{g.pk}", variant or flags.get("mls_sleeve"), verdict(g, av)
            tag = {"r30": "round 30", "r31": f"round 31 {var}", "r33": f"round 33 arm {var}"}[rnd]
            gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
            glm = engine_landmarks("tshirt", g.landmarks)
            ppc = garment_ppc(glm, g.sizes)
            s = body_ppc / ppc[PPC]
            t0 = time.perf_counter()
            img, warns, dbg = render_sized(base, lm, gi, glm, s, {"r30": "r30", "r31": "adapt", "r33": "arm"}[rnd],
                                           variant)
            rt = time.perf_counter() - t0
            info = dbg.get("mls") or {}
            sz = info.get("sized")
            rec = {"avatar": av.pk, "build": f"{av.sex} {av.build}", "garment": g.pk, "name": name, "sizes": g.sizes,
                   "round": rnd, "variant": var, "verdict": v, "engine": dbg.get("engine"),
                   "body_ppc": round(body_ppc, 4), "runtime_s": round(rt, 3)}
            if sz is None:  # MLS fell back to parts: no sized render
                rec["error"] = "; ".join(warns)[:300]
            else:
                layer = dbg["tshirt_layer"]
                gap, exc = coverage(layer, mask, lm, dbg)
                sm = sleeve_metrics(layer, mask, lm, info["pairs"], body_ppc)
                cuff = sz.get("cuff", {})
                rec.update(s=sz["s"], arm_band_skin=both(sm, "arm_band_skin_px"), cuff_wave=both(sm, "cuff_wave_px"),
                           sleeve_px=both(sm, "sleeve_px"), sleeve_cm=both(sm, "sleeve_cm"),
                           chart_sleeve_cm=g.sizes.get("sleeve_length"),
                           cuff_arm_ratio=[cuff.get(sd, {}).get("ratio") for sd in ("left", "right")],
                           armpit_moved=sz.get("armpit_moved", []),
                           shoulder_top_skin=shoulder_top(layer, mask, lm),
                           fold=round(bm.metrics(layer, info, lm)["fold"], 5), gap_px=gap, excess_px=exc,
                           rejected=info.get("rejected", []))
                tube = info.get("tube") or {}
                rec["tube"] = {sd: {k: v for k, v in (tube.get(sd) or {}).items() if k in ("skipped", "cuff_cut_px",
                               "filled_px")} for sd in ("left", "right")} if tube else None
                layers[(av.pk, g.pk, rnd)] = (layer, dbg.get("arm_mask"))
                if rnd == "r33" and (av.pk, g.pk, "r31") in layers:  # gate: figure px round 31 covers, round 33 not,
                    ref, arms = layers[(av.pk, g.pk, "r31")]  # arm skin past the round 33 cuff line excluded
                    lost = mask & (ref[:, :, 3] >= 128) & (layer[:, :, 3] < 128) & ~past_cuff(info, lm, mask)
                    if arms is not None:
                        lost &= ~arms
                    rec["new_holes_vs_r31"] = int(lost.sum())
            results.append(rec)
            cells_img[(av.pk, g.pk, rnd, var)] = img
            sk = rec.get("arm_band_skin") or ["-", "-"]
            row.append(label(img.copy(), [f"{tag}: {name}", f"chest {g.sizes['chest_width']} cm, {v}",
                                          f"arm skin {sk[0]} / {sk[1]}",
                                          f"sleeve {(rec.get('sleeve_cm') or ['-'])[0]} cm"]))
        sheet_rows.append(np.hstack(row))
        print(f"avatar {av.pk} done")

    sheet = np.vstack(sheet_rows)
    cv2.imwrite(f"{OUT}/sheet_sized.png", cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
    with open(f"{OUT}/results_sized.json", "w") as fh:
        json.dump(results, fh, indent=1, default=str)

    prod_var = flags.get("mls_sleeve")
    for av in avatars:  # 2x crops of the shoulders and sleeves: one row per size, round 30 | round 31
        if av.pk not in CROP_AVATARS:
            continue
        lm = av.landmarks
        ny, ay = int(f(lm["neck"]["y"])), int(f(lm["armpit"]["y"]))
        rows = []
        for g in garments:
            pair = []
            pairs_ = (((av.pk, g.pk, "r31", VARIANT), f"round 31 {VARIANT}"),
                      ((av.pk, g.pk, "r33", VARIANT), f"round 33 arm {VARIANT}")) if ARM else \
                (((av.pk, g.pk, "r30", prod_var), "round 30"), ((av.pk, g.pk, "r31", VARIANT), f"round 31 {VARIANT}"))
            for key, tag in pairs_:
                crop = cells_img[key][max(ny - 20, 0):min(ay + 110, H), 60:540]
                pair.append(label(cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
                                  [f"{tag}: {g.name or f'#{g.pk}'}"], 0.9))
            rows.append(np.hstack(pair))
        cv2.imwrite(f"{OUT}/crop_sleeves_av{av.pk}.png", np.vstack(rows))

    lines = [RUN, "", "| avatar | size | round (variant) | verdict | arm band skin L / R | cuff wave L / R | "
             "sleeve cm L / R (chart) | cuff / arm L / R | shoulder top skin | gap | excess | fold | runtime s |",
             "|" + "---|" * 13]
    for r in results:
        if "fold" not in r:
            lines.append(f"| av{r['avatar']} | {r['name']} | {r['round']} | {r['verdict']} | no sized render: "
                         f"{r.get('error', '')} |")
            continue
        lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['round']} ({r['variant']}) | {r['verdict']} | "
                     f"{r['arm_band_skin'][0]} / {r['arm_band_skin'][1]} | {r['cuff_wave'][0]} / {r['cuff_wave'][1]} | "
                     f"{r['sleeve_cm'][0]} / {r['sleeve_cm'][1]} ({r['chart_sleeve_cm'] or '-'}) | "
                     f"{r['cuff_arm_ratio'][0]} / {r['cuff_arm_ratio'][1]} | {r['shoulder_top_skin']} | {r['gap_px']} | "
                     f"{r['excess_px']} | {r['fold']} | {r['runtime_s']} |"
                     + (f" new holes vs r31: {r['new_holes_vs_r31']} |" if "new_holes_vs_r31" in r else ""))


    def tot(rs, key):
        return sum(sum(v for v in r[key] if v is not None) for r in rs)


    ok = [r for r in results if "fold" in r]
    lines += ["", "## Totals per column (every avatar, \"mos emas\" cells included)", "",
              "| column | avatars | arm band skin | cuff wave | shoulder top skin | gap "
              "| excess | max fold | mean runtime s |", "|---|---|---|---|---|---|---|---|---|"]
    for rnd, g, variant in cols:
        var = variant or prod_var
        rs = [r for r in ok if r["round"] == rnd and r["garment"] == g.pk and r["variant"] == var]
        if rs:
            lines.append(f"| {rnd} {var} {g.name or g.pk} | {len(rs)} | {tot(rs, 'arm_band_skin')} | {tot(rs, 'cuff_wave')} | "
                         f"{sum(r['shoulder_top_skin'] for r in rs)} | {sum(r['gap_px'] for r in rs)} | "
                         f"{sum(r['excess_px'] for r in rs)} | {max(r['fold'] for r in rs)} | "
                         f"{round(sum(r['runtime_s'] for r in rs) / len(rs), 2)} |"
                         + (f" new holes vs r31: {sum(r.get('new_holes_vs_r31', 0) for r in rs)} |" if rnd == "r33"
                            else ""))
    with open(f"{OUT}/table_sized.md", "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


run_plan_b() if PLAN_B else run_sized()
