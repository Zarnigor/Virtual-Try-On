"""rembg model comparison for garment cleaning (2026-11-30, docs/09 #133): the production model REMBG_MODEL against
faster ones, on raw garment photos, with the production post-processing of apps/jobs/tasks._rembg_clean (mask only,
pants: background between the legs cleared, PNG transparency kept, holes filled; lighting flattening left out: it is
the same for every model).

    docker compose exec -T worker mkdir -p /tmp/rembg_in
    docker compose cp test-garments/. worker:/tmp/rembg_in/          # any raw photos (jpg / png / webp)
    docker compose cp tools/rembg_compare/run.py worker:/tmp/rembg_run.py
    docker compose exec -T [-e MODELS=isnet-general-use,u2netp,silueta] worker python manage.py shell < /tmp/rembg_run.py
    docker compose cp worker:/tmp/rembg_out/. tools/rembg_compare/out/

Per photo (a row): original | each model's cutout on grey, labelled with its median time of 3 runs (the model loaded
once before), IoU of the alpha >= 128 area vs the first model, mean |alpha difference| (0-255) on the union, and the
pixels where the binary masks differ (red = this model keeps, the first drops; blue = the reverse) as a 4th panel
under the cutout. Outputs: sheet.png, table.md, results.json in /tmp/rembg_out.
"""
import glob
import json
import os
import statistics
import time

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageOps
from rembg import new_session, remove

from apps.jobs.tasks import clear_background_between_legs
from apps.tryon_engine.warp import background_color, fill_alpha_holes, opening_mask

MODELS = os.environ.get("MODELS", "isnet-general-use,u2netp,silueta").split(",")
IN, OUT = os.environ.get("IN", "/tmp/rembg_in"), os.environ.get("OUT", "/tmp/rembg_out")
CELL = 300
os.makedirs(OUT, exist_ok=True)
paths = sorted(p for p in glob.glob(f"{IN}/*") if p.lower().endswith((".jpg", ".jpeg", ".png", ".webp")))
sessions = {m: new_session(m) for m in MODELS}


def final_rgba(src, mask, pants):
    rgb = src.convert("RGB")
    if pants:
        mask = Image.fromarray(clear_background_between_legs(np.array(rgb), np.array(mask)), "L")
    if "A" in src.getbands() or "transparency" in src.info:
        mask = ImageChops.darker(mask, src.convert("RGBA").getchannel("A"))
    img = rgb.convert("RGBA")
    img.putalpha(mask)
    arr = np.array(img)
    if arr[:, :, 3].any():
        arr = fill_alpha_holes(arr, opening_mask(arr, background_color(arr)))
    return arr


def fit(img):
    h, w = img.shape[:2]
    k = CELL / max(h, w)
    r = cv2.resize(img, (max(1, int(w * k)), max(1, int(h * k))), interpolation=cv2.INTER_AREA)
    out = np.full((CELL, CELL, 3), 255, np.uint8)
    y, x = (CELL - r.shape[0]) // 2, (CELL - r.shape[1]) // 2
    out[y:y + r.shape[0], x:x + r.shape[1]] = r
    return out


def on_grey(arr):
    a = arr[:, :, 3:4] / 255.0
    rgb = arr[:, :, :3] * a + np.array([128, 128, 128]) * (1 - a)
    return cv2.cvtColor(np.clip(rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)


def label(img, lines):
    for i, t in enumerate(lines):
        for col, th in (((255, 255, 255), 3), ((0, 0, 0), 1)):
            cv2.putText(img, t, (4, 14 + 15 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col, th, cv2.LINE_AA)
    return img


rows, results = [], []
for p in paths:
    try:
        src = ImageOps.exif_transpose(Image.open(p))
        src.load()
    except Exception as e:  # an unreadable file is skipped, not fatal
        print(f"skipped {os.path.basename(p)}: {e!r}")
        continue
    rgb = src.convert("RGB")
    name = os.path.basename(p)
    pants = "pants" in name.lower()
    top = [label(fit(cv2.cvtColor(np.array(rgb), cv2.COLOR_RGB2BGR)), [name[:34], f"{rgb.size[0]}x{rgb.size[1]}"])]
    bottom = [np.full((CELL, CELL, 3), 255, np.uint8)]
    ref = None
    for m in MODELS:
        remove(rgb, session=sessions[m], only_mask=True)  # warm-up
        ts = []
        for _ in range(3):
            t = time.perf_counter()
            mask = remove(rgb, session=sessions[m], only_mask=True).convert("L")
            ts.append(time.perf_counter() - t)
        arr = final_rgba(src, mask, pants)
        a = arr[:, :, 3].astype(np.int32)
        rec = {"photo": name, "model": m, "time_s": round(statistics.median(ts), 3)}
        if ref is None:
            ref = a
            rec.update(iou=1.0, alpha_mae=0.0)
            diff = np.full((*a.shape, 3), 255, np.uint8)
        else:
            A, B = ref >= 128, a >= 128
            union = A | B
            rec.update(iou=round(float((A & B).sum() / max(union.sum(), 1)), 4),
                       alpha_mae=round(float(np.abs(ref - a)[union].mean()) if union.any() else 0.0, 1),
                       extra_px=int((B & ~A).sum()), missing_px=int((A & ~B).sum()))
            diff = np.full((*a.shape, 3), 255, np.uint8)
            diff[A & B] = (200, 200, 200)
            diff[B & ~A] = (0, 0, 255)
            diff[A & ~B] = (255, 0, 0)
        results.append(rec)
        lines = [m, f"{rec['time_s']} s", f"IoU {rec['iou']}  mae {rec['alpha_mae']}"]
        top.append(label(fit(on_grey(arr)), lines))
        bottom.append(label(fit(diff), [f"{m}: red = extra, blue = missing" if ref is not a else f"{m} (reference)"]))
    rows.append(np.vstack([np.hstack(top), np.hstack(bottom)]))
    print(name, [(r["model"], r["time_s"], r["iou"]) for r in results if r["photo"] == name])

cv2.imwrite(f"{OUT}/sheet.png", np.vstack(rows))
json.dump(results, open(f"{OUT}/results.json", "w"), indent=1)
lines = ["| photo | model | time s | IoU vs " + MODELS[0] + " | alpha mae | extra px | missing px |",
         "|---|---|---|---|---|---|---|"]
for r in results:
    lines.append(f"| {r['photo']} | {r['model']} | {r['time_s']} | {r['iou']} | {r['alpha_mae']} | "
                 f"{r.get('extra_px', '-')} | {r.get('missing_px', '-')} |")
lines += ["", "| model | median time s | mean IoU | min IoU |", "|---|---|---|---|"]
for m in MODELS:
    rs = [r for r in results if r["model"] == m]
    lines.append(f"| {m} | {round(statistics.median(r['time_s'] for r in rs), 3)} | "
                 f"{round(statistics.mean(r['iou'] for r in rs), 4)} | {min(r['iou'] for r in rs)} |")
open(f"{OUT}/table.md", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
