"""Sized T-shirt render (benchmark, NOT production): the garment drawn at its real size (cm) on the body.
Round 28: sized_scale; round 29: armpit / median ppc, seam floor, fitted cuffs, collar cap; round 30: shoulders rest
on the body (seam y floor + slope pair), sleeve cap SLEEVE_RATIO, "plan B" columns (docs/06).

    docker compose cp tools/warp-benchmark/. backend:/tmp/warp-benchmark
    docker compose exec -T -e GARMENTS=110,111,112 [-e PPC=median] [-e INSET=0] [-e SLEEVE_RATIO=1.35] \
        [-e SHOULDER_REST=1] backend python manage.py shell < tools/warp-benchmark/run_sized.py
    docker compose cp backend:/tmp/warp_benchmark/<run>/. tools/warp-benchmark/out/<run>/
    (<run> = sized_<PPC>_inset<INSET>_ratio<SLEEVE_RATIO>_rest<SHOULDER_REST>, printed first)

GARMENTS = T-shirt ids (the size clones of one T-shirt, `manage.py clone_garment`); sizes read from the DB, columns
sorted by chest_width. Rows = every avatar whose sex matches the garment gender (unisex = all). Columns: the current
production adapt render | each size sized | plan B for the first and the last size.
Sized cell: production render_tryon with fit_modes keep_shape and production flags; only in this runner
mls.tshirt_layer gets sized_scale=s, sized_seam_inset=INSET, sized_sleeve_ratio=SLEEVE_RATIO,
sized_shoulder_rest=SHOULDER_REST, base (the avatar image), source="avatar" and debug_map. Each sized cell is also
rendered with sized_shoulder_rest=False (= round 29) for shoulder_top_skin_px before / after. Labelled with the
apps/sizing verdict for that avatar (ok / katta / mos emas), rendered anyway.
Plan B cell (runner only, no engine change): the production adapt render; the returned T-shirt layer is changed
before the compositor runs: rows below the chest target row are remapped linearly so the hem lands on collar row +
real length x body_ppc (collar row = mean of the neck_l / neck_r targets, old hem = mean of the hem targets); from the
armpit target row down, the torso run (the alpha run through the body axis) is scaled around the axis by
f = max(1, 2 x chest_width / body chest circumference), ramped from 1 over the first 20 rows. Sleeves, collar and
detached pieces untouched.

Scale: body_ppc = (foot_bottom.y - head_top.y) / height_cm. garment_ppc from the armpit span / chest_width, the
shoulder span / shoulder_width and (hem.y - collar.y) / length; PPC = armpit | shoulder | length | median (default);
a source more than 10 % from the median is a warning naming it. s = body_ppc / garment_ppc[PPC].
Metrics: shoulder_top_skin_px (round 8b band: body neck edge -> body shoulder point, neck row -> shoulder row +
0.08 x shoulder width, figure px not covered; the same box for every cell), cuff / arm width ratio per side, collar
shift wanted / used / cap, hem row (px, cm vs the body hem-rule row), seam targets x, seam / side floor moves, slope
pairs, fold, uncovered px (figure px between the body shoulder row and the hem-rule row, arms excluded, not
covered), excess px (garment px outside the figure dilated by 2 % of the shoulder span), runtime.
Outputs: sheet_sized.png (half size), results_sized.json, table_sized.md, crop_sized_av<id>.png (2x shoulders + hem,
one column per sized size), crop_sized_worst_<n>.png.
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
PPC_WARN = 0.10  # a source farther than this from the median is reported
RAMP = 20  # plan B: rows below the armpit over which the width factor ramps in
RUN = f"sized_{PPC}_inset{INSET:g}_ratio{RATIO:g}_rest{int(REST)}"
OUT = f"/tmp/warp_benchmark/{RUN}"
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


def render_adapt(base, lm, gi, glm, layer_fn=None):
    if layer_fn is None:
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": "adapt"}, **flags)
    with mock.patch.object(pm, "tshirt_layer", side_effect=layer_fn):
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": "adapt"}, **flags)


def render_sized(base, lm, gi, glm, s, rest):
    def sized_layer(*a, **kw):
        return REAL_LAYER(*a, **{**kw, "sized_scale": s, "sized_seam_inset": INSET, "sized_sleeve_ratio": RATIO,
                                 "sized_shoulder_rest": rest, "debug_map": True,
                                 "base": cv2.resize(warp._bgra(base), (W, H)), "source": "avatar"})
    with mock.patch.object(pm, "tshirt_layer", side_effect=sized_layer):
        return warp.render_tryon(base, lm, [("tshirt", gi, glm)], H, W, fit_modes={"tshirt": "keep_shape"}, **flags)


def figure_mask(base):
    return warp.figure_mask(cv2.resize(warp._bgra(base), (W, H)))


def drawn_hem(layer, lm):
    x = int(round(pm.prod._crotch_x(lm)))
    ys = np.nonzero(layer[:, x, 3] >= 128)[0]
    return int(ys.max()) if len(ys) else None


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
    """Round 8b metric with the box anchored on the BODY shoulder points (the same box for every cell)."""
    anchor = {"shoulder_l": (None, (f(lm["shoulder"]["left_x"]), f(lm["shoulder"]["y"]))),
              "shoulder_r": (None, (f(lm["shoulder"]["right_x"]), f(lm["shoulder"]["y"])))}
    return mf.shoulder_top_skin_px(layer, mask, mf.shoulder_top_boxes(anchor, lm, {}))["total"]


def plan_b_layer(lm, body_ppc, g, av, report):
    """tshirt_layer wrapper for plan B (see the module docstring); fills `report`."""
    ratio = 2 * g.sizes["chest_width"] / av.measurements["chest"]
    fac = max(1.0, ratio)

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

        def my(*ks, row=None):  # mean target row of the pairs; the body landmark row when a pair was dropped
            have = [P[k][1][1] for k in ks if k in P]
            return sum(have) / len(have) if have else f(lm[row]["y"])
        collar, chest = my("neck_l", "neck_r", row="neck"), my("chest_l", "chest_r", row="chest")
        armpit, old_hem = my("armpit_l", "armpit_r", row="armpit"), my("hem_l", "hem_r", row="hip")
        new_hem = collar + g.sizes["length"] * body_ppc
        ys = np.arange(H, dtype=np.float32)
        src_y = np.where(ys < chest, ys, chest + (ys - chest) * (old_hem - chest) / max(new_hem - chest, 1e-6))
        mx = np.tile(np.arange(W, dtype=np.float32), (H, 1))
        mymap = np.tile(src_y[:, None].astype(np.float32), (1, W))
        out = cv2.remap(layer, mx, mymap, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        axis = pm.prod._crotch_x(lm)
        a = out[:, :, 3] > 0
        xs = np.arange(W, dtype=np.float32)
        widened = 0
        for y in range(int(np.ceil(armpit)), H):
            t = min(max((y - armpit) / RAMP, 0.0), 1.0)
            fy = 1 + (fac - 1) * (t * t * (3 - 2 * t))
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
        report.update(factor=round(fac, 3), chest_circ_ratio=round(ratio, 3), collar_y=round(collar, 1),
                      old_hem_y=round(old_hem, 1), hem_y=round(new_hem, 1), max_widen_px=int(widened))
        return out, info
    return fn


garments = sorted((Garment.objects.get(pk=i) for i in GARMENTS), key=lambda g: g.sizes["chest_width"])
for g in garments:
    if g.type != "tshirt" or not g.sizes:
        raise SystemExit(f"garment {g.pk}: a T-shirt with sizes is required")
plan_b = [garments[0], garments[-1]] if len(garments) > 1 else [garments[0]]
avatars = [a for a in Avatar.objects.order_by("id") if all(garment_fits_sex(g.gender, a.sex) for g in garments)]
print(RUN)
for g in garments:
    print(f"garment {g.pk} {g.name or ''} {g.sizes}: ppc {garment_ppc(engine_landmarks('tshirt', g.landmarks), g.sizes)}")

results, plan_rows, sheet_rows, cells_img = [], [], [], {}
for av in avatars:
    lm = av.landmarks
    base = cv2.imread(av.image.path, cv2.IMREAD_UNCHANGED)
    mask = figure_mask(base)
    body_ppc = (f(lm["foot_bottom"]["y"]) - f(lm["head_top"]["y"])) / av.height_cm
    g0 = garments[0]
    img, _, _ = render_adapt(base, lm, cv2.imread(g0.image.path, cv2.IMREAD_UNCHANGED),
                             engine_landmarks("tshirt", g0.landmarks))
    row = [label(img.copy(), [f"av{av.pk} {av.sex} {av.build}", "current adapt"])]
    for g in garments:
        gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
        glm = engine_landmarks("tshirt", g.landmarks)
        ppc = garment_ppc(glm, g.sizes)
        s = body_ppc / ppc[PPC]
        _, _, dbg0 = render_sized(base, lm, gi, glm, s, False)  # round 29 (no shoulder rest): the "before" metric
        t0 = time.perf_counter()
        img, warns, dbg = render_sized(base, lm, gi, glm, s, REST)
        rt = time.perf_counter() - t0
        info = dbg.get("mls") or {}
        sz = info.get("sized")
        name = g.name or f"#{g.pk}"
        v = verdict(g, av)
        rec = {"avatar": av.pk, "build": f"{av.sex} {av.build}", "garment": g.pk, "name": name, "sizes": g.sizes,
               "verdict": v, "ppc_used": PPC, "inset": INSET, "sleeve_ratio": RATIO, "shoulder_rest": REST,
               "engine": dbg.get("engine"), "body_ppc": round(body_ppc, 4), "garment_ppc": ppc,
               "ppc_warning": ppc["warning"], "runtime_s": round(rt, 3)}
        if sz is None:  # MLS fell back to parts: no sized render
            rec["error"] = "; ".join(warns)[:300]
        else:
            layer = dbg["tshirt_layer"]
            unc, exc = coverage(layer, mask, lm, dbg)
            sl, sr = sz["shoulder_x"]
            cuff = sz.get("cuff", {})
            rec.update(s=sz["s"], neck_dy_wanted=sz["neck_dy_wanted"], neck_dy=sz["neck_dy"], neck_cap=sz["neck_cap"],
                       avatar_top_edge_y=sz.get("avatar_top_edge_y"), hem_y=sz["hem_y"], body_hem_y=sz["body_hem_y"],
                       hem_vs_body_cm=round((sz["hem_y"] - sz["body_hem_y"]) / body_ppc, 1),
                       drawn_hem_y=drawn_hem(layer, lm), shoulder_x=[sl, sr],
                       shoulder_w_px=round(sr - sl, 1), shoulder_w_cm=round((sr - sl) / body_ppc, 1),
                       seam_floor_moved=sz["seam_floor_moved"], shoulder_y_floored=sz.get("shoulder_y_floored", 0),
                       slope_pairs=sz.get("slope_pairs", []), floor_moved=sz["floor_moved"],
                       floor_dx_px=sz["floor_dx_px"], cuff=cuff,
                       cuff_arm_ratio=[cuff.get(sd, {}).get("ratio") for sd in ("left", "right")],
                       shoulder_top_skin_r29=shoulder_top(dbg0["tshirt_layer"], mask, lm),
                       shoulder_top_skin=shoulder_top(layer, mask, lm),
                       fold=round(bm.metrics(layer, info, lm)["fold"], 5), uncovered_px=unc, excess_px=exc,
                       rejected=info.get("rejected", []))
        results.append(rec)
        cells_img[(av.pk, g.pk)] = img
        row.append(label(img.copy(), [f"{name}: chest {g.sizes['chest_width']} cm", v,
                                      f"s {rec.get('s', '-')} ({PPC})",
                                      f"hem {rec.get('hem_vs_body_cm', '-')} cm, top skin {rec.get('shoulder_top_skin', '-')}"]))
    for g in plan_b:
        gi = cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED)
        glm = engine_landmarks("tshirt", g.landmarks)
        rep = {}
        img, _, dbg = render_adapt(base, lm, gi, glm, plan_b_layer(lm, body_ppc, g, av, rep))
        layer = dbg["tshirt_layer"]
        unc, exc = coverage(layer, mask, lm, dbg)
        pr = {"avatar": av.pk, "garment": g.pk, "name": g.name or f"#{g.pk}", **rep,
              "hem_vs_body_cm": round((rep["hem_y"] - pm.body_hem_y(lm)) / body_ppc, 1),
              "drawn_hem_y": drawn_hem(layer, lm), "uncovered_px": unc, "excess_px": exc,
              "shoulder_top_skin": shoulder_top(layer, mask, lm), "verdict": verdict(g, av)}
        plan_rows.append(pr)
        row.append(label(img.copy(), [f"plan B {pr['name']}", pr["verdict"], f"width x{rep['factor']}",
                                      f"hem {pr['hem_vs_body_cm']} cm"]))
    sheet_rows.append(np.hstack(row))
    print(f"avatar {av.pk} done")

sheet = np.vstack(sheet_rows)
cv2.imwrite(f"{OUT}/sheet_sized.png", cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
with open(f"{OUT}/results_sized.json", "w") as fh:
    json.dump({"sized": results, "plan_b": plan_rows}, fh, indent=1, default=str)

for av in avatars:  # 2x crops: shoulders (top) and hem (bottom), one column per sized size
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

lines = [RUN, "", "| avatar | size | verdict | s | warning | collar dy (wanted, cap) | hem y (vs body hem, cm) | "
         "seam x L / R (width cm) | seam floor | y floored | slope pairs | side floor (dx px) | cuff / arm L, R | "
         "shoulder top skin r29 -> r30 | fold | uncovered | excess | runtime s |", "|" + "---|" * 18]
for r in results:
    if "fold" not in r:
        lines.append(f"| av{r['avatar']} | {r['name']} | {r['verdict']} | no sized render: {r.get('error', '')} |")
        continue
    lines.append(f"| av{r['avatar']} {r['build']} | {r['name']} | {r['verdict']} | {r['s']} | "
                 f"{r['ppc_warning'] or '-'} | {r['neck_dy']} ({r['neck_dy_wanted']}, {r['neck_cap']}) | "
                 f"{r['hem_y']} ({r['hem_vs_body_cm']:+}) | {r['shoulder_x'][0]} / {r['shoulder_x'][1]} "
                 f"({r['shoulder_w_cm']}) | {r['seam_floor_moved']} | {r['shoulder_y_floored']} | "
                 f"{len(r['slope_pairs'])} | {r['floor_moved']} ({r['floor_dx_px']}) | "
                 f"{r['cuff_arm_ratio'][0]}, {r['cuff_arm_ratio'][1]} | {r['shoulder_top_skin_r29']} -> "
                 f"{r['shoulder_top_skin']} | {r['fold']} | {r['uncovered_px']} | {r['excess_px']} | {r['runtime_s']} |")
lines += ["", "## Plan B", "", "| avatar | size | verdict | width factor (chest circ ratio) | collar y | hem y old -> new "
          "(vs body hem, cm) | drawn hem y | max widen px | shoulder top skin | uncovered | excess |", "|" + "---|" * 11]
for p in plan_rows:
    lines.append(f"| av{p['avatar']} | {p['name']} | {p['verdict']} | {p['factor']} ({p['chest_circ_ratio']}) | "
                 f"{p['collar_y']} | {p['old_hem_y']} -> {p['hem_y']} ({p['hem_vs_body_cm']:+}) | {p['drawn_hem_y']} | "
                 f"{p['max_widen_px']} | {p['shoulder_top_skin']} | {p['uncovered_px']} | {p['excess_px']} |")
first, last = garments[0], garments[-1]
lines += ["", f"## Per avatar: {first.name or first.pk} -> {last.name or last.pk} (sized | plan B)", "",
          "| avatar | sized hem y px (cm) | plan B hem y px (cm) | sized seam width px (cm) | plan B width factor | "
          "shoulder top skin r29 -> r30 (S, XL) | cuff / arm (S, XL; L, R) | uncovered sized S -> XL | "
          "excess sized S -> XL | floors S -> XL (seam, y, slope, side) | collar dy S -> XL (wanted, cap) |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
for av in avatars:
    a = next((r for r in ok if r["avatar"] == av.pk and r["garment"] == first.pk), None)
    b = next((r for r in ok if r["avatar"] == av.pk and r["garment"] == last.pk), None)
    pa = next((p for p in plan_rows if p["avatar"] == av.pk and p["garment"] == first.pk), None)
    pb = next((p for p in plan_rows if p["avatar"] == av.pk and p["garment"] == last.pk), None)
    if not (a and b and pa and pb):
        continue
    ppc = a["body_ppc"]
    dh, dw, dph = b["hem_y"] - a["hem_y"], b["shoulder_w_px"] - a["shoulder_w_px"], pb["hem_y"] - pa["hem_y"]
    fl = lambda r: f"{r['seam_floor_moved']}, {r['shoulder_y_floored']}, {len(r['slope_pairs'])}, {r['floor_moved']}"  # noqa: E731
    lines.append(
        f"| av{av.pk} {a['build']} | {a['hem_y']} -> {b['hem_y']} ({dh:+.1f} px, {dh / ppc:+.1f} cm) | "
        f"{pa['hem_y']} -> {pb['hem_y']} ({dph:+.1f} px, {dph / ppc:+.1f} cm) | {a['shoulder_w_px']} -> "
        f"{b['shoulder_w_px']} ({dw:+.1f} px, {dw / ppc:+.1f} cm) | {pa['factor']} -> {pb['factor']} | "
        f"{a['shoulder_top_skin_r29']} -> {a['shoulder_top_skin']}, {b['shoulder_top_skin_r29']} -> "
        f"{b['shoulder_top_skin']} | {a['cuff_arm_ratio']}, {b['cuff_arm_ratio']} | {a['uncovered_px']} -> "
        f"{b['uncovered_px']} | {a['excess_px']} -> {b['excess_px']} | {fl(a)} -> {fl(b)} | "
        f"{a['neck_dy']} ({a['neck_dy_wanted']}, {a['neck_cap']}) -> {b['neck_dy']} ({b['neck_dy_wanted']}, "
        f"{b['neck_cap']}) |")
with open(f"{OUT}/table_sized.md", "w") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))
