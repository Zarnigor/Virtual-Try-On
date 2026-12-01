"""docs/09 #134: clean production renders of the T-shirts with real sizes (as the worker renders them) on every
avatar whose sex fits the garment; rows = avatars, columns = garments (sorted by chest_width). Small label only.

    docker compose exec -T [-e GARMENTS=110,111,112] backend python manage.py shell < tools/tryon_check/sized_sheet.py
    docker compose cp backend:/tmp/sized_sheet/. tools/tryon_check/out/sized_sheet/
"""
import os

import cv2
import numpy as np

from apps.avatars.models import Avatar
from apps.garments.landmark_checks import engine_landmarks
from apps.garments.models import Garment
from apps.tryon_engine import mls, warp
from apps.tryon_engine.flags import render_flags
from apps.tryon_engine.views import garment_fits_sex

ids = [int(v) for v in os.environ.get("GARMENTS", "").split(",") if v]
qs = Garment.objects.filter(pk__in=ids) if ids else Garment.objects.filter(type="tshirt", sizes__isnull=False)
garments = sorted(qs, key=lambda g: g.sizes["chest_width"])
OUT = "/tmp/sized_sheet"
os.makedirs(OUT, exist_ok=True)
flags = render_flags("avatar")
rows = []
for a in Avatar.objects.order_by("id"):
    base = cv2.imread(a.image.path, cv2.IMREAD_UNCHANGED)
    row = []
    for g in garments:
        if not garment_fits_sex(g.gender, a.sex):
            row.append(np.full((1200, 600, 3), 255, np.uint8))
            continue
        glm = engine_landmarks("tshirt", g.landmarks)
        s = mls.sized_scale_for(glm, g.sizes, a.landmarks, a.height_cm)
        img, _, dbg = warp.render_tryon(base, a.landmarks, [("tshirt", cv2.imread(g.image.path, cv2.IMREAD_UNCHANGED),
                                                             glm)], 1200, 600, fit_modes={"tshirt": g.fit_mode},
                                        sized_scale=s, **flags)
        cv2.imwrite(f"{OUT}/av{a.pk}_{g.pk}.png", img)
        img = img.copy()
        cv2.putText(img, f"av{a.pk} {a.sex} {a.build} {a.height_cm:g} sm | {g.name or g.pk}", (8, 22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        row.append(img)
        print(f"av{a.pk} #{g.pk}: s {s}, config {dbg.get('tshirt_config', {}).get('sized')}, "
              f"warnings {dbg['quality_warnings']}")
    rows.append(np.hstack(row))
sheet = np.vstack(rows)
cv2.imwrite(f"{OUT}/sheet.png", cv2.resize(sheet, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))
print(f"{OUT}/sheet.png", sheet.shape)
