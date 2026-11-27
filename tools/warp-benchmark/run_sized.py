"""Sized T-shirt render (benchmark, NOT production): the garment drawn at its real size (cm) on the body.
Round 28: sized_scale; round 29: armpit / median ppc, seam floor, fitted cuffs, collar cap; round 30: shoulders rest
on the body (seam y floor + slope pair), sleeve cap SLEEVE_RATIO; round 31: sized_sleeve="adapt" (the production adapt
sleeve rule from the final shoulder targets, armpit on the body's armpit row) (docs/06).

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
source="avatar" and debug_map. Every size is labelled with the apps/sizing verdict for that avatar (ok / katta / mos emas); a
"mos emas" cell is not rendered (a large grey X in its place, not counted in the totals), as production refuses it
(SIZE_MISMATCH).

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
RUN = f"sized31_{PPC}_ratio{RATIO:g}_{VARIANT}"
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


def x_cell():
    """A "mos emas" cell: white canvas with a large grey X (the size is not rendered, as production refuses it)."""
    img = np.full((H, W, 3), 255, np.uint8)
    m = 60
    for p, q in (((m, m + 100), (W - m, H - m - 100)), ((W - m, m + 100), (m, H - m - 100))):
        cv2.line(img, p, q, (150, 150, 150), 18, cv2.LINE_AA)
    return img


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
if VARIANT != "C":  # the extra column: the largest size, round 31 with variant C
    cols.append(("r31", garments[-1], "C"))

results, sheet_rows, cells_img = [], [], {}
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
        tag = "round 30" if rnd == "r30" else f"round 31 {var}"
        if v == "mos emas":  # as production (SIZE_MISMATCH): not rendered, a large X in its place
            results.append({"avatar": av.pk, "build": f"{av.sex} {av.build}", "garment": g.pk, "name": name,
                            "sizes": g.sizes, "round": rnd, "variant": var, "verdict": v, "skipped": True})
            cells_img[(av.pk, g.pk, rnd, var)] = x_cell()
            row.append(label(x_cell(), [f"{tag}: {name}", f"chest {g.sizes['chest_width']} cm, {v}",
                                        "not rendered"]))
            continue
        gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
        glm = engine_landmarks("tshirt", g.landmarks)
        ppc = garment_ppc(glm, g.sizes)
        s = body_ppc / ppc[PPC]
        t0 = time.perf_counter()
        img, warns, dbg = render_sized(base, lm, gi, glm, s, "r30" if rnd == "r30" else "adapt", variant)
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
        for key, tag in (((av.pk, g.pk, "r30", prod_var), "round 30"), ((av.pk, g.pk, "r31", VARIANT),
                                                                         f"round 31 {VARIANT}")):
            crop = cells_img[key][max(ny - 20, 0):min(ay + 110, H), 60:540]
            pair.append(label(cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST),
                              [f"{tag}: {g.name or f'#{g.pk}'}"], 0.9))
        rows.append(np.hstack(pair))
    cv2.imwrite(f"{OUT}/crop_sleeves_av{av.pk}.png", np.vstack(rows))

lines = [RUN, "", "| avatar | size | round (variant) | verdict | arm band skin L / R | cuff wave L / R | "
         "sleeve cm L / R (chart) | cuff / arm L / R | shoulder top skin | gap | excess | fold | runtime s |",
         "|" + "---|" * 13]
for r in results:
    if r.get("skipped"):
        lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['round']} ({r['variant']}) | {r['verdict']} | "
                     "not rendered (X) |")
        continue
    if "fold" not in r:
        lines.append(f"| av{r['avatar']} | {r['name']} | {r['round']} | {r['verdict']} | no sized render: "
                     f"{r.get('error', '')} |")
        continue
    lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['round']} ({r['variant']}) | {r['verdict']} | "
                 f"{r['arm_band_skin'][0]} / {r['arm_band_skin'][1]} | {r['cuff_wave'][0]} / {r['cuff_wave'][1]} | "
                 f"{r['sleeve_cm'][0]} / {r['sleeve_cm'][1]} ({r['chart_sleeve_cm'] or '-'}) | "
                 f"{r['cuff_arm_ratio'][0]} / {r['cuff_arm_ratio'][1]} | {r['shoulder_top_skin']} | {r['gap_px']} | "
                 f"{r['excess_px']} | {r['fold']} | {r['runtime_s']} |")


def tot(rs, key):
    return sum(sum(v for v in r[key] if v is not None) for r in rs)


ok = [r for r in results if "fold" in r]
lines += ["", "## Totals per column (rendered cells only: \"mos emas\" cells are X, not counted)", "",
          "| column | rendered avatars | arm band skin | cuff wave | shoulder top skin | gap "
          "| excess | max fold | mean runtime s |", "|---|---|---|---|---|---|---|---|---|"]
for rnd, g, variant in cols:
    var = variant or prod_var
    rs = [r for r in ok if r["round"] == rnd and r["garment"] == g.pk and r["variant"] == var]
    if rs:
        lines.append(f"| {rnd} {var} {g.name or g.pk} | {len(rs)} | {tot(rs, 'arm_band_skin')} | {tot(rs, 'cuff_wave')} | "
                     f"{sum(r['shoulder_top_skin'] for r in rs)} | {sum(r['gap_px'] for r in rs)} | "
                     f"{sum(r['excess_px'] for r in rs)} | {max(r['fold'] for r in rs)} | "
                     f"{round(sum(r['runtime_s'] for r in rs) / len(rs), 2)} |")
with open(f"{OUT}/table_sized.md", "w") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))
