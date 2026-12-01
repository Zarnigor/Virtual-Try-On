# 06. Try-on engine (backend, Python + OpenCV)

The approach was a day-1 proposal; what is built and in production is described from "Engine as built" on.

**MVP scope: T-shirt (short sleeve) + pants.** The body photo is taken in a short-sleeved or sleeveless top and
shorts/tight leggings, so no old sleeves or trouser legs show around the new garment.
**The garment adapts to the body** per its `fit_mode` (docs/09 #93): `adapt` is what the engine does; `keep_shape`
is used by the MLS engine (setting `TRYON_WARP=mls`, the default since docs/09 #105, see "MLS engine" and "Production
wiring" at the end); the `parts` engine warps it like `adapt`. **Decided
2026-11-11 (docs/09 #96): `keep_shape` = MLS preset A** (see "keep_shape decision" at the end of this file). There
is no size-mismatch display and no fit label.

Inputs: body (image + landmarks + height_cm and sizes, required at confirm since docs/09 #130) or avatar (image + landmarks + its own `height_cm` and measurements; the user enters none, docs/09 #124, #129),
garment (transparent PNG + landmarks by type).

## Steps
1. **Target landmarks**: own body = its marked landmarks. Avatar path = the chosen avatar's own landmarks (gender only, docs/09 #124; adjusting to measurements is dropped).
2. **Deformation (mesh / piecewise warp)**: pair garment landmark rows with body landmark rows by identical names
   and interpolate between them. Split the garment into parts, each with its own warp:
   - T-shirt: torso, left sleeve, right sleeve (sleeves are rotated/bent to the arm direction; A-pose arms are not parallel to the body)
   - Pants: waist-hip region, left leg, right leg (each leg to its own thigh/knee/ankle line)
3. **Composite**: place the deformed garment over the torso/legs; keep head, neck, hands and forearms on top or outside the garment.
   Feather edges; clip with the body mask.
4. **Output**: 600x1200 image.

## Known risks of mesh warp (be honest in the demo)
- Sleeves: flat-lay sleeves point about 20-30 degrees down, A-pose arms differ. Warp sleeves as separate parts.
- Stretch: because the garment always adapts, large scale changes distort prints/text. Quality guard (proposal, confirm thresholds):
  warn beyond about 1.4x or below 0.6x instead of distorting further.
- Mesh folding: wrong or crossing landmark pairs fold the mesh. Validate order and monotonicity before warping.
- Hem length: the body has no hem landmark. Use a rule (proportion from hip/crotch) or let the user mark it.
- Pants: leg angles, knee position and crotch are the hardest part; thighs touching breaks crotch detection.
- A warped garment looks flat (no wrinkles/shadows); the optional realistic render partially fixes this.

## Day-1 experiment (before building any pages)
One T-shirt and the three male avatars (slim, average, plus), then one pair of pants and the same avatars.
Pass criteria:
- shoulder and waist lines of the garment land on the body edge,
- sleeves sit on the arms,
- text/print is not visibly stretched,
- mesh does not fold or tear.
If it fails, stop and discuss the approach before continuing.

## Fallbacks if mesh warp is not good enough
1. Scanline warp: a separate horizontal scale per row between landmark rows, sleeves rotated separately. Simpler and predictable.
2. Narrow the demo to well-behaved garments (plain T-shirts, straight pants).
3. Lean more on the realistic AI pass to hide artifacts (cost and variability go up).

## Avatar path
**Changed 2026-11-23 (docs/09 #124):** gender only. The frontend picks that sex's `average` avatar; the garment is
warped to that avatar's own landmarks. `avatars/nearest/` stays in the backend, unused. Former text: pick the avatar
by sex and the nearest build from the (required) measurements; warp to the entered measurements.

## Performance
Result in under about 2 s without AI. AI is only for the optional realistic pass.
Libraries: `scikit-image` PiecewiseAffineTransform, or OpenCV `remap` / thin-plate spline.

## Engine as built (2026-11-10, `apps/tryon_engine/warp.py`, entry point `render_tryon`)
Scanline strips (torso, pants) + rigid affine sleeves. Diagnosed on the 6 real avatars with
`tools/tryon_check/run.py` (before/after images in `tools/tryon_check/out/compare/`, not in git). Rules:
- **Lengths follow the garment, widths follow the body.** One vertical scale per piece (T-shirt: body/garment
  shoulder width; pants: waist->crotch rise, both anchored). Every row's width is the body's span at that row
  (landmarks for the torso, the figure mask for the legs). Pinning each garment row to the same-named body row
  (day-1 version) distorted the garment wherever the two disagree (body hip = widest row just above the crotch).
- **T-shirt hem** = the garment's own length (was `hip + 0.3*(crotch-hip)` for every garment). Cut, not
  squeezed, if it would end more than 35 % of crotch->knee below the crotch. The collar above the shoulder line is kept.
- **Sleeves**: rigid piece (uniform scale + rotation), outer edge along the figure's outer silhouette edge
  (deltoid, then arm), attached at the shoulder. Shortened along the arm (warning) if it would pass half the
  arm. The body `armpit` landmark is not used: it is where the arms separate in the mask, far below the
  anatomical armpit (was: fixed `±22 px` sliver from shoulder to `armpit + 0.5*(crotch-chest)`).
- **Pants**: full length if the hem lands within 5 % of figure height of the ankle (it breaks over the shoe),
  else it ends where the garment ends. Below the knee the hem keeps the garment's own flare relative to its knee
  (was: squeezed to ankle width, 0.25x). Inner leg edges start at the crotch point (was `±5`/`±10 px`).
- **Hands and forearms above the garment**: arm runs from the figure mask beyond the sleeve hem are copied back
  from the base after compositing. Arms touching the body cannot be separated (warning "arm ... not separated").
- **Warnings** report distortion (horizontal / vertical scale of one segment > 1.4x), not width change.
- Order: pants under the T-shirt.

### Pants fit, round 26 (2026-11-20, docs/09 #120, `warp_pants`, `pants_edge`)
Replaces #59 (waistband blend, `pants_width` below the hip), the pants hang of #60, the loose-leg centreline of
#61 / #62, "Pants keep their own row widths" (#70), `fit_x` + its underlay + `hang_straight` (#118) and the round 25
benchmark (`pants_top`, deleted). The `fit` engine (`TRYON_PANTS_ENGINE=fit`, #114) is not touched.
- **Length:** the garment's waist..crotch lands on the body's waist..crotch (rise scale); its crotch..own bottom edge
  on the body's crotch..ankle (full length, `pants_scale`), or at the uniform scale `s` for shorter pants. The hem is
  the leg's own last row on the ankle line: no tail rows (`_tail_rows` is not used for pants any more).
- **Waist -> crotch (body crotch):** ONE piece. Every row = the figure's run through the crotch axis (clamped to
  10 % of the landmark width past the waist/hip landmarks, so a touching arm is not the hip) + 3 % ease
  (`PANTS_BODY_EASE`). The garment's own width is not used. Each row is mapped in two halves that meet on the axis:
  the garment's `crotch.center_x` lands on the body's crotch x in every row (`_warp_pieces`), so a fly, a drawstring
  or a print crosses the axis without a step.
- **Legs (below the body crotch only):** body leg run (clamped 25 % past the leg landmarks) + 3 % ease, opening to
  the garment's own leg width x `s` with a smoothstep over the first 20 % of crotch -> knee (`PANTS_LEG_OPEN`); cap
  1.8 x the body leg (below the knee: x the knee width). Centred on the body leg. The inner edge never comes closer to
  the axis than the garment's own gap between its legs (x `s`), or than the body leg's inner edge where that is
  further out; the rest of the width goes outward (a wide leg stays a leg, no skirt). Both edges leave the block's
  last row with the same smoothstep (no step at the crotch row). Every edge is monotonic from crotch to hem and
  smooth (`_leg_edges`: outward-only monotonic pass, blur, pushed back out); the body leg is always inside.
- **Outline alpha:** the geometric coverage of the model's span edges (about 1 px antialiased, the same every row),
  not the photo's soft edge; where the two halves / legs meet there is no edge.
- **Halo (`pants_edge`, after the warp):** nothing is eroded. The outer 3 px ring of the outer contour
  (`PANTS_RING`) takes its colour from the plain fabric only: k-means colour clusters of the deep px, clusters with
  >= 15 % of the fabric are plain, a px is plain within 40 of a plain centre; the ring is filled from the plain
  colour field blurred with sigma 4 px (the nearest plain px where none is near). A print or stitch at the edge is
  cut, never smeared along it. The photo background left between the legs is cleared before the warp
  (`clean_crotch_gap`, now for both engines) and the gap between the legs is kept open by the hole fill.
- Nothing above the body's waist row; the waistband top still dips 4 % at the centre (`curve_waistband`, used by
  the parts T-shirt's hem snap). Warnings: a row's horizontal scale vs `s` beyond 1.3x.
- `pants_width` / `waist_blend_width` stay only for the parts T-shirt's torso rows (`tshirt_row_width`).

### Realism pass (2026-11-10, docs/09 #60, `render_tryon`)
All three effects are OFF by default (docs/09 #63): `TRYON_SHADING`, `TRYON_CONTACT_SHADOW`, `TRYON_EDGE_FEATHER`
(env, read by `flags.render_flags()`). With all off the result is the warped, opaque garment over the avatar.
- Shading: `shading_map` = avatar luminance / its blur (sigma 25, normalised to the garment area), clipped 0.75..1.2,
  smoothed; garment RGB *= shade ** 0.7 (`shading_strength`, 0 = off). Alpha is never changed.
- Edges: the 1 px rim is dropped (photo background fringe) and the alpha feathered by ~1 px (colour grown from inside).
- Contact shadow: blurred garment alpha, 2 px inward and 3 px down, opacity 0.25, only on the figure, under the garment.
- Waistband: the top edge dips 4 % of the waist width at the centre (content bent with `cv2.remap`, fading by the hip).

### Opaque garments (2026-11-10, docs/09 #63, `garment_layer`, `fill_alpha_holes`)
- After rembg (`_rembg_clean`) and again after warping: alpha = 255 inside the largest outer contour, except its outer
  1 px edge. A hole is kept open only if its colour matches the photo background (median of the transparent pixels
  outside the garment, distance <= 40): e.g. a real neck hole. Openings are warped with the garment and stay open.
- Compositing is straight-alpha "over" and rows are resized premultiplied, so empty (black) pixels never darken
  edges or strip overlaps; newly opaque and soft-edge pixels take the colour of the nearest opaque garment pixel.

### T-shirt fit (2026-11-10, docs/09 #64, `warp_tshirt`, `head_neck_overlay`)
- One uniform scale `s` for both axes, set by the shoulder line: garment shoulder width * s = body shoulder + 4 %.
  (A length-based scale would put every hem at the same body row and stretch crop tops; the hem is the garment's own
  scaled length, cut, never squeezed, below crotch + 35 % of crotch->knee.)
- Rows: `tshirt_row_width` = body + 4 % at the shoulder line, smoothstep to max(garment * s, body + 4 %) by the
  garment's chest row, capped at 1.8x body. Below the arm separation the torso run in the mask is covered (+2 px).
- Looseness once per garment (mean chest/waist ratio, smoothstep 1.05x..1.15x): the row centre goes from the torso
  centre (tight) to the shoulder centre straight down (loose); both sides alike.
- Collar above the shoulder line: same uniform scale, centred, not fitted.
- Sleeves: rigid (s + rotation), see "Layer order" below (replaces the armhole reach-in and the 4 px cap).
- Head and neck: figure pixels within neck width + 6 px and above a U-shaped edge (half ellipse: 0.25 x neck width
  below the `neck` row at the centre, 0.3 x neck width above it at the sides, like a collar that wraps the neck) are
  drawn over all garments, feathered ~3 px; ghost-mannequin back collars never cover the neck.
- Shoulder cap: see "Layer order" (replaces the #65 band fill, which painted everything below the neck row).
- With pants: see "Layer order" (the hem is snapped by stretching; the #66 row repetition is gone).
- Warning: a row's width vs garment * s beyond 1.3x (e.g. a fitted blouse widened over broad hips).

### Solid colours (2026-11-10, docs/09 #67)
- `GARMENT_FLATTEN_LIGHTING=1` (default): at cleaning (`_rembg_clean`, and `build_demo` on import) a near-solid
  garment (`apps/garments/lighting.py`: saturation std <= 20, saturation-weighted hue std <= 12 deg unless grey,
  high-frequency luminance = L minus its blur (sigma 8 % of the width): std <= 16 AND share of |value| > 25 <= 1.5 %)
  gets pixel - 0.8 * (lowfreq - median) per channel. The outlier share catches small text/logos (docs/09 #68).
  Prints and multi-colour garments are untouched; alpha never changes.
- With all TRYON_* flags 0 the warp only resamples: rows and sleeves are resized/warped premultiplied, so interior
  pixels keep the source colour exactly (test `SolidColourTests`).

### Layer order (2026-11-10, docs/09 #79-#84, `render_tryon`, `LAYER_ORDER`)
One compositing order, bottom to top; every layer is clipped to its own region and has its own unit tests
(`RowWarpTests`, `HaloTests`, `TshirtLayerTests`, `TshirtFitTests`). The stacked patches (armpit fill, shoulder band
fill, hem row repetition, sleeve reach-in) were removed, not extended.

1. **Avatar.**
2. **Pants**: only from the body's waist row down (`result[:waist] = 0`). One waist -> crotch piece in two halves on
   the axis + two legs below the body crotch, all in one remap (`_warp_pieces`, round 26).
3. **T-shirt torso** (`warp_tshirt`, part `torso`): row warp of the garment without its sleeve regions (it samples
   3 px past the armhole line, so its clipped edge lies inside the sleeve's territory, never on the join).
4. **Rigid sleeves** (parts `sleeve_left`, `sleeve_right`), each pixel from exactly one piece (round 4, docs/09 #86):
   - Region in the garment (`sleeve_regions`): everything outward of the armhole line (shoulder point -> armpit
     point) down to the armpit row; below it, what lies outside the torso's own run. Rows where the sleeve is still
     joined to the torso (#17, #28) are split along a straight line from the armpit point to the torso edge of the
     first free row ("joined" = the run reaches more than 6 % of the chest span past the torso's median edge).
   - Placement: uniform scale s, rotated so shoulder -> sleeve_end follows the figure's outer edge line, pivot at the
     shoulder point, shifted sideways so the hem half is centred on the arm.
   - **Territory** = the sleeve's own garment pixels (+2 px soft edge) + 3 px past the armhole line, mapped by the
     rigid transform, thresholded at 0.5 (no feather). The sleeve is sampled from the WHOLE garment image, so across
     the join its alpha is the garment's own (opaque): no clipped soft edge meets another soft edge, no lightness dip.
     Outward of the armhole line only the sleeve exists (its contour is drawn once); inward of it (the 3 px overlap,
     the underarm) the sleeve is drawn over the torso.
   - **Shoulder slope clip** (`shoulder_slope_line`): the line fitted to the torso's top edge over the outer half of
     the shoulder (15-60 % of the way from the shoulder point to the centre). Within one armhole length of the
     shoulder point (fading out to 1.4x) the sleeve is clipped below it, antialiased: the rotated sleeve's top corner
     never rises above the shoulder (the boxy "pad"). Further down the arm the line says nothing (it cut across
     sleeves on avatars with spread arms).
   - The hem line (for the hands layer) is across the arm, just past the last sleeve pixel.
   Then, once, on the composited torso + sleeves: fill holes, and the **edge fix on the outer contour only**
   (`remove_halo(outer_only=True)`: alpha eroded 2 px, the next 2 px recoloured from the nearest interior pixel; holes
   and internal joins untouched). The torso rows that cover the avatar's own top are widened by those 2 px.
5. **Shoulder cap** (`shoulder_cap_layer`, flag `TRYON_SHOULDER_CAP`, default 1), composited UNDER the T-shirt layer
   (it shows only where the garment does not): a small polygon per side between the collar (the garment's highest
   top pixel on that side, or neck + 6 px if further in) and the shoulder point, from the garment's top edge up by at
   most 3 % of the figure height, never above the collar top, never inside the opened neckline, figure pixels only,
   3 px under the garment's top edge (no gap). Colour: per column the median of the garment's solid pixels 3..15 rows
   under its top edge, median-filtered along the shoulder (9 px): never skin, never black, a stitch line is ignored.
   It is added after the edge fix (it has no photo fringe; eroding it would bare a 2 px rim of skin).
6. **Neck-gap fill** (`neck_gap_fill_fn`, flag `TRYON_NECK_GAP_FILL`, default 1): see "Neck zone".
7. **Head and neck** of the avatar (one smooth lower edge, see "Neck zone").
8. **Hands and forearms** of the avatar beyond the sleeve hem line.

Shared steps, each done once per garment in `garment_layer`: fill holes -> area-resample to about the final size when
the uniform scale is below 0.8 (`_prescale`; a 1500 px photo squeezed by the bilinear warp alone aliases) -> halo
removal (`remove_halo`, flag `TRYON_HALO_REMOVAL`, default 1: alpha eroded 2 px, the next 4 px ring recoloured from the
nearest interior pixel; deeper pixels untouched) -> warp -> fill warp seams. T-shirt: the halo removal runs after the
warp, on the outer contour of the composited pieces (step 4 above), not on the source.

Row warp (`_warp_rows`, replaces the integer `_scanline_strip`): control rows every 3 px, (y, left edge, right edge)
for source and destination, interpolated per pixel row and sampled with `cv2.remap` (bilinear, premultiplied):
positions and widths are sub-pixel, edges antialiased, nothing is drawn outside the rows. Span edges are averaged over
5 control rows (`_smooth_rows`): per-row silhouette jitter of 1 px made stair steps in every oblique line of a print.
The last row continues to the garment's own bottom edge (`_tail_rows`), so trims below the hem landmark are kept.

Width rules (unchanged, now symmetric): row width = max(garment * s, body + ease), spread evenly around the row
centre, also when the body run in the mask forces it wider. Body under a T-shirt includes the pants: a T-shirt row
that overlaps the pants layer is at least as wide as the pants there (no waistband beside the hem).

Hem length rule (flag `TRYON_HEM_RULE`, default 1, docs/09 #91, proposed): the T-shirt's bottom edge lands on
`body_hem_y` = hip + 0.35 x (crotch - hip), at most crotch - 10 px (settings `TRYON_HEM_HIP_FRACTION`,
`TRYON_HEM_CROTCH_MARGIN`), + the 2 px the edge fix takes off. Uniform scale down to the chest row, then the chest ->
hem rows are stretched or squeezed; widths unchanged; no crotch cut, no hem snap, no tail rows (the trims below the hem
landmark are part of the fitted length). With the flag off, the rules below apply.

Hem over waistband (`hem_over`, flag `TRYON_HEM_SNAP`, default 1): a hem that ends 0..(12 px + 4 % of the shoulder
width) above the pants top is moved to 6 px past it (plus the waistband's centre dip) by stretching the rows below
the chest row; nothing is repeated. A crop top further up is left alone.

Shoulder landmarks on the sleeves (`normalize_tshirt_landmarks`): when the garment's shoulder span is more than
1.35 x its chest span (#28: 1.55 x, the points are on the hanging sleeves' outer edge), the armhole tops are estimated
at 12 % of the chest span outward of each armpit, on the top outline, with a warning. Otherwise the uniform scale
shrank the whole garment (torso "distorted 1.45x wider") and the armhole line cut each sleeve in two.

### Neck zone (2026-11-10, docs/09 #85, flag `TRYON_NECK_FIX`, default 1)
Neck zone = neck row .. shoulder row, +- 6 % of the figure height (`neck_zone_rows`). The T-shirt layer's alpha, the
head/neck edge and (neck-gap fill) a thin strip of the avatar's own tank collar change there; nothing else.
- **Inner back collar transparent** (`back_collar_geometry`, `clear_back_collar`): a ghost-mannequin photo shows the
  inside of the back of the collar through the neck hole. It is the area between the back rim (the run of columns whose
  top pixel is within 3 px of the highest one, around the centre) and the front neckline, modelled as a half ellipse
  0.33 x rim width deep, 10 % narrower than the rim on each side so the collar ring stays. Applied only if the rim is
  crew-neck sized (12-58 % of the chest span) AND the inside is at least 10 % darker (mean luminance) than the ring below
  it; otherwise nothing is removed. The region (a column above the rim line + the half ellipse) is made transparent in
  the finished layer (alpha only, edge antialiased ~1.5 px), so the avatar's own neck shows through.
- **Head/neck overlay** stays on top (`head_neck_overlay`, round 4): one smooth, antialiased lower edge: the U under
  the chin, continued upward outside the neck at 3 px per px (no vertical wall: the steps and the rectangular edge
  under the chin came from the walls at neck +- 6 px). Feather sigma 1.0 px (about 3 px 10-90 %, `NECK_FEATHER_FIX`).
  With an opened neckline the edge stays at least 1 px above the inner edge of the front collar band (band visible).
- **Neck-gap fill** (`neck_gap_fill_fn`, flag `TRYON_NECK_GAP_FILL`, default 1): where the avatar's own non-skin
  pixels (the grey tank collar sitting higher than the garment's collar) remain between the head/neck overlay and the
  garment, inside the neck columns (the opening rim, else neck + 6 px) and above the shoulder row, they are painted in
  the skin colour sampled from the neck centre (median), feathered ~2 px. "Not skin" = Lab chroma below 45 % of the
  skin's, or hue more than 30 degrees away (brightness ignored: the shadow under the chin is skin). On the 6 avatars x
  3 T-shirts it touches 0-90 px per render. It is a small redraw of the avatar's clothes at the neckline, only where a
  T-shirt is drawn: `TRYON_NECK_GAP_FILL=0` turns it off (the grey collar then shows).
- **Shoulder edge** (`smooth_shoulder_alpha`): in the neck zone rows the binary alpha is blurred (sigma 1.5) and
  re-thresholded with a ~1.5 px ramp; newly visible pixels take the local mean of solid garment colour; the solid
  interior is untouched.
- The shoulder cap skips the columns of the opened neckline (it painted a black lip beside it).
- Check tool: `tools/tryon_check/neck.py` (before/after crops, 3x, `out/neck/`).

### Known limits (draft, 2026-11-10; contact sheets: `tools/tryon_check/matrix.py`)
- **The avatar's own clothes show wherever the garment does not cover them** (never redrawn, hard rule): the grey
  top under a crop top that ends more than ~20 px above the pants (female plus + #34), and its straps beside a wide
  neckline on broad shoulders (male average / male plus + #34).
- **Pants legs are monotonic** (round 26): a balloon keeps its width but a cuff that narrows below it (joggers) no
  longer tapers; a calf bulge on tight pants is bridged (the leg is a little straighter than the body leg).
- **Pants hem slits show the leg** (round 26): #48's own hem slit is drawn open (the #118 underlay that covered it
  is gone); full-length pants end on the ankle line, so the shoe top is no longer covered by long pants.
- **Sleeves are rigid**: a puff sleeve (#17) stands off the arm like a box; folds do not follow the arm. Above the
  arm separation row the arm is not known from the mask, so the sleeve is centred from the outer edge and the arm
  width measured lower down.
- **Mis-marked shoulder landmarks** are only estimated (see above); marking the armhole tops is still better.
- **Halo removal** (T-shirts) assumes a fringe of at most ~6 px at the warped size; details thinner than 4 px
  (drawstrings, lace tips) lose 2 px. Rows pants are not eroded (round 26, `pants_edge`): a print or stitch within
  3 px of their outline is painted over with the plain fabric. `TRYON_HALO_REMOVAL=0` keeps the cleaned image as is.
- **Dropped-shoulder one-piece warp** (`TRYON_DROPPED_SHOULDER_SINGLE`, default 0, docs/09 #90): removes the shoulder
  pad on #36 but shears the sleeves below the armpit into stepped blocks, so it is off; #36 uses the torso + rigid
  sleeves path described above (with its shoulder corner).
- **Dropped-shoulder T-shirts** (white oversized #36): the torso's shoulder line runs out past the body's shoulder
  and the rigid sleeve then hangs down at the arm angle, so the outline has a corner at the shoulder. No sleeve pixel is
  above the shoulder line (measured: 0.0 px on 6 avatars x 3 T-shirts); the corner is the garment's own silhouette
  meeting a rigid sleeve. A bending sleeve (mesh) would be needed to round it.
- **A print crossing the shoulder join** (a stitch from torso into sleeve) is split there by a few px: torso and
  rigid sleeve map it differently. The edge fix's 2 px ring takes the nearest interior colour, so a stitch lying right
  at the edge is smeared into the ring.
- **The avatar's grey top beside the torso** where the arm still touches the body (1-4 px strips below the armpit,
  female slim/average): those rows are not widened (the mask run includes the arm). Same as before this round.
- **Neck-gap fill is for admin avatars only** (docs/09 #89, docs/02 rule 12): `render_tryon(source=...)` runs it only for
  `source="avatar"`; an own body (`"body"`, also the default) never gets it, whatever `TRYON_NECK_GAP_FILL` says.
- **Hem rule squeezes or stretches** the chest -> hem rows (docs/09 #91): a garment much longer or shorter than the
  rule (a peplum blouse like #17, a crop top) loses its own proportions below the chest; crop tops no longer show
  as crop tops while `TRYON_HEM_RULE=1`.
- **Too long T-shirts** (hem rule off) are cut flat at crotch + 35 % (the hem trim is lost: #17 on male plus).
- **Demo results** precomputed before this change are stale until `build_demo` is run again.
- **Neck fix on V necks and blouses**: a garment with a dark inside that passes the crew-neck size test (blouse #17) gets
  a scoop neckline instead of its V. Garments whose inner back is as bright as the ring (white shirts without shading)
  keep the old look (a flat patch under the chin). `TRYON_NECK_FIX=0` restores the previous behaviour.

### MLS single-field benchmark (2026-11-11, `tools/warp-benchmark/`, NOT the production path)
Method: the whole T-shirt warped by ONE rigid MLS field (Schaefer et al. 2006), inverse: control points p = body,
q = garment, f(v) = R(v - p*) + q* with the weighted best rotation; garment points pre-scaled by the shoulder-width
ratio (rigid MLS has no scale). Field on a 1/4-resolution grid, upsampled, one `cv2.remap`; alpha 1.0 and 1.5. No
torso/sleeve/cap parts, no fills. Pairs: neck (collar edges + bottom centre, auto, weight 5, targets by the uniform
scale), shoulder seam -> shoulder, armpit (auto: deepest outline convexity defect) -> armpit, chest/waist edges, hem
(rule in docs/09 "Still open"), 2 cuff corners per sleeve (auto) -> along the arm direction (shoulder -> arm centre
at armpit + 10 % of the figure height), length and width by the torso ratios. Pairs breaking the row or left/right
order are rejected. A chest pair whose garment chest is at or above the garment armpit (marked `armpit.y` or the
detected corner), or whose vertical order against another row pair differs between garment and body, is dropped
(`drop_crossing_chest`, docs/09 #94): never a crossing pair, never a rejected garment. Tests: `test_mls.py`.
Then the edge fix once on the outer contour and the production neck/head and hands overlays.
Run: `tools/warp-benchmark/run.py` (sheets `out/sheet_mls.png`, `out/sheet_production.png`, `out/results.json`).

Results (6 avatars):
- **Garments skipped**: the sky-blue V-neck #39, #36 and #17. Their neckline cannot be auto-detected: the alpha
  outline has a flat top and no darker inner back (centre-column colour distance to the fabric <= 5 on #36, noisy
  10-20 on #39/#17). No values were invented. Only #28 (black, crew neck with a darker inner back) ran.
- #28 auto: neck crew (inner back), armpits at garment y 166/174 (the sleeves hang joined below the real underarm),
  cuffs auto. The chest pairs were rejected by the order check (garment chest y 122 is above those armpits).
- Fold ratio (inverse Jacobian det < 0, garment pixels): alpha 1.0: 0.1-0.6 %; alpha 1.5: 2.7-4.5 %. Local scale
  p1..p99: about 0.4-0.7 .. 6.5-11.8 (alpha 1.0); the extremes are at the underarm / sleeve-torso junction.
- Pixels above the shoulder slope line outside the shoulder +4 px: 0 everywhere. Floating components: 0 (alpha 1.0);
  11 px on female plus at alpha 1.5. Runtime 0.06-0.07 s per render (target < 2 s).
- Looks: no shoulder pad, but the sleeves flare out horizontally like bat wings (the cuff targets pull the sleeve,
  the torso points pull the side, nothing holds the region between), the outer shoulder/deltoid is bare above the
  sleeve on most avatars, crescent holes at both underarms, the torso sides pinch in below the armpit so the avatar's
  grey top shows, and the hem is curved. Production is clearly better on #28 on all 6 avatars.


### MLS single-field benchmark, round 2: marked landmarks + fit strength k (2026-11-11, NOT the production path)
Module `tools/warp-benchmark/mls_landmarks.py` (`warp(garment_rgba, garment_lm, body_lm, out_size, alpha, k)`),
runner `run_landmarks.py` (exports the garments read-only to `tools/warp-benchmark/data/`, not in git). Same rigid
MLS solver, grid, remap, edge fix and neck handling as round 1, but every control point comes from the **marked**
garment landmarks (docs/09 #92 set), paired by name: collar edges + collar_bottom (V tip on a V neck; anchors, weight
5, alignment only), shoulder seam, armpit, chest and waist edges, hem (benchmark rule, docs/09 "Still open"),
sleeve_cuff_outer/inner -> derived along the arm direction (length by the shoulder-to-hem ratio, width by the chest
width ratio, cuff line perpendicular to the arm). A garment missing any of these is skipped, never filled in.
Pairs are checked before warping (`drop_crossing_chest`, then the row and left/right order).

**Fit strength k:** the garment is first aligned by ONE uniform scale (body / garment shoulder width) + translation
(shoulder-line centres together; the neck anchors ride on it). Each target = aligned point + k x (body point -
aligned point). k = 1 full fit, k = 0 the aligned garment unchanged.

Results (6 avatars: male + female slim/average/plus; alpha 1.0, k 1.0 unless noted; `out/results2.json`):
| garment | fold ratio | local scale p1..p99 | floating px | above shoulder line | runtime |
|---|---|---|---|---|---|
| #28 black (male) | 0-0.56 % | 0.53-0.73 .. 2.1-3.1 | 0 | 0 | 0.06-0.08 s |
| #44 green print, oversized | 2.2-3.3 % | 0.16-0.22 .. 4.7-5.4 | 0 | 0 | 0.06 s |
| #44 alpha 1.5 | 1.4-3.3 % | 0.14-0.18 .. 5.5-8.5 | 0 | 0 | 0.06-0.07 s |
| #44 k 0.5 | 0-0.11 % | 0.33-0.40 .. 1.9-2.4 | 0 | 0 | 0.06 s |
| #43 white fitted (female) | 0-0.50 % | 0.29-0.40 .. 1.8-2.8 | 0 | 0 | 0.06-0.07 s |
| #40 sky-blue V-neck | 0.18-0.92 % | 0.18-0.24 .. 1.2-2.1 | 0 | 0 | 0.06-0.07 s |
- **#45 white oversized skipped**: no `collar` landmark marked (collar_bottom only). So alpha 1.5 and k 0.5 ran on #44 only.
- #44: chest is marked above the armpit (oversized), so both chest pairs are dropped on every avatar. Local scale at
  the armpit / inner-cuff targets (they almost touch, not moved or merged): min 0.37-0.59, max 0.70-1.05 (k 1),
  inner cuff down to 0.31 on female average; k 0.5: 0.54-0.80. Worst fold: #44 on female slim (3.3 %),
  `out/crop_worst.png`.
- Looks (k 1): no floating strips anywhere (production has skin slits between its rigid sleeves and the torso on most
  cells of #43, #40, #44). #44 is pulled into an hourglass: balloon "pad" sleeves, S-shaped folds down both torso
  sides, the print squeezed at the waist. #28/#43/#40 read as T-shirts but the outer shoulder is bare above the
  sleeve on male plus, the sleeve edges are ragged/rippled (#43, #40), and the avatar's grey top shows beside the
  torso at the waist on the plus avatars.
- k 0.5 vs 1.0 (#44): k 0.5 keeps the boxy oversized shape, no folds, print undistorted; but the garment no longer
  follows the body (bare skin at the top of the shoulders on female slim, wider than the body everywhere). A per-
  garment k (keep_shape ~ 0.5, adapt 1.0) is an option for docs/09 #93, the owner's choice.
Sheets: `out/sheet_mls_k1.png`, `out/sheet_production.png` (same layout), `out/sheet_k05_vs_k1.png`.

### MLS single-field benchmark, round 3: `keep_shape` proposal = per-point fit strength (2026-11-11, NOT production)
`mls_landmarks.warp(..., k_map=...)`: the single k becomes a per-point, per-axis k. Same alignment (uniform scale +
translation) and pair names; target = aligned point + (kx, ky) * (body point - aligned point). `k_map` = group ->
number or `{"x", "y"}`; groups neck, shoulder, armpit, chest, waist, hem, cuff (both cuff corners; their derived
arm-direction targets are kept, only weighted by k); an unnamed group uses `k`. Neck targets are the alignment itself,
so their k has no effect. Presets (`mls_landmarks.PRESETS`):
- **A**: neck 1.0; shoulder x 0.5, y 1.0; armpit, chest, waist 0.3; hem x 0.3, y 0.5; cuff 0.3.
- **B**: as A with shoulder x 0.8; armpit, chest, waist 0.5; cuff 0.5.
New metrics: `bare_shoulder_px` (figure pixels not covered by the garment in the band from the line collar edge target
-> body shoulder point down 0.15 x shoulder width) and `print_distortion` (std / mean of the forward local area scale
over the pixels sampled from the detected print box; #44 only). Runner `run_keep_shape.py` (k 1.0 | k 0.5 | A | B on
all avatars, sheet `out/sheet_keep_shape.png`, crop `out/crop_keep_shape_worst.png`, `out/results3.json`).

**Gate (fixed 2026-11-11, docs/09 #95):** only a missing required landmark skips a garment. A chest above the armpit
runs with the chest pair not used ("chest not used" in `results3.json`; never moved or swapped): the torso is driven by
armpit, waist and hem. The first run of 0f2d35f wrongly refused that case.

Results (#44 on the 6 avatars; **#45 skipped: no `collar` landmark**; #44 "chest not used" in every run):
| variant | fold ratio | local scale p1..p99 | bare-shoulder px | print distortion | runtime |
|---|---|---|---|---|---|
| k 1.0 | 2.2-3.3 % | 0.16-0.22 .. 4.7-5.4 | 39-125 | 0.17-0.28 | 0.06-0.07 s |
| k 0.5 | 0-0.11 % | 0.33-0.40 .. 1.9-2.4 | 67-175 | 0.06-0.08 | 0.06-0.07 s |
| A | 0 % | 0.44-0.53 .. 1.1-1.3 | 81-192 | 0.035-0.043 | 0.06-0.07 s |
| B | 0-0.11 % | 0.33-0.40 .. 1.9-2.3 | 67-175 | 0.06-0.09 | 0.06 s |
- Floating components 0 and pixels above the shoulder slope line 0 in every run. Local scale at the armpit / inner
  cuff targets (not moved or merged): A 0.61-0.83, B 0.54-0.86, k 1.0 down to 0.31.
- Looks: A and B keep the boxy oversized shape, no balloon sleeves, no S-folds, print not squeezed (A is the least
  distorted). k 1.0 is the hourglass of round 2. **Bare shoulders remain in every variant** (A even slightly more than
  k 1.0): a skin triangle between the collar and the sleeve top, clearest on male plus and female slim (worst A/B case
  `out/crop_keep_shape_worst.png`: B, female slim, fold 0.11 %).
- Why the presets do not fix it: the alignment already puts the garment shoulder line on the body's, so the shoulder
  y k has no effect, and B differs from uniform k 0.5 only by shoulder x 0.8 (nearly identical results). The gap is the
  garment's own top edge sloping down from the collar faster than the body's shoulder (#44 shoulder points are marked
  inside the chest width). Not tested here: a control pair on the shoulder slope (collar edge -> shoulder midpoint).
Sheet `out/sheet_keep_shape.png` (#44 only: k 1.0 | k 0.5 | A | B x male slim, male plus, female average).

### MLS keep_shape benchmark, round 4: bare-shoulder triangle (2026-11-11, NOT production)
Base preset A (`mls_landmarks.py`, runner `run_shoulder_slope.py`, `out/results4.json`). Variants:
- **V1 = A + shoulder_slope pair** (`slope_l|r`, k 1.0): garment point = the garment's top edge (first alpha row) at
  50 % between collar_* and shoulder_* in x (measured, never entered); body point = 50 % along the slope line neck
  edge @ neck.y -> shoulder point, raised (never lowered) to the figure's own top edge at that x, plus 3 px for the edge
  fix. `validate_slope`: between collar and shoulder in x, above armpit and cuffs, on both sides, else dropped.
- **V2 = A + alignment tweak**: uniform scale x 1.05, then the alignment moves up (never down) until the aligned garment
  top edge at the slope x is not below that body point. The neck opening follows the same alignment.
- **V3 = V1 + V2.**
New metric `excess_px`: garment pixels over the background above the slope line (garment floating above the shoulder).

Results (#44 on the 6 avatars; **#45 skipped: still no `collar` landmark**; "chest not used" in every run):
| variant | bare-shoulder px | excess px | fold | local scale p1..p99 | print distortion | runtime |
|---|---|---|---|---|---|---|
| A | 81-192 | 0 | 0 % | 0.44-0.53 .. 1.11-1.29 | 0.035-0.043 | 0.06-0.07 s |
| V1 | 56-166 | 0 | 0 % | 0.44-0.53 .. 1.11-1.30 | 0.035-0.043 | 0.06-0.07 s |
| V2 | 0-89 | 133-340 | 0 % | 0.46-0.56 .. 1.13-1.31 | 0.037-0.045 | 0.06-0.07 s |
| V3 | 0-85 | 73-187 | 0 % | 0.46-0.55 .. 1.13-1.31 | 0.037-0.046 | 0.06-0.07 s |
- Local scale min/max is at the sleeve near the waist/hip rows in every variant (V3 min on 2 avatars at the torso near
  the shoulder, 0.44-0.48). Floating 0, pixels above the shoulder line outside the shoulder 0 everywhere.
- V1 helps only 15-30 %: one point at 50 % pulls the edge up there, but the outer half (slope point -> deltoid) still
  shows a skin triangle (worst V1-V3: V1 on male plus, 166 px, `out/crop_shoulder_slope_worst.png`).
- V2/V3 close the gap on male average, female average/plus (0-13 px) and halve it on the slim avatars, but male plus
  keeps 85-89 px. The price is the garment sitting above the shoulder over the background (excess): V3 about half of
  V2 (the slope pair holds the edge on the body instead of letting the whole garment rise).
Sheet `out/sheet_shoulder_slope.png` (#44: A | V1 | V2 | V3 x male slim, male plus, female slim).

### MLS keep_shape benchmark, round 5: re-marked oversized landmarks (2026-11-11, NOT production)
Same code as round 4 (`run_shoulder_slope.py`, now re-exporting #44/#45 from the DB first and adding uniform k 1.0 /
0.5 references; `out/results4.json` overwritten). Re-marked: shoulder_* at the sleeve seam on both, #45 has collar
points, #45 chest at armpit height (486 vs 483: chest used); #44 chest 309 still above armpit 374: chest not used.
| garment / variant | bare-shoulder px | excess px | fold | local scale p1..p99 | print distortion |
|---|---|---|---|---|---|
| #44 k 1.0 | 0-2 | 1658-3840 | 2.2-3.5 % | 0.19-0.25 .. 3.0-4.7 | 0.087-0.185 |
| #44 A (V0) | 0-2 | 1679-3719 | 0 % | 0.36-0.46 .. 0.85-0.97 | 0.021-0.029 |
| #44 V1 slope pair | 0-2 | 818-2023 | 0 % | 0.35-0.44 .. 0.84-0.97 | 0.021-0.029 |
| #44 V2 align tweak | 0 | 2403-4822 | 0 % | 0.37-0.48 .. 0.80-0.92 | 0.023-0.031 |
| #44 V3 both | 0 | 1270-2735 | 0 % | 0.37-0.45 .. 0.80-0.96 | 0.023-0.030 |
| #44 k 0.5 | 0-2 | 1653-3719 | 0.02-0.62 % | 0.28-0.38 .. 1.08-1.45 | 0.028-0.046 |
| #45 k 1.0 | 0-6 | 1152-3067 | 0.44-1.30 % | 0.15-0.20 .. 1.5-2.8 | - |
| #45 A (V0) | 0-3 | 1047-2744 | 0-0.07 % | 0.26-0.35 .. 0.51-0.59 | - |
| #45 V1 | 0-5 | 489-1533 | 0-0.07 % | 0.26-0.33 .. 0.51-0.59 | - |
| #45 V2 | 0 | 1659-3704 | 0-0.06 % | 0.28-0.36 .. 0.49-0.60 | - |
| #45 V3 | 0 | 894-2199 | 0-0.06 % | 0.27-0.34 .. 0.49-0.63 | - |
| #45 k 0.5 | 0-6 | 1069-2802 | 0-0.29 % | 0.22-0.29 .. 0.56-0.72 | - |
Floating 0 everywhere; runtime 0.06-0.08 s. Local scale min mostly on the sleeve near the waist rows; V1/V3 on #45 at the
torso near the shoulder (0.24-0.30). Scale < 1 = the large garment photos are shrunk.
- **The re-marking closes the bare-shoulder gap by itself** (A: 0-3 px; was 81-192 in round 4). Worst A/V1-V3: #45 V1
  male slim, 5 px (`out/crop_shoulder_slope_worst.png`, a sliver at the outer shoulder edge).
- The cost is excess: the garment's own sloped top now sits above the body's shoulder line over the background
  (rounded, raised shoulders). V1 halves it (the slope pair pins the top edge to the body), V2 raises it, V3 is between.
  None is 0. Visually A/V1 look like a natural dropped shoulder; V1/V3 on male plus pull the top edge up towards the jaw.
- Specks (violet/grey dots at the old shoulder-gap edges on #44): garment edge pixels with partial alpha 87-173 left by
  the 2 px edge fix, blended over skin/white. Not alpha holes (#44 has none) and not the avatar's photo edge.
Sheet `out/sheet_shoulder_slope.png` (rows #44, #45; k1.0 | A | V1 | V2 | V3 x male slim, male plus, female slim).

### keep_shape decision (owner, 2026-11-11, docs/09 #96)
`fit_mode = keep_shape` = the single-field rigid MLS warp (`tools/warp-benchmark/mls_landmarks.py`) with the per-point,
per-axis fit strength **preset A**: target = aligned point + k x (body point - aligned point), alignment = one uniform
scale (shoulder widths) + translation (shoulder-line centres).
| group | k |
|---|---|
| neck (collar_left/right, collar_bottom) | 1.0 (anchors: target = alignment) |
| shoulder | x 0.5, y 1.0 |
| armpit, chest, waist | 0.3 |
| hem | x 0.3, y 0.5 |
| sleeve cuffs (outer, inner; arm-direction targets) | 0.3 |
`adapt` = k 1.0 everywhere (unchanged). No shoulder_slope pair, no alignment tweak (rejected, docs/09 "Rejected").
**Landmark requirement:** `shoulder_*` marked at the sleeve seam (on dropped shoulders: where the sleeve starts, out on
the arm), collar points present; a chest above the armpit is allowed (warning only) and its pair is not used.
With the old marking (shoulder inside the chest width) preset A leaves a bare-shoulder triangle (round 3/4).
Evidence: `tools/warp-benchmark/out/sheet_shoulder_slope.png` (column A), round 5 table above: bare shoulders 0-3 px,
fold 0-0.07 %, print distortion 0.021-0.029 (#44). Known cost: the garment's own sloped top sits above the body's
shoulder line (excess 1000-3700 px, a natural dropped-shoulder look). Hem: benchmark assumption, still open (docs/09).
- **Collar off the neck (2026-11-20, docs/09 #121, in production for keep_shape, no setting):** the shoulder-line
  alignment put #44's collar line 12-22 px ABOVE the body's mid-neck row (t = -0.26 .. -0.57 on the neck ->
  shoulder span), while regular adapt T-shirts put it at t 0.10-0.34 (#28, #43, #40, #45). `collar_bottom` is not
  the problem (#44 0.62-0.82, crews 0.49-0.78). Now `keep_neck_pairs` (render_tryon always, `tshirt_layer(keep_neck=)`
  default off for the frozen fixtures): every MLS target moves down by `keep_neck_dy` = round(neck.y + 0.25 x
  (shoulder.y - neck.y) - collar line), only down; then the shoulder targets' y is bound to the body's shoulder row
  (x as aligned) so the shoulders are not left bare; the back-collar opening moves with it. `tshirt_config.keep_neck_dy`.
  A pure shift (tried first) left 585-2135 bare-shoulder px on #44 (avatar's skin and tank strap above the sloped
  garment shoulders).
  Numbers (`tools/warp-benchmark/run_neck27.py`, #44 / #45 x 6 avatars as keep_shape): #44 dy 24-34 px, collar line
  on the target (<= 0.5 px), garment px over the neck 1377-2868 -> 13-293, bare-shoulder px 0-15 -> 174-335 (crew
  adapt T-shirts on the same avatars: #43 185-1411, #28 20-457: the trapezius a regular T-shirt leaves open), new
  holes 0. #45 (landmarks re-marked by the owner, adapt in the DB): dy 0-3, unchanged. Sheets
  `out/neck27/sheet_<id>.png`, crops `out/neck27/crop_<id>_<avatar>.png`. Still visible: a small grey tank-strap
  wedge beside the collar on avatar 3.
### MLS benchmark, round 6: fitted T-shirts, sleeves/hem/coverage and fit strength k (2026-11-11, NOT production)
`tools/warp-benchmark/mls_fitted.py` (retarget hook on `mls_landmarks.warp`), runner `run_fitted.py`
(`out/results6.json`). #28, #43, #40 re-exported from the DB (re-marked). 6 avatars. #28 chest above armpit: chest not
used. Before = round-2 MLS (k 1.0, no retargeting) on the same landmarks.
Changes: (1) cuff width = min(garment cuff width x torso ratio, perpendicular arm width x 1.1), cuff centre on the arm
centre line (fitted through the first 20 separated arm rows and extrapolated up: short sleeves end above the row where
the arm separates from the torso in the mask), cuff line perpendicular to the arm; (2) so the inner/outer corners land
on (or 5 % past) the arm's edges; (3) hem x = torso silhouette at hem_y + 2 % (landmark span when the run merges with
the arms) and a hem centre pair `hem_c`; (4) shoulder target moved out to the acromion (outer silhouette edge 4 px
below the shoulder line) when it is further out; (5) after the 2 px erosion, alpha < 0.9 is removed (no soft specks).
Per-point k: neck and shoulder 1.0, armpit/chest/waist/hem/cuff = the run's k.
New metrics (`coverage_metrics`): uncovered body px (shoulder line -> hem row, arms beyond the cuff excluded), excess px
(garment outside the silhouette dilated by 2 % of the shoulder width), sleeve-torso gap px (below the armpit), hem
curvature (max deviation of the bottom edge from a straight line, central 90 %).

Means over the 6 avatars (ranges in `results6.json`):
| garment | run | uncovered | excess | gap | hem curve px | fold | runtime |
|---|---|---|---|---|---|---|---|
| #28 | before k 1.0 | 6255 | 1189 | 324 | 2.7-23.5 | 0-0.27 % | 0.06-0.07 s |
| #28 | after k 1.0 | 6149 | 186 | 334 | 4.0-12.8 | 0-0.56 % | 0.08 s |
| #28 | after k 0.7 | 6798 | 145 | 281 | 3.0-7.0 | 0-0.01 % | 0.08 s |
| #28 | after k 0.5 | 7297 | 151 | 250 | 3.0-4.0 | 0 % | 0.08-0.09 s |
| #43 | before k 1.0 | 10226 | 568 | 1316 | 12.0-31.6 | 0-0.50 % | 0.06-0.07 s |
| #43 | after k 1.0 | 9523 | 52 | 1224 | 7.5-17.8 | 0.03-0.64 % | 0.08-0.09 s |
| #43 | after k 0.7 | 8897 | 57 | 417 | 6.9-9.0 | 0-0.22 % | 0.08-0.09 s |
| #43 | after k 0.5 | 8542 | 95 | 211 | 6.0-7.6 | 0-0.04 % | 0.08-0.09 s |
| #40 | before k 1.0 | 5554 | 2374 | 993 | 2.0-18.6 | 0.18-0.92 % | 0.07 s |
| #40 | after k 1.0 | 5824 | 1288 | 493 | 4.0-10.0 | 0.42-1.43 % | 0.08-0.09 s |
| #40 | after k 0.7 | 4819 | 1323 | 58 | 3.0-7.0 | 0.11-0.69 % | 0.08-0.09 s |
| #40 | after k 0.5 | 4193 | 1841 | 19 | 3.0-5.8 | 0.01-0.30 % | 0.08-0.09 s |
Floating components 0 (two runs: 2 and 9 px). Local scale extremes stay at the armpit / sleeve-torso junction and the
chest rows; p99 drops with k (#28 2.2-4.4 at k 1.0 -> 1.3-1.8 at k 0.5).
- Fixed: sleeves no longer flare past the arm (excess down 3-10x on #28/#43), hem much straighter (worst 31.6 -> 17.8
  px at k 1.0, <= 9 px at k 0.7/0.5), no soft specks. Lower k closes the sleeve-torso slit (#40 gap 493 -> 19).
- Still wrong: the body (the avatar's own grey top) shows beside the torso from the armpit to the hem on every avatar,
  worst on the plus avatars (uncovered 14-18k px; worst crop `out/crop_fitted_worst.png`, #43 k 0.5 female plus): the
  torso side targets sit ON the body edge (no ease) and a lower k pulls them back to the garment's own narrower width,
  so uncovered rises as k falls on #28/#43. A notch remains at the armpit (#43). #40's puffed sleeve caps at k 1.0.
  Synthetic check: a long hem with three hem points still waves between them (16.5 vs 38.6 px before).
- k is NOT decided (owner picks by eye): k 1.0 follows the body but keeps the slit; k 0.5 has the cleanest sleeves and
  hem but uncovers more of a larger body.
Sheets: `out/sheet_fitted_k1_before_after.png` (left 6 columns before, right 6 after, k 1.0), `out/sheet_fitted_k.png`
(k 1.0 | 0.7 | 0.5 x male slim, male plus, female slim).

### MLS benchmark, round 7: torso side ease, underarm notch, mid-sleeve pairs (2026-11-11, NOT production)
`mls_fitted.warp(..., round7=True)` (round7=False reproduces round 6), runner `run_fitted7.py` (`out/results7.json`).
#28, #43, #40 x 6 avatars, k 1.0 and 0.7. Before = round 6 at k 1.0.
- **Ease + side floor:** armpit/chest/waist/hem x targets = torso silhouette edge at that body row (mask run through the
  axis; landmark span when merged with the arms) pushed out by 1.5 % of the body width there; k moves only their y,
  the x never comes inside edge + ease.
- **#43 armpit notch, cause:** the inner cuff target crossed the armpit target in x (garment: inner cuff outward of the
  armpit; body: inward of it, e.g. 213 vs 199 on male slim), a crossing pair that folds the underarm. Two parts to the
  fix: the armpit target is now the torso edge at the first row where the arm is separate in the mask (at the armpit
  row the arms are still merged, so the landmark span put it outward of the arm's inner edge), and an inner cuff target
  that still crosses is clamped 2 px outward of the armpit target (inner mid point recomputed). The armpit pair is
  dropped only if something still crosses: 1 of 54 runs (#28 male slim, right side).
- **Mid-sleeve pairs** `smid_out|in`: outer = arm centre line halfway between the shoulder point and the cuff centre +
  arm width x 1.1 / 2; inner = halfway along the sleeve underside (armpit -> inner cuff) on both garment and body
  (the arm's inner side is still joined to the torso at that height, a perpendicular target would land on the torso).

Means over 6 avatars:
| garment | run | uncovered | excess | gap | hem curve px | fold | runtime |
|---|---|---|---|---|---|---|---|
| #28 | round 6 k 1.0 | 6149 | 186 | 334 | 4.0-12.8 | 0-0.56 % | 0.08-0.10 s |
| #28 | round 7 k 1.0 | 6384 | 119 | 473 | 4.0-13.2 | 0-0.28 % | 0.08-0.09 s |
| #28 | round 7 k 0.7 | 5779 | 107 | 300 | 3.0-9.8 | 0-0.03 % | 0.08-0.10 s |
| #43 | round 6 k 1.0 | 9523 | 52 | 1224 | 7.5-17.8 | 0.03-0.64 % | 0.08-0.09 s |
| #43 | round 7 k 1.0 | 9492 | 2 | 1208 | 7.5-18.7 | 0.01-0.36 % | 0.09 s |
| #43 | round 7 k 0.7 | 7983 | 15 | 354 | 7.0-12.8 | 0-0.10 % | 0.09 s |
| #40 | round 6 k 1.0 | 5824 | 1288 | 493 | 4.0-10.0 | 0.42-1.43 % | 0.08-0.09 s |
| #40 | round 7 k 1.0 | 5610 | 725 | 658 | 4.0-9.8 | 0.31-0.68 % | 0.09-0.10 s |
| #40 | round 7 k 0.7 | 4613 | 1013 | 82 | 3.0-8.0 | 0.07-0.23 % | 0.09-0.10 s |
Floating 0 except one 1 px piece. Local scale extremes at the armpit / chest rows (sleeve and torso).
- Better: the #43 notch is gone (the underarm no longer folds); folds halve; #40 sleeve tops are flatter; excess down.
- **Not fixed / new:** uncovered barely moves at k 1.0. The avatar's grey top still shows at the sides from the waist
  to the hip on the plus avatars: the rigid field only has side points at the armpit, chest, waist and hem rows and
  does not widen the garment between them (worst `out/crop_fitted7_worst.png`, #43 k 1.0 female plus, 17239 px).
  The mid-sleeve pair opens a window of skin under the shoulder on the upper sleeve (gap and uncovered higher with it:
  #43 female plus gap 637 vs 337 without, uncovered 17239 vs 15194; #28 female slim 609 vs 301), while it lowers the
  fold (0.20 % vs 0.45 %). Its outer target (extrapolated arm centre line + half width) sits inside the deltoid.
- k stays the owner's choice: k 0.7 has the smaller gap (#43 354 vs 1208) and fewer folds; k 1.0 follows the body.
Sheets: `out/sheet_fitted7_k1_before_after.png` (left 6 columns round 6, right 6 round 7, k 1.0),
`out/sheet_fitted7_k.png` (k 1.0 | 0.7 x male slim, male plus, female plus).

### MLS engine in the try-on service (2026-11-11, docs/09 #98, flag `TRYON_WARP`; default `mls` since #105)
`apps/tryon_engine/mls.py` (ported from `tools/warp-benchmark/` at c3f6883; no imports from tools/). Setting
`TRYON_WARP = parts | mls` from env (default `parts`; any other value stops startup with ImproperlyConfigured),
passed through docker-compose to the backend and the Celery worker. T-shirt only; pants and the body flow unchanged.
- `mls`: the T-shirt is one rigid MLS field from its landmarks (collar_*, collar_bottom, shoulder_*, armpit_*, chest,
  waist, hem, sleeve_cuff_*). fit_mode mapping: **keep_shape -> preset A** (per-point k_map; chest pair not used when
  chest.y < armpit.y); **adapt -> the fitted-garment MLS (round 7) at k 1.0** (known gaps beside the torso on the plus
  avatars, not fixed here). Edge fix once, inner back collar cleared, head/neck and hands on top; no shoulder cap and
  no neck-gap fill (as in the benchmark).
- **Fallback to `parts`** with `quality_warnings: ["mls_fallback"]` when `landmarks_complete` is false (the task does
  not try MLS), or when a core pair (neck, shoulder, waist, hem) fails validation or the body landmarks cannot be
  used (render_tryon catches `MlsUnavailable`).
- Output unchanged: 600x1200 result image, same endpoint. `POST tryon/` adds `engine` (the engine asked for); the
  job result adds `engine` (actually used) and `quality_warnings`.
- Hem row: hip + 0.35 x (crotch - hip), at most crotch - 10 px (`TRYON_HEM_HIP_FRACTION` / `TRYON_HEM_CROTCH_MARGIN`),
  still the benchmark assumption (docs/09 "Still open").

### MLS sleeve variants, round 8 (2026-11-12, NOT production, no winner picked)
Problem (round 7, fitted / `adapt`, k 1.0): bare skin between the shoulder and the sleeve, and a wavy sleeve bottom
edge. Suspected causes: the `smid_out` target (extrapolated arm centre line + half width) lies inside the deltoid;
the cuff has only two control points. Variants are a keyword argument of `mls.tshirt_layer(..., sleeve_variant=)`
(default `"r7"`; no env var, no flag, `render_tryon` never passes it, so production is unchanged):
- **r7**: round 7 as shipped behind `TRYON_WARP=mls`.
- **A**: no `smid_out|in` pairs (round 6 sleeve).
- **B**: `smid_out` target = the arm's outer silhouette edge on its row (outermost mask run, the deltoid edge) + the
  existing `CUFF_ARM_EASE` share of the arm width measured lower down (`_arm_at`); `smid_in` unchanged. No edge found
  -> r7 target kept (noted in `rejected`).
- **C**: B + `cuff_mid` pair (garment cuff-corner midpoint -> body cuff-target midpoint), computed after
  `_validate_fitted` and `validate`; dropped when the corners are < 2 px apart, it is not strictly between cuff_out and
  cuff_in in x, or it crosses the armpit in x order.
Torso sides, hem, keep_shape preset A, pants and the parts engine untouched. No new landmarks.

Runner `tools/warp-benchmark/run_sleeve8.py` (production `tshirt_layer`, #28, #43, #40 x 6 avatars x 4 variants);
outputs `out/results8.json`, `out/table8.md`, `out/sheet_sleeve8_<id>.png` (rows = avatars, r7 | A | B | C, grey =
measured arm band), `out/crop_sleeve8_worst_<v>.png` (2x). Metrics (`mls_fitted.py`):
- `arm_band_skin_px`: figure (body mask) px not covered by the garment inside the body-target quadrilateral
  shoulder (acromion) -> cuff_out -> cuff_in -> armpit, per side; the r7 run's quad for every variant (A/B/C do not
  move those targets); background px do not count. Skin ABOVE the shoulder point (top of the shoulder near the neck,
  visible on #43 female slim/average in every variant) is outside the quad and not counted.
- `cuff_wave_px`: max deviation of the sleeve bottom edge from the straight line through its end samples, along the
  body cuff line (central 90 %). Rewards a straight cuff; a real hem may be slightly curved, so not a verdict alone.
- gap / excess (round 6 `coverage_metrics`), fold (`debug_map=True`), runtime.

| variant | arm-band skin px (sum / max) | gap px (sum) | excess px (sum) | fold (max) | cuff wave px (median / max) | runtime s (max) | dropped |
|---|---|---|---|---|---|---|---|
| r7 | 21838 / 2070 | 14328 | 4278 | 0.00688 | 14.4 / 27.4 | 0.07 | - |
| A | 13687 / 1518 | 11773 | 7930 | 0.00890 | 14.1 / 28.9 | 0.07 | - |
| B | 16312 / 1555 | 13778 | 4623 | 0.00676 | 12.9 / 28.7 | 0.07 | - |
| C | 11113 / 1154 | 8831 | 4284 | 0.00660 | 10.2 / 27.0 | 0.08 | - |

Per run: `out/table8.md`. Observations (not a decision), counted over the 18 runs: every variant has less
arm-band skin than r7 on every run; lowest skin: C 14, A 4 (all four on #40: male slim, female slim/average/plus).
Lowest gap: C 11, A 7. A has 1.85x the r7 excess in total (sleeves pushed past the arm, mostly #40); excess is
lowest with r7 on 13 runs. Waviness: C lowest on 9 runs but worse than r7 on 6 (#28 male average/plus, #43 male
slim, female slim/average/plus); every variant still shows a jagged cuff edge on the sheets. Regression: `tests_mls.MlsR7RegressionTests` checks that the
default (r7) stays pixel-identical to the layer exported before this change (#28, #43, #40 x 6 avatars; fixture
`backend/apps/tryon_engine/testdata/mls_r7/`, gitignored because it holds the avatar photos; the test skips without
it; export with `tools/warp-benchmark/export_r7_regression.py` on the pre-change code only).

### MLS side coverage floor, round 10 (2026-11-12, NOT production, no winner picked)
Problem: on plus avatars the garment is narrower than the torso and the avatar's grey top shows in strips from the
armpit to the hem (keep_shape k 0.3 pulls the side targets back to the garment's own width; adapt has side points only
at the armpit, chest, waist and hem rows). Keyword `mls.tshirt_layer(..., side_floor=False)` (default off; no env var,
no flag; `render_tryon` never passes it, test `SideFloorTests.test_render_tryon_does_not_pass_it`).
- **Floor** at body row y = torso silhouette edge -/+ `SIDE_EASE` (1.5 %, round 7) x the torso width
  (`_torso_floor`; edge = the mask run through the axis, or the landmark span `prod.body_span` when the run is > 1.3x
  the span, i.e. an arm touches the torso).
- **keep_shape:** the x targets of armpit, chest, waist and hem are clamped to the floor at their target row; k still
  sets y; preset A values unchanged.
- **Both modes, two stages:** solve 1 with the pairs above (keep_shape: already clamped). Garment points at 1/3 and 2/3
  of the way from max(armpit, chest) to the hem row, plus the body hip row's fraction, on the garment's measured alpha
  edge (run through the garment centre; landmark span when the run is > 1.3x it, a sleeve joined to the torso). Where
  solve 1 puts each point (nearest body px, at most 3 garment px off, else dropped) gives the new pair
  `side_a|side_b|side_hip` + `_l|_r` with x = max(landing, floor) (left: min). Solve 2 with them. New pairs that break
  the vertical order of the side pairs (garment vs body, > 1 px apart) or left < right are dropped
  (`_validate_side_floor`). Shoulder, sleeve, neck pairs, pants and the parts engine untouched. No new landmarks.

Runner `tools/warp-benchmark/run_sidefloor10.py`: production `tshirt_layer`, #28, #43, #40 (fitted) and #44, #45
(oversized) x 6 avatars x {adapt k 1.0, keep_shape A} x floor {off, on} = 120 runs. Outputs `out/results10.json`,
`out/table10.md` (every run), `out/sheet_sidefloor_<id>.png` (rows = avatars; adapt off | on | keep_shape off | on;
armpit-to-hem crop, grey dots = the floor), `out/crop_sidefloor_worst_<mode>.png` (2x, off | on).
New metric `side_strip_px` (`mls_fitted.py`): figure px not covered by the garment within 3 % of the figure height
inward of the torso silhouette edge (same edge source as the floor), from the body armpit row to the run's hem target
row (keep_shape hems end above the body hem rule by design: counting down to the body hem row measured garment
length, not side coverage).

| garment | mode | floor | side strip px | uncovered px | excess px | fold | print dist | hem curve px (max) | changed px (max %) | runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| #28 | adapt | off / on | 16863 / 11043 | 38305 / 32808 | 720 / 760 | 0.0028 / 0.0026 | - | 13.2 / 12.2 | 9424 (4.01 %) | 0.07 / 0.12 |
| #28 | keep_shape | off / on | 26746 / 6984 | 44586 / 26148 | 2879 / 3277 | 0 / 0 | - | 9.0 / 10.6 | 27927 (12.99 %) | 0.06 / 0.11 |
| #43 | adapt | off / on | 21030 / 12790 | 56952 / 49255 | 14 / 40 | 0.0036 / 0.0041 | - | 18.7 / 18.8 | 13004 (4.41 %) | 0.07 / 0.13 |
| #43 | keep_shape | off / on | 24152 / 4379 | 50543 / 32820 | 2035 / 2256 | 0 / 0.0001 | - | 11.0 / 13.0 | 27426 (13.59 %) | 0.06 / 0.11 |
| #40 | adapt | off / on | 6025 / 4336 | 34465 / 32626 | 3544 / 4719 | 0.0069 / 0.0072 | - | 10.0 / 7.8 | 7457 (2.39 %) | 0.07 / 0.13 |
| #40 | keep_shape | off / on | 5902 / 1085 | 19781 / 14909 | 20381 / 21331 | 0.0003 / 0.0004 | - | 13.6 / 11.6 | 10258 (6.14 %) | 0.06 / 0.12 |
| #44 (oversized) | adapt | off / on | 8210 / 6416 | 36675 / 35644 | 15608 / 17465 | 0.0182 / 0.0186 | 0.132 / 0.147 | 25.3 / 25.0 | 12190 (3.38 %) | 0.07 / 0.13 |
| #44 (oversized) | keep_shape | off / on | 2780 / 3356 | 22042 / 24379 | 56167 / 56087 | 0 / 0 | 0.029 / 0.028 | 19.5 / 20.5 | 6654 (2.1 %) | 0.06 / 0.10 |
| #45 (oversized) | adapt | off / on | 8441 / 6109 | 31781 / 30137 | 11513 / 12851 | 0.0155 / 0.0166 | - | 17.8 / 17.8 | 9977 (2.78 %) | 0.08 / 0.14 |
| #45 (oversized) | keep_shape | off / on | 4058 / 1395 | 16532 / 15319 | 33210 / 34031 | 0.0007 / 0.0030 | - | 16.0 / 16.0 | 9417 (4.59 %) | 0.07 / 0.12 |

Sums over the 6 avatars (fold, print distortion, hem curve, runtime: max). Observations (not a decision):
- Fitted garments: side strip and uncovered drop in both modes, most in keep_shape (#28 -74 %, #43 -82 %, #40 -82 %);
  the grey strip is mostly gone on the plus avatars; what is left sits just under the armpit (the floor there follows
  the arm/torso junction).
- **Oversized: on/off is NOT negligible everywhere.** #44 / #45 keep_shape: on the 7 runs where the floor moved no
  target at all (#44 all but female plus, #45 male slim/average), 564-1132 alpha px still change (on 5 of the 7 mostly
  removed: the garment gets slightly narrower): a pair that
  "confirms" the first solve is exact only at its own point; it still changes the rigid fits around it. #44
  keep_shape gets slightly worse (side strip 2780 -> 3356, uncovered +2337). Where the floor did move targets
  (female plus on #44 / #45, female slim on #45: one target 38.6 px) the change is a real fix (#45 female plus side
  strip 3584 -> 768). #45 keep_shape fold rises 0.0007 -> 0.0030. Not tried: adding a new pair only when the floor
  actually moves its target (would leave oversized garments that need no floor pixel-identical).
- The visible garment edge lands about 3-4 px inside a floored target (outer-contour halo fix + alpha boundary), so the
  1.5 % ease is mostly used up.
- Runtime: two solves, max 0.15 s.
Regression: `tests_mls.MlsSideFloorOffRegressionTests`, default off pixel-identical to the layers exported before the
change (#28, #43, #40, #44, #45 x 6 avatars x adapt + keep_shape; gitignored fixture `testdata/mls_r10/`, export
`tools/warp-benchmark/export_r10_regression.py` on pre-change code only). 282 backend tests pass.
**Update 2026-11-12 (owner: oversized path restored):** (1) a new side pair is added only where the floor moves its
target (the garment already reaching the floor adds no pair; the second solve runs only when a pair was added);
(2) **side_floor is disabled for keep_shape for now** (`tshirt_layer` ignores it). Default output: #44 / #45 x 6
avatars x adapt + keep_shape = 0 px from the pre-round-10 export (24 renders, also 0 px against the committed HEAD
`mls.py`); keep_shape with side_floor=True = 0 px (12). **Open:** adapt with side_floor=True still changes #44 / #45
on 8 of 12 renders (the floor really pushes there: #44 avatars 1/3/4/6, #45 avatars 3-6, mostly the left side). The
round 10 table above was measured before this update and is stale (`run_sidefloor10.py` not re-run).

### MLS sleeve variants, round 8b: re-marked landmarks + shoulder-top skin (2026-11-12, NOT production, no winner)
Round 8 re-measured after the owner re-marked landmarks. Export `tools/warp-benchmark/export_sleeve8b.py` ->
`data/sleeve8b/` (gitignored; the regression fixtures in `testdata/` are untouched); runner `run_sleeve8b.py` reads the
export, production `tshirt_layer`, adapt k 1.0, side_floor off, r7 | A | B | C, 72 runs. Outputs
`out/results8b.json`, `out/table8b.md` (every run), `out/sheet_sleeve8b_<id>.png` (grey = arm band, blue =
shoulder-top band), `out/crop_sleeve8b_worst_<v>.png`. Round 8 files (`results8.json`, `table8.md`, `sheet_sleeve8_*`)
kept, stale.
Landmarks that differ from the round 8 snapshot: avatar 2 (chest), avatar 3 (hip, crotch), #28 chest, #40 chest
(now y 343, ABOVE its armpit 355: the #40 chest pairs are dropped on every avatar, as #28's). Avatars 1, 4, 5, 6 and
#43 are unchanged.
New metric `shoulder_top_skin_px` (`mls_fitted.py`, owner 2026-11-12): figure px not covered by the garment in the
band from the body neck edge to the acromion (the run's shoulder target), from the NECK landmark row down to the
shoulder line + 0.08 x shoulder width, arm-band quadrilateral excluded; r7 boxes for every variant; left and right
reported separately.

| variant | arm-band skin px (sum / max) | shoulder-top skin px (sum L / R, max) | gap px | excess px | fold (max) | cuff wave px (median / max) | runtime s |
|---|---|---|---|---|---|---|---|
| r7 | 21920 / 2070 | 3519 / 4233, 898 | 14412 | 3741 | 0.0066 | 14.4 / 25.9 | 0.07 |
| A | 12936 / 1513 | 3413 / 4111, 828 | 10971 | 6703 | 0.0109 | 11.7 / 27.4 | 0.07 |
| B | 16141 / 1524 | 3464 / 4153, 871 | 13771 | 4204 | 0.0068 | 12.5 / 27.4 | 0.07 |
| C | 10850 / 1111 | 3518 / 4213, 896 | 8457 | 3976 | 0.0071 | 9.6 / 29.7 | 0.08 |

Observations over the 18 runs (not a decision): arm-band skin lower than r7 for A, B and C on every run; lowest: C 12,
A 6. Shoulder-top skin barely moves between variants (at most 91 px apart on a run; the variants only touch the
sleeve), so none of them addresses it; it is larger on the right on 12 of 18 runs and largest on #43 (female
slim/average, male average: 780-900 px). Gap lowest: A 9, C 9. Excess lowest with r7 on 14 runs; A has 1.8x the r7
excess. Cuff wave: C lowest on 9 runs but worse than r7 on 7. Arm-band numbers changed vs round 8 on 35 of 72 runs
(#40 all avatars, #28 male plus, #43 male average/plus).

### V-neck opening: neckline variants (2026-11-12, NOT production, no winner picked)
Problem: on #40 (V neck, ghost-mannequin photo) the inside of the V shows the garment's inner back; the r7 back-collar
clearing runs only for crew-sized rims that are >= 10 % darker inside, so V necks are never cleared. Keywords
`mls.tshirt_layer(..., neckline_variant="r7" | "clear" | "clear_skin", source="body", base=None)` (default r7; no env
var or flag; `render_tryon` passes none of them, tested). Owner decisions 2026-11-12:
- **clear:** r7 back-collar clearing kept, union with the new opening: between the collar line (neck_l -> neck_r body
  targets) and the sides (V: triangle through neck_l -> neck_c -> neck_r when the garment's collar depth / width >=
  `NECKLINE_V_RATIO` 0.45; else the parabola through the same three targets), the sides inset by `NECKLINE_INSET` 6 % of
  the collar width (the collar landmarks sit on the band's outer edge on #40), alpha 0 inside, ~1.5 px ramp
  (`NECKLINE_AA`). Neck pairs missing or out of order -> nothing (r7). Alpha only; RGB untouched.
- **clear_skin:** clear + the avatar's own non-skin pixels inside the opening (`warp.skin_like` against the neck-centre
  median skin colour, as the neck-gap fill samples it) painted in that colour, feathered (`NECK_GAP_FEATHER`), returned
  as `info["neck_fill"]` (BGRA overlay, composited under the head/neck overlay). `source != "avatar"` -> exactly clear.
Depth / width: #40 0.819 (V; 0.686 before the owner re-marked its collar on 2026-11-12), #28 0.188, #43 0.188 (curve).
Runner `tools/warp-benchmark/run_neck.py` (adapt k 1.0, 6 avatars; re-run 2026-11-12 on `data/neck/`, the DB after
#40's collar was re-marked: collar y 21 -> 10, x 247/527 -> 241/529, collar_bottom y 213 -> 246; #28, #43 and the
avatars unchanged, their rows identical; the first run is kept in `out/neck_before_40/`): `out/results_neck.json`,
`out/table_neck.md`, `out/sheet_neck_<id>.png` (r7 | clear | clear_skin, 3x; thin grey = the un-inset opening outline,
drawn by the runner), `out/crop_neck_worst_<v>.png`.

| garment | shape | variant | fabric in opening px (sum, all = visible) | changed vs r7 px | changed outside neck zone px | skin fill px | runtime s (max) |
|---|---|---|---|---|---|---|---|
| #40 | V | r7 / clear / clear_skin | 28240 / 0 / 0 | 0 / 29085 / 29314 | 0 / 0 / 0 | 0 / 0 / 11581 | 0.08 / 0.08 / 0.13 |
| #28 | curve | r7 / clear / clear_skin | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0 / 0 / 0 | 0.08 / 0.09 / 0.09 |
| #43 | curve | r7 / clear / clear_skin | 1971 / 0 / 0 | 0 / 2285 / 2285 | 0 / 0 / 0 | 0 / 0 / 0 | 0.09 / 0.09 / 0.10 |

Observations (not a decision):
- #40: clear removes all fabric in the opening (the label and inner back gone, the rib band kept); the avatar's own grey
  tank then shows in the V on 4 of 6 avatars (male slim/average/plus, female average). clear_skin covers it with ONE flat
  colour (no shading or texture): a large flat triangle on male average / female average / male plus; on male slim the
  colour is visibly darker than the neck.
- #28 (black crew): 0 px difference: the r7 back-collar clearing runs on #28 (inside darker) and already covers the
  whole inset opening, so the union equals r7.
- #43 (white crew): the r7 clearing does NOT run (the inside is not 10 % darker), so r7 leaves 254-492 px of inner back
  per avatar; clear removes them. Its collar_bottom sits on the band's INNER edge, so the inset leaves a visible strip of
  inner fabric above the front band: 6-8 px thick at the centre column, 553-839 px per avatar, all of it visible.
- Default (r7) stays 0 px against the r7 and round 10 fixtures, incl. #44 / #45 (24 renders); 292 backend tests pass.
**neck_clip (2026-11-12, benchmark, keyword `tshirt_layer(neck_clip=False)`):** in the box rows neck-zone top .. body
shoulder row x columns between the shoulder (acromion) targets, the finished layer's alpha is clipped to the figure mask
dilated by `NECK_CLIP_DILATE` 2 px (~0.7 px soft edge; never lowered over the figure itself, alpha only). #40 (collar
y 31, x 210/557), clear, 6 avatars: garment px over the background beyond the 2 px ring in the box 151-844 -> 0; nothing
changes outside the box. Collar band fragments that sit over the avatar's own neck/shoulder skin (top corners, cut off
by the opening's collar line) are NOT removed by the clip.
**Hole mask, step 1 (2026-11-12, benchmark):** `neckline_variant="hole" | "hole_skin"`: the neckline interior as a mask
in garment px, warped with the garment's own field (`cv2.remap` with mx, my), cleared in union with the r7 back collar.
(a) GrabCut restricted to a `NECK_HOLE_BELT` 15 px belt around the landmark polygon (`neckline_hole`): **failed the
owner's check on #40**: the hole eats the rib band in the lower V and at the V tip, with stepped edges (overlays
`out/overlay_hole_40_garment.png`, `out/overlay_hole_40.png`); on #28 it cannot run (the crew polygon, ~16 px deep, is
thinner than the belt). Per the owner's rule the fallback is (b): an owner-drawn polygon, keyword `neck_hole_polygon`
(garment px), benchmark file `tools/warp-benchmark/data/neck_hole/<id>.json` `{"polygon": [[x, y], ...]}` read by
`run_neck_hole.py`; a zero-area polygon = no hole (r7). No polygon files exist yet.
**Hole mask (b), owner polygon (2026-11-12):** `data/neck_hole/40.json` (29 points, drawn with
`tools/warp-benchmark/pick_neck_hole.html` along the band's inner edge; top edge along the back band's lower edge).
#40 (collar y 30, x 208/557, collar_bottom 386, 247), 6 avatars: fabric left in the warped hole 0-5 px (edge rounding),
band px removed 0, changes outside the neck zone 0, 0.07-0.08 s; the landmark V `clear` leaves 847-1582 px inside the
same hole. Seen on the overlays: the V band edge is clean and the V tip is kept; the BACK neck band (excluded by the
polygon) now stays as a horizontal strip across the avatar's neck base on all 6 avatars (most visible on male plus,
female plus); neck_clip does not remove it (it lies over the figure). The avatar's grey tank still shows in the V.
**Owner polygon v2 (2026-11-12):** `data/neck_hole/40-2.json` (19 points; top edge at the garment's top, y 13, so the
back band is part of the hole), run with `NECK_HOLE_NAME={gid}-2.json`. 6 avatars: fabric left in the hole 1-4 px, band
px removed 0, changes outside the neck zone 0, 0.07-0.08 s. On the overlays the back-band strip across the neck is gone,
the V band is clean on both sides and at the tip, and no band fragments float at the top corners (the landmark `clear`
still shows them). The avatar's grey tank still shows in the V (male slim/average/plus, female slim/average).
**Decision (owner, 2026-11-12, docs/09 #99):** the avatars are re-shot in one low round-neck tank; `clear_skin` /
`hole_skin` are not used; the V-neck direction is `hole` + `neck_clip` (still benchmark only).

### Neckline hole for every shape + collar floor (2026-11-13, docs/09 #100-101)
Polygons (garment px of the cleaned PNG, `tools/warp-benchmark/data/neck_hole/<id>.json`): #28 (crew, black) and #47
(square neck, new garment) were drawn by the owner on the ORIGINAL photos (`40-4.json`, `40-3.json`) and moved to the
cleaned image by template matching (scale 1, offset #28 (57, 22), #47 (143, 267)). Runner `run_neck_hole.py`: with a
polygon the `clear` column is dropped (r7 | hole | hole+clip); `NECK_COLLAR_FLOOR` (default 1). Out:
`out/overlay_hole_<id>.png`, `out/table_neck_hole_floor.md`; before the floor `out/neck_hole_no_floor/`, with the
clear column `out/neck_hole_with_clear/`.

| garment | shape | hole: fabric left px | hole: band px removed | hole+clip: changed outside neck zone px | collar raised px |
|---|---|---|---|---|---|
| #47 | square | 3-6 | 0 | 14-407 | 1.5-10.7 |
| #28 | crew | 0 | 0-2 | 859-2043 | 0.3-9.8 |
| #40 | V (polygon v1) | 0-4 | 0 | 111-871 | 0 |

- The hole is shape-agnostic: the polygon is filled in garment px and warped with the garment's own field; the square
  corners stay sharp, the label and the inner back are gone.
- `clear` (landmark triangle/curve) on #47 guesses a V and leaves 7618-12379 px inside the square opening.
- **Collar floor:** the collar targets are placed by the shoulder alignment only (`control_points`). #47's collar sits
  only 32 garment px above its shoulder points (x 0.46-0.57 = ~15 px on the canvas), the body's contour is higher, so
  the collar corners landed 5-9 px BELOW the contour (#40: 9-17 px above). Now raised onto the contour; the garment's
  top corners reach the shoulder, the tank strap above them is covered.
- `neck_clip` removes the crew T-shirt's shoulder overhang (wavy shoulder line, #28); not used (#101).
- Seen, not fixed: the square opening is wide and deep, the avatar's grey tank shows as a large block (accepted,
  #99); on female slim / average the opening's lower edge reaches mid-chest.

### Neckline hole in the product (2026-11-13, docs/09 #102)
`warp.render_tryon` -> `_neck_hole_kwargs` -> `mls.tshirt_layer(neckline_variant="hole", neck_hole_polygon=...)` when
`TRYON_WARP=mls`, `TRYON_NECK_HOLE=1` and `landmark_checks.neck_hole_problem` passes (adapt and keep_shape since
2026-11-13, docs/09 #103; keep_shape was excluded at first) (same rules as
PATCH, alpha from the garment image). Otherwise the call is exactly as before (tested: no keyword passed). **Works only
with `TRYON_WARP=mls`; the default `parts` engine ignores the polygon.** Never `neck_clip` (#101). Regression fixture
`backend/apps/tryon_engine/testdata/tryon_neck/` (gitignored, `export_neck_hole_regression.py`, exported before the
wiring): 108 renders (6 garments x 6 avatars x mls adapt / mls keep_shape / parts), all 0 px without a polygon, with
the flag off, for keep_shape and for parts. Manual check `tools/warp-benchmark/run_tryon_neck.py` ->
`out/tryon_neck_<id>.png` (before | after, 3x neck crop), `out/tryon_neck.md`:

| garment | changed px after vs before | fabric left in the hole px | runtime s |
|---|---|---|---|
| #40 (V, `40-2.json`) | 6733-10523 | 1-4 | 0.11-0.12 |
| #28 (crew) | 6-91 | 0 | 0.11-0.12 |
| #43 (crew, no polygon) | 0 | - | 0.10-0.12 |
| #47 (square) | 12063-18947 | 3-6 | 0.11-0.12 |

### Shoulder line fit, round 9 (2026-11-13, NOT production, no winner picked)
Problem: on adapt T-shirts skin shows on the shoulder top between the neck and the shoulder seam (round 8b
`shoulder_top_skin_px` 3518 / 4213 L / R); only two pairs (collar edge, shoulder seam) set the slope between them.
Keyword `mls.tshirt_layer(..., shoulder_variant="off" | "line")` (default "off", pixel-identical; `render_tryon` never
passes it, tested; a no-op in keep_shape, tested against "off" with the same other keywords on #44 / #45 x 6 avatars
x sleeve C / r7, 0 px). "line", per side (`mls.shoulder_line`): garment = the top alpha edge (alpha > 128) in the
column at 25 / 50 / 75 % of collar edge -> shoulder seam; body = in the column at the same fraction of neck edge
(neck.left_x / right_x) -> acromion, the first background -> figure step under the neck row (the collar_floor rule:
head and hair above the neck row are not taken), target moved UP by `SHOULDER_LINE_EASE` = 2 px; 3 pairs
`sline25|50|75_l|r`, weight 1.0 (the shoulder pair's). A side is skipped and reported when a collar / neck point is
missing or a sample has no edge; columns that are figure at the neck row (head / hair) and near-vertical samples
(|dy/dx| > 2 between neighbour columns) are recorded, nothing changed. Base: sleeve variant C, collar_floor on (default),
side_floor off, neckline r7.

Data: the round 8b exporter with `EXPORT_ROOT=.../data/shoulder9` (current DB). Runner `run_shoulder9.py`: #28, #43, #40
x 6 avatars, adapt (#28 is keep_shape in the DB now; the runner forces adapt like round 8b). Both variants are measured
in the C run's bands. `above` = garment px OUTSIDE the figure in the shoulder-top band (fabric sticking up). `res` = max
distance between a line pair's body target and where its garment point actually lands (forward search in the inverse
map), measured in both variants for the same pairs. Out: `out/table_shoulder9.md`, `out/results_shoulder9.json`,
`out/sheet_shoulder9_<id>.png` (C | C + line, 3x; blue = shoulder-top band, green = body target, magenta = where the
garment point landed), `out/crop_shoulder9_worst.png`, `out/crop_shoulder9_neck_40.png`.

| garment | variant | shoulder-top skin L / R | above shoulder L / R | arm-band skin L / R | gap | excess | fold (max) | line residual px (max L / R) |
|---|---|---|---|---|---|---|---|---|
| #28 | C | 384 / 376 | 4144 / 4252 | 459 / 570 | 2423 | 2144 | 0.00309 | 15.0 / 12.4 |
| #28 | C + line | 1076 / 721 | 725 / 955 | 505 / 609 | 2399 | 217 | 0.00308 | 2.2 / 2.2 |
| #43 | C | 967 / 1054 | 749 / 625 | 2355 / 2643 | 3501 | 39 | 0.00343 | 16.8 / 15.5 |
| #43 | C + line | 1562 / 1333 | 166 / 124 | 2491 / 2717 | 3474 | 34 | 0.00337 | 10.8 / 9.5 |
| #40 | C | 1278 / 1573 | 2042 / 1797 | 2575 / 2390 | 2105 | 3168 | 0.00727 | 31.3 / 31.6 |
| #40 | C + line | 1365 / 1415 | 1039 / 975 | 2572 / 2386 | 2086 | 3055 | 0.00920 | 23.5 / 24.5 |
| all | C | 2629 / 3003 | 6935 / 6674 | 5389 / 5603 | 8029 | 5351 | 0.00727 | 31.3 / 31.6 |
| all | C + line | 4003 / 3469 | 1930 / 2054 | 5568 / 5712 | 7959 | 3306 | 0.00920 | 23.5 / 24.5 |

Runtime 0.087 s max in both. Sampling notes: none (no skipped side, no head / hair column, no near-vertical sample).

Observations (not a decision):
- The reference already differs from round 8b (2629 / 3003 vs 3518 / 4213): collar_floor is on by default now, base C.
- "line" does what it aims at geometrically: the garment's top edge follows the body's shoulder edge (residuals down,
  e.g. #28 15.0 -> 2.2 px), fabric above the shoulder drops 6935 / 6674 -> 1930 / 2054 px, excess on #28 2144 -> 217.
- But **shoulder-top skin goes UP** (2629 / 3003 -> 4003 / 3469): with the edge on the contour a 1-3 px skin sliver
  stays along the whole shoulder line (seen on the sheets). Likely cause, NOT verified: the sampled garment edge is
  alpha > 128 but the layer then drops alpha < 230 (HARD_EDGE), so the visible edge may sit ~1-2 px under the target
  and the 2 px ease is not enough. In C the fabric stood ABOVE the shoulder and covered that strip. Worse than C on at least one metric in 18 / 18 runs (all: shoulder-top skin on
  every #28 / #43 run; #40 mostly fold, 0.00727 -> 0.00920 max, and small arm-band / gap / excess increases).
- #40 neck crops: collar_floor raises nothing on #40 (0 px), so it does not fight the 25 % pair there; neck_l / neck_r
  residuals stay ~2 px except m-average right 2.4 -> 6.7. The 25 % pair pulls the fabric next to the collar corner down
  to the shoulder while the neck pair stays up: a visible kink in the V band near the collar corner (m-plus, f-plus).
  On #28 / #43 (collar_floor raises 0.3-9.8 px) the neck residuals do not change (+-1 px).
- Not tried (the owner's call): a larger ease, measuring the garment edge at the HARD_EDGE alpha, dropping the 25 % pair.

**Re-run with the production neckline (owner 2026-11-13).** The table above used the r7 neckline for every garment:
the runner calls `tshirt_layer` directly and passed no neckline keywords, so #40's stored polygon (13 points) was not
applied and the label / inner back stayed in the crops. Now a garment with `neck_hole.polygon` gets
`neckline_variant="hole"` + the polygon in BOTH variants (as `render_tryon` does; no neck_clip; `NECK_HOLE=0` = the
first run). #28 and #43 have no polygon in the DB: unchanged. The warped hole (union of both variants) is taken out of
the shoulder-top band: without that the intended opening counted as skin (#40 sum 2629 -> 8631 L). The r7-neck run is
kept in `out/shoulder9_r7neck/`.

| #40 | shoulder-top skin L / R | above shoulder L / R | arm-band skin L / R | gap | excess | fold (max) |
|---|---|---|---|---|---|---|
| r7 neck, C | 1278 / 1573 | 2042 / 1797 | 2575 / 2390 | 2105 | 3168 | 0.00727 |
| r7 neck, C + line | 1365 / 1415 | 1039 / 975 | 2572 / 2386 | 2086 | 3055 | 0.00920 |
| hole, C | 745 / 953 | 1655 / 1446 | 2575 / 2390 | 2105 | 3057 | 0.00794 |
| hole, C + line | 1182 / 1211 | 547 / 516 | 2572 / 2386 | 2086 | 2966 | 0.00988 |
| all, hole, C | 2096 / 2383 | 6548 / 6323 | 5389 / 5603 | 8029 | 5240 | 0.00794 |
| all, hole, C + line | 3820 / 3265 | 1438 / 1595 | 5568 / 5712 | 7959 | 3217 | 0.00988 |

With the hole, "line" is worse than C on #40's shoulder-top skin too (it was about even with the r7 neck); still 18 / 18
runs worse on at least one metric. `out/crop_shoulder9_neck_40.png`: the opening is clean (label and inner back gone)
in both variants; with "line" the V band still kinks next to the collar corner (m-plus, f-plus).

**Without the 25 % pair (owner 2026-11-13).** Third variant `C+line50/75` = "line" with `shoulder_fractions=(0.5, 0.75)`
(new benchmark keyword on `tshirt_layer`, default 25 / 50 / 75 %, tested; ignored when the variant is off). Same run as
above (production neckline on #40, hole union of all three variants out of the band; that is why C moved a few px).
Residuals are measured on the 25 / 50 / 75 % points in every variant. The two-variant run is kept in
`out/shoulder9_hole_2var/`.

| garment | variant | shoulder-top skin L / R | above shoulder L / R | arm-band skin L / R | gap | excess | fold (max) | neck residual (max) |
|---|---|---|---|---|---|---|---|---|
| #28 | C | 384 / 376 | 4144 / 4252 | 459 / 570 | 2423 | 2144 | 0.00309 | 2.8 |
| #28 | C + line | 1076 / 721 | 725 / 955 | 505 / 609 | 2399 | 217 | 0.00308 | 2.8 |
| #28 | C + line 50/75 | 889 / 665 | 1516 / 1793 | 497 / 596 | 2401 | 651 | 0.00309 | 2.8 |
| #43 | C | 967 / 1054 | 749 / 625 | 2355 / 2643 | 3501 | 39 | 0.00343 | 2.7 |
| #43 | C + line | 1562 / 1333 | 166 / 124 | 2491 / 2717 | 3474 | 34 | 0.00337 | 2.5 |
| #43 | C + line 50/75 | 1459 / 1263 | 215 / 194 | 2460 / 2694 | 3460 | 34 | 0.00342 | 2.8 |
| #40 | C | 737 / 947 | 1655 / 1446 | 2575 / 2390 | 2105 | 3057 | 0.00794 | 2.4 |
| #40 | C + line | 1181 / 1210 | 538 / 506 | 2572 / 2386 | 2086 | 2966 | 0.00988 | 6.7 |
| #40 | C + line 50/75 | 1173 / 1208 | 520 / 472 | 2569 / 2384 | 2088 | 2934 | 0.00808 | 2.4 |
| all | C | 2088 / 2377 | 6548 / 6323 | 5389 / 5603 | 8029 | 5240 | 0.00794 | |
| all | C + line | 3819 / 3264 | 1429 / 1585 | 5568 / 5712 | 7959 | 3217 | 0.00988 | |
| all | C + line 50/75 | 3521 / 3136 | 2251 / 2459 | 5526 / 5674 | 7949 | 3619 | 0.00808 | |

Observations (not a decision):
- Dropping the 25 % pair removes the V-band kink next to the collar corner on #40 (`crop_shoulder9_neck_40.png`,
  third column) and its side effects: fold max 0.00988 -> 0.00808 (C 0.00794), neck residual max 6.7 -> 2.4 px.
- Shoulder-top skin is a little lower than with the 25 % pair but still higher than C on every garment (all
  3521 / 3136 vs C 2088 / 2377); fabric above the shoulder stays far below C (2251 / 2459 vs 6548 / 6323).
- Still worse than C on at least one metric in 18 / 18 runs (both line variants).

**Round 9b: garment edge at the HARD_EDGE alpha (2026-11-13, NOT production, no winner).** Same data / setup (production
neckline on #40). New benchmark keywords on `tshirt_layer` (ignored when the variant is off, tested):
`shoulder_edge_alpha` (default 128; the garment edge = first row with alpha > it) and `shoulder_ease` (default 2 px).
Variants, all full line 25 / 50 / 75 %: `line_hard2` (edge alpha > HARD_EDGE - 1 = 228, i.e. the edge the fitted layer
keeps, ease 2), `line_hard4` (the same, ease 4). shoulder_top_skin is split: **edge skin** = uncovered figure px within
4 px below the body's top edge (first background -> figure step under the neck row, per column: the thin line);
**inner skin** = the rest of the band. Residuals: each line variant on its own pairs. Runner `run_shoulder9b.py` ->
`out/table_shoulder9b.md`, `out/results_shoulder9b.json`, `out/sheet_shoulder9b_<id>.png` (C | C+line | line_hard2 |
line_hard4; #40 also shows the competing pairs' targets in orange with their names).

| | variant | edge skin L / R | inner skin L / R | above shoulder L / R | arm-band skin L / R | gap | excess | fold (max) | line residual max L / R |
|---|---|---|---|---|---|---|---|---|---|
| all | C | 1168 / 1063 | 849 / 1249 | 6548 / 6323 | 5389 / 5603 | 8029 | 5240 | 0.00794 | 31.3 / 31.6 |
| all | C+line | 2901 / 1967 | 840 / 1227 | 1438 / 1595 | 5568 / 5712 | 7959 | 3217 | 0.00988 | 23.5 / 24.5 |
| all | line_hard2 | 2131 / 1310 | 829 / 1219 | 1664 / 1898 | 5567 / 5713 | 7974 | 3240 | 0.01015 | 22.8 / 23.8 |
| all | line_hard4 | 1035 / 748 | 820 / 1211 | 2262 / 3088 | 5551 / 5717 | 7995 | 3295 | 0.00999 | 23.1 / 24.0 |
| #28 | C / C+line / hard2 / hard4 | 158/106, 850/451, 503/242, 189/107 | 226 / 270 (all) | 4144/4252, 725/955, 861/1126, 1203/1687 | | | 2144, 217, 235, 235 | | |
| #43 | C / C+line / hard2 / hard4 | 643/566, 1251/867, 978/590, 489/341 | 324/488 .. 295/450 | 749/625, 166/124, 192/171, 323/529 | | | | | |
| #40 | C / C+line / hard2 / hard4 | 367/391, 800/649, 650/478, 357/300 | 299/491 (all) | 1655/1446, 547/516, 611/601, 736/872 | | | | 0.00794 .. 0.01015 | |

Observations (not a decision):
- The skin increase of round 9 is the thin edge line: inner skin is the same in every variant (+-30 px); only edge
  skin moves. Measuring the garment edge at the HARD_EDGE alpha shrinks it, ease 4 removes it: **line_hard4 has less
  edge skin than C** (1035 / 748 vs 1168 / 1063 summed) and still 2.0 / 2.9x less fabric above the shoulder than C
  (2262 / 3088 vs 6548 / 6323).
- line_hard4 is still worse than C on at least one metric in 18 / 18 runs: arm-band skin (L 15, R 13 runs, +0.5-3 %),
  fold (13 runs, max 0.00794 -> 0.00999, mostly #40), edge skin L (11 runs, small per run although the sum drops), gap
  (7), above (3 / 4: #43 left / right), excess (4).
- **#40 residual 15-24 px, what competes (not fixed):** collar_floor raises nothing on #40 (0 px), so it is not the
  cause. The line pairs fight `neck_l` / `neck_r` (weight 5) and `shoulder_l` / `shoulder_r` (weight 1): per line pair
  the furthest-off stretch |dp| / (s |dq|) is 0.45-0.71 against neck (compressed) and 1.36-1.70 against shoulder
  (stretched); on m-plus the 75 % pairs also pull against `smid_in` (x0.63-0.68). Cause, from the pair positions (C+line,
  m-slim, left): garment `sline25_l` q (210, 32) is OUTSIDE `neck_l` q (240, 12), but its body target p (246, 231) is
  INSIDE neck_l's target (237.8, 225): #40's wide V collar lands outside the body's neck edge, while the line samples
  start AT the neck edge, so the near-neck line pairs cross the neck pairs; the heavier neck pair wins. #28 / #43 (crew)
  residuals: 2.2 px (#28), 9.5-11.7 (#43).
- Re-run without the neck hole (owner 2026-11-13, `NECK_HOLE=0`, r7 neckline on #40; the files in `out/` are this run,
  the hole run is kept in `out/shoulder9b_hole/`): all C 1348 / 1258 edge, 1281 / 1745 inner, 6935 / 6674 above;
  line_hard4 1077 / 793, 938 / 1353, 2894 / 3638; same picture (line_hard4 edge skin below C).
- Final sheets (owner 2026-11-13): `CLEAN=1 NECK_HOLE=1` = as the user sees the result (production neckline: #40's
  hole cut; no bands, dots or pair names). `out/` holds this run (its table = the hole run); the no-hole run with
  overlays is in `out/shoulder9b_nohole/`, the hole run with overlays in `out/shoulder9b_hole/`.
- Re-export after the owner's edits (2026-11-13): female slim / average shoulder points moved (f-slim y 261 -> 253,
  x 175 / 422 -> 182 / 420; f-average y 270 -> 264, x 180 / 424 -> 184 / 422) and #28 / #43 got owner polygons, so
  all three garments now have the hole. Clean sheets regenerated; all C edge 555 / 420, above 7517 / 7173; line_hard4
  edge 598 / 376, above 2518 / 3432. The shoulder-top band follows the shoulder point, so before / after numbers of
  the two female avatars are not like for like. Previous clean run: `out/shoulder9b_clean_before_female_1532/`,
  previous export: `data/shoulder9_prev_*`.
- **Owner decision 2026-11-13 (docs/09 #104): production uses C (sleeve variant C, shoulder line off).** The line
  variants stay benchmark keywords.
- Open (owner): start the body samples at the collar target instead of the neck edge on wide necks; use line_hard4 50/75
  (round 9 showed the 25 % pair kinks the V band); arm-band / fold side effects.

### Tube sleeve, round 11 (2026-11-13, NOT production, no winner picked)
Why: rigid MLS cannot widen the sleeve to the arm (rounds 8 / 8b): skin windows at the shoulder / sleeve join and wavy
cuffs remain with sleeve C. Keyword `mls.tshirt_layer(..., sleeve_mode="mls" | "tube")` (default "mls",
pixel-identical; `render_tryon` never passes it; a no-op in keep_shape, tested on #44 / #45; torso px never change,
tested on #28). "tube" (`mls.tube_sleeves`, per side, adapt only): the sleeve is a ruled strip, t = 0 on the armhole
segment (garment: shoulder seam -> armpit; body: shoulder target -> armpit target), t = 1 on the cuff segment
(garment: cuff_outer -> cuff_inner; body: perpendicular to the arm axis at sleeve length x s), u across (outer /
inner measured separately). At `TUBE_SECTIONS` = 6 cross-sections: output width = max(garment x s, arm extent in the
mask outward of the armhole line x CUFF_ARM_EASE 1.1); t = 0 keeps the armhole segment. The strip is meshed (t x u
36 x 22) and each triangle mapped affinely back to the garment; one `cv2.remap` for the whole garment. Within
`TUBE_BLEND_PX` = 10 px of the body armhole segment the tube map is smoothstep-blended into the MLS map. The tube
domain is clipped to the outward side of the body armhole line; there, px whose MLS source is a sleeve px and that the
tube does not draw are cleared (reported). The first version let the u margin reach inward past the armpit and cleared
34 torso px under the armpit on #28 / m-slim (caught by the torso test); fixed by the clip.

Reference = the owner's adapt: sleeve C + side_floor (both variants; `render_tryon` does not pass side_floor yet),
collar_floor on, the garment's neck_hole polygon. Data: the round 8b exporter with `EXPORT_ROOT=.../data/tube11`.
Runner `run_tube11.py` -> `out/table_tube.md`, `out/results_tube.json`, `out/sheet_tube_<id>.png` (reference | tube,
3x; yellow = body arm axis, cyan = arm centreline from the mask, grey = cross-sections, red = cuff),
`out/crop_tube_armhole_worst.png`, `out/crop_tube_worst.png`.

| garment | variant | arm-band skin L / R | cuff wave median / max L, R | balloon L / R | armhole seam L / R | cleared L / R | gap | excess | fold (max) |
|---|---|---|---|---|---|---|---|---|---|
| #28 | reference | 428 / 554 | 8.0 / 27.0, 12.9 / 29.7 | 212 / 343 | 119 / 37 | - | 2344 | 2260 | 0.00226 |
| #28 | tube | 5877 / 7193 | 1.0 / 20.6, 9.1 / 20.2 | 1009 / 415 | 10 / 4 | 9702 / 10407 | 92 | 2718 | 0.0005 |
| #43 | reference | 2236 / 2615 | 16.2 / 20.9, 9.4 / 11.4 | 117 / 338 | 248 / 32 | - | 3439 | 139 | 0.00274 |
| #43 | tube | 7556 / 8002 | 4.5 / 19.0, 9.3 / 11.2 | 992 / 611 | 256 / 333 | 9146 / 9311 | 110 | 772 | 0.0006 |
| #40 | reference | 2575 / 2372 | 5.1 / 5.5, 7.0 / 8.7 | 1277 / 1957 | 30 / 0 | - | 2217 | 3667 | 0.00609 |
| #40 | tube | 6513 / 6553 | 13.8 / 13.8, 19.6 / 19.6 | 5844 / 5802 | 269 / 281 | 6963 / 7445 | 1201 | 10897 | 0.0015 |
| all | reference | 5239 / 5541 | | 1606 / 2638 | 397 / 69 | - | 8000 | 6066 | 0.00609 |
| all | tube | 19946 / 21748 | | 7845 / 6828 | 535 / 618 | 25811 / 27163 | 1403 | 14387 | 0.0015 |

Runtime: reference max 0.136 s, tube max 0.251 s.

Observations on this FIRST version (before the fixes below; not a decision):
- **The ruled strip degenerates on short sleeves.** The armhole segment is LONGER than the sleeve axis and slanted to
  it (#28: armhole 112 px, axis 67 px, 39 deg; #43: 188 / 85 / 36 deg; #40: 272 / 111 / 46 deg), and the inner edge
  (armpit -> cuff_inner) is only 23-30 px against 111-198 px on the outer edge: the strip is a wedge, not a tube. The
  cross-sections fan out from the underarm (see the grey lines on the sheets); the tube narrows the upper sleeve, so
  the MLS sleeve px that were cleared (7-10 k px per side) are not replaced: arm-band skin x3.8 / 3.9 (L / R), balloon x4.9 / 2.6.
- What improved: gap 8000 -> 1403, fold 0.00609 -> 0.0015, the #28 / #43 cuff is straighter (median wave 8.0 -> 1.0,
  16.2 -> 4.5 on the left); the armhole seam is smaller on #28 only.
- Worse than the reference on at least one metric in 18 / 18 runs.
- axis_dev 10.8-12.0 px on every avatar (all flagged > 5 px): not trustworthy as built, the arm extent inward is cut
  at the armhole line, so the measured "centre" is shifted outward by construction.
- Not tried (owner's call): t = 0 on a line perpendicular to the arm axis through the shoulder seam (the underarm
  triangle left to MLS), cross-sections perpendicular to the axis everywhere, a real arm-centreline axis.

**Debug on #28 / m-average (owner 2026-11-13, `debug_tube11.py`).** The first version did not shift the sleeve
sideways at the cuff (tube cuff midpoint vs the `_arm_at` arm fit: +1.7 / -1.3 px); it was SHORT: body axis 66.4 /
64.5 px (garment axis 67.4 / 65.4 x s 0.985) against 81.1 / 81.0 px from the armhole midpoint to the reference cuff
midpoint (cuff y ~374 vs ~388). The torso is scaled 1.065 vertically, s 0.985, and the body armhole midpoint sits lower
relative to the shoulder than the garment's. The cleared, not re-covered px (952 / 1203) were the band between the two
cuffs. At t = 0 the body armhole (90 px) is shorter than the garment's x s (110 px), so the width jumped 45 -> 51.7 at
t = 0.17. The mask's arm merges with the torso down to y ~392-395 on this avatar, so the first axis_dev (a march along
the slanted cross line) ran into the torso: not valid. Overlay of that version: `out/debug_tube_28_m-average.png`.

**Fixes (owner 2026-11-13) and tube_perp.** (1) The body axis ends on the midpoint of the MLS cuff targets (sleeve C),
the cuff segment perpendicular to the axis there. (2) Output half-width = max(arm extent x CUFF_ARM_EASE, ramp), ramp =
smoothstep over t <= `TUBE_RAMP_T` = 0.33 from the t = 0 width to garment x s; the arm floor holds at every section
after t = 0 (t = 0 is pinned; tested). (3) axis_dev = max |axis x - `_arm_at` x| over the sections with t >= 0.5
(`_arm_at` = the straight fit through the first separated arm rows, extrapolated upward). New mode `tube_perp`: every
cross-section perpendicular to the axis, t = 0 = the perpendicular through the shoulder seam / shoulder target, the
underarm triangle between that line and the armhole stays MLS (never cleared); blend distance measured from the t = 0
segment in both modes. Torso test and keep_shape no-op cover both modes. 340 backend tests pass, none skipped.

Re-run, reference | tube | tube_perp (side_floor on in all, `out/table_tube.md`, sheets `out/sheet_tube_<id>.png`
with three columns, `out/crop_tube_armhole_worst.png`, `out/crop_tube_worst.png`, debug overlays
`out/debug_tube_28_m-average_tube.png` / `_tube_perp.png`):

| garment | variant | arm-band skin L / R | cuff wave median / max L, R | balloon L / R | armhole seam L / R | cleared L / R | gap | excess | fold (max) | axis dev max L / R |
|---|---|---|---|---|---|---|---|---|---|---|
| #28 | reference | 428 / 554 | 8.0 / 27.0, 12.9 / 29.7 | 212 / 343 | 119 / 36 | - | 2344 | 2260 | 0.00226 | - |
| #28 | tube | 605 / 787 | 1.7 / 22.4, 7.9 / 20.8 | 1598 / 552 | 15 / 9 | 1974 / 2741 | 411 | 3130 | 0.00152 | 18.5 / 11.0 |
| #28 | tube_perp | 2672 / 1266 | 19.9 / 22.4, 20.1 / 25.1 | 2080 / 402 | 2552 / 512 | 3426 / 3749 | 624 | 3375 | 0.00136 | 21.5 / 16.6 |
| #43 | reference | 2236 / 2615 | 16.2 / 20.9, 9.4 / 11.4 | 117 / 341 | 248 / 32 | - | 3439 | 139 | 0.00274 | - |
| #43 | tube | 899 / 1509 | 1.0 / 27.0, 4.5 / 14.4 | 1242 / 680 | 38 / 3 | 946 / 992 | 282 | 805 | 0.00178 | 18.1 / 13.5 |
| #43 | tube_perp | 3625 / 3392 | 16.0 / 26.0, 16.3 / 18.6 | 982 / 424 | 3090 / 1882 | 2908 / 2573 | 250 | 584 | 0.00135 | 21.7 / 18.2 |
| #40 | reference | 2575 / 2372 | 5.1 / 5.5, 7.0 / 8.7 | 1278 / 1970 | 30 / 0 | - | 2217 | 3667 | 0.00609 | - |
| #40 | tube | 2883 / 2800 | 6.0 / 7.0, 5.0 / 6.0 | 6698 / 6788 | 8 / 0 | 1228 / 1425 | 579 | 12444 | 0.0023 | 19.7 / 13.8 |
| #40 | tube_perp | 5688 / 5504 | 5.0 / 5.3, 4.4 / 5.0 | 6526 / 6767 | 3667 / 3048 | 4183 / 3850 | 47 | 12619 | 0.00175 | 22.6 / 18.8 |
| all | reference | 5239 / 5541 | 8.0 / 27.0, 8.6 / 29.7 | 1607 / 2654 | 397 / 68 | - | 8000 | 6066 | 0.00609 | - |
| all | tube | 4387 / 5096 | 1.8 / 27.0, 5.0 / 20.8 | 9538 / 8020 | 61 / 12 | 4148 / 5158 | 1272 | 16379 | 0.0023 | 19.7 / 13.8 |
| all | tube_perp | 11985 / 10162 | 5.3 / 26.0, 15.1 / 25.1 | 9588 / 7593 | 9309 / 5442 | 10517 / 10172 | 921 | 16578 | 0.00175 | 22.6 / 18.8 |

Runtime max: reference 0.150 s, tube 0.302 s, tube_perp 0.301 s. Worse than the reference on at least one metric:
tube 17 / 18 runs (arm L 12, arm R 11, balloon L 15, balloon R 14, excess 14, fold 9, wave L 8, wave R 3, seam L 2),
tube_perp 18 / 18 (arm L 18, arm R 17, balloon L 18, balloon R 12, seam L 18, seam R 18, excess 15, fold 7, wave L 6,
wave R 4). #28 / m-average after the fixes: tube axis length 81.1 / 80.9 px (= the reference cuff), cleared not
re-covered 132 / 236 px, px over the background 536 / 511 (reference 96 / 423); tube_perp axis 119.8 / 119.7 px, cleared
not re-covered 474 / 336, over the background 660 / 425. axis_dev is measured against an upward extrapolation of the
lower arm; at the cuff row itself the tube axis is -1.6 / 0.0 px from the `_arm_at` fit.
Clean sheets (owner 2026-11-13, `CLEAN=1`: the garment as the user sees it, no axes / sections / numbers) are in
`out/sheet_tube_<id>.png`; the sheets with the overlays are kept in `out/tube11_overlays/`. Numbers unchanged.

**Layering fix (owner 2026-11-13, #40 underarm).** The grey tank showed under both armpits on #40 (tube): MLS sleeve
px outward of the armhole line were cleared and the underarm triangle was not re-covered by the tube; the torso test
does not see it (outside the torso). Now (both modes) the tube is a separate map drawn OVER the MLS layer
(premultiplied "over", tube wins where both exist, the blend at the armhole kept); an MLS px is cleared only when its
source is a sleeve px, the tube does not draw it, it is outward of the armhole line and over the background beyond
the figure dilated by the arm ease (median arm half-width x (CUFF_ARM_EASE - 1), at least 1 px). New metric and test
"no new holes": figure px uncovered by the garment in the shoulder / armpit / sleeve zone (outward of the reference
armhole line above the lower cuff target + 10 px, plus 15 px around the armhole segment) that the reference covers;
test `TubeSleeveTests.test_no_new_holes_in_the_shoulder_armpit_sleeve_zone` (#28, #40 x 6 avatars x both modes, 0 px).
341 backend tests pass, none skipped. Sheets now carry an underarm crop (both sides, 4x) under each cell; full renders
`out/render_tube_<id>.png` (real `render_tryon`, benchmark keywords added in-process only). Previous outputs:
`out/tube11_before_layering/`.

| garment | variant | arm-band skin L / R | cuff wave median / max L, R | balloon L / R | armhole seam L / R | new holes L / R | cleared L / R | gap | excess | fold (max) |
|---|---|---|---|---|---|---|---|---|---|---|
| #28 | reference | 428 / 554 | 8.0 / 27.0, 12.9 / 29.7 | 212 / 343 | 119 / 36 | 0 / 0 | - | 2344 | 2260 | 0.00226 |
| #28 | tube | 196 / 229 | 21.4 / 23.4, 16.0 / 29.6 | 1610 / 659 | 9 / 7 | 0 / 0 | 72 / 396 | 470 | 3181 | 0.00171 |
| #28 | tube_perp | 197 / 240 | 21.4 / 24.1, 16.0 / 24.8 | 2080 / 606 | 7 / 36 | 0 / 0 | 144 / 1001 | 484 | 3449 | 0.00293 |
| #43 | reference | 2236 / 2615 | 16.2 / 20.9, 9.4 / 11.4 | 117 / 341 | 248 / 32 | 0 / 0 | - | 3439 | 139 | 0.00274 |
| #43 | tube | 730 / 1286 | 12.5 / 27.0, 13.2 / 18.1 | 1247 / 785 | 33 / 1 | 0 / 0 | 42 / 255 | 586 | 885 | 0.002 |
| #43 | tube_perp | 651 / 1035 | 10.8 / 26.0, 13.1 / 19.4 | 1009 / 587 | 45 / 3 | 0 / 0 | 269 / 700 | 577 | 653 | 0.00369 |
| #40 | reference | 2575 / 2372 | 5.1 / 5.5, 7.0 / 8.7 | 1278 / 1970 | 30 / 0 | 0 / 0 | - | 2217 | 3667 | 0.00609 |
| #40 | tube | 2347 / 2230 | 5.8 / 6.7, 5.5 / 6.0 | 6707 / 6835 | 3 / 0 | 0 / 0 | 19 / 112 | 1877 | 12485 | 0.0029 |
| #40 | tube_perp | 2065 / 2011 | 5.2 / 6.8, 8.0 / 8.4 | 6541 / 6845 | 11 / 0 | 0 / 0 | 472 / 527 | 1563 | 12675 | 0.00474 |
| all | reference | 5239 / 5541 | 8.0 / 27.0, 8.6 / 29.7 | 1607 / 2654 | 397 / 68 | 0 / 0 | - | 8000 | 6066 | 0.00609 |
| all | tube | 3273 / 3745 | 9.6 / 27.0, 9.0 / 29.6 | 9564 / 8279 | 45 / 8 | 0 / 0 | 133 / 763 | 2933 | 16551 | 0.0029 |
| all | tube_perp | 2913 / 3286 | 7.9 / 26.0, 9.9 / 24.8 | 9630 / 8038 | 63 / 39 | 0 / 0 | 885 / 2228 | 2624 | 16777 | 0.00474 |

Runtime max: reference 0.173 s, tube 0.266 s, tube_perp 0.464 s. Worse than the reference on at least one metric:
tube 18 / 18 runs, tube_perp 18 / 18 runs (per-run list in `out/table_tube.md`).

For later (not built): `TUBE_SECTIONS` is a parameter so long sleeves could reuse the tube. The MVP stays the
short-sleeve T-shirt (docs/02). Long sleeves would also need: only the hands drawn above the garment (today the
forearms are drawn above it too), a new garment type with its own landmarks and checks, and AI / code validation that
accepts long-sleeved garments.

### Side coverage, round 12 (2026-11-13, NOT production, no winner picked)
Problem: with side_floor on, grey strips of the avatar's own tank show beside the torso, mostly on plus avatars
(round 11 sheets: #28 m-plus, f-plus, #43 f-plus).

**Step 1, where side_floor takes the body edge from (`run`: `mls._torso_edges`, `_add_side_floor_pairs`).** Body edge =
the mask's torso run through the body axis; when that run is > 1.3x the landmark span (`body_span`: an arm touching the
torso) or missing, the landmark span is used. Ease = 1.5 % of the torso width. Floor pairs only on 3 rows per side
(`side_a` = 1/3 and `side_b` = 2/3 of the garment's armpit -> hem rows, `side_hip` = the body hip row), and only where
the first solve leaves the garment edge inside the floor; plus the adapt main pairs (armpit, chest, waist, hem; on #28
f-plus `chest_l` / `chest_r` were dropped). #28 f-plus (round 11 reference + tube, `debug_side12.py`,
`out/debug_side12_28_f-plus.png`): rows 334-406 (and 418 left) use the landmark span (arm touching); there the old
count could not be measured (the run contains the arm). On the mask rows the garment edge sits 1-4 px inside the mask
edge from 430 to 514, and 9-15 px inside from 526 to 574 (left; right 5-11 px): between `side_b` (y 505) and
`side_hip` (y 605) there is no pair. Uncovered torso px on the mask rows: L 2069 / R 664 (rows 505-605: 967 / 588).

**Method.** Keyword `mls.tshirt_layer(..., side_floor_mode="landmarks" | "mask")` (default "landmarks", pixel-identical;
only with side_floor=True; a no-op in keep_shape, tested on #44 / #45; `render_tryon` never passes it). "mask"
(`_add_side_floor_mask_pairs`), in addition to the 3 landmark floor pairs: every `SIDE_FLOOR_STEP` = 12 px from armpit +
2 to the hem target, per side, the torso edge from `torso_side_edges` (the mask's torso run; a side is "clean" when its
edge is <= `SIDE_TOUCH` = 1.3x the landmark half-span from the axis; arm-touch rows are interpolated linearly between
the nearest clean rows of that side, the body armpit landmark is the anchor above when no clean row is above, and
flagged "interp"); garment edge = the outermost px of the first solve's covered run through the axis at alpha >=
HARD_EDGE; where that edge is inside the torso edge: pair q = that px's garment point, p = torso edge
`SIDE_FLOOR_EASE_PX` = 2 px outward, weight 1.0; rows within 6 px of a landmark floor pair are skipped; a pair that
breaks the vertical order of its side (vs the other side pairs) is dropped. Two earlier attempts during the run: replacing
the landmark floor pairs (no `side_hip`) opened the hem corners (2242 new hole px on #28 f-plus); stopping the rows
24 px above the hem made it worse (2555).

Reference = sleeve C + side_floor (landmarks) + sleeve_mode "tube" (layering fix) + collar_floor + the neck_hole
polygon; mask = the same + side_floor_mode "mask". Data: the round 8b exporter with `EXPORT_ROOT=.../data/side12`.
Runner `run_side12.py` -> `out/table_side12.md` (incl. the #28 f-plus per-row tables, reference vs mask),
`out/results_side12.json`, `out/sheet_side12_<id>.png` (reference | mask, 3x side crops), `out/crop_side12_worst.png`.
Side strip = figure px not covered between the torso edge and the axis, rows armpit + 2 -> 20 px above the hem target
(the hem is a later round); new holes split into side rows and the hem band (20 px above the hem target -> 20 below).

| garment | variant | side strip L / R | of it arm-touch rows L / R | new holes side rows L / R | new holes hem band | newly covered | excess | hem curve px (max) | fold (max) |
|---|---|---|---|---|---|---|---|---|---|
| #28 | reference | 6211 / 3109 | 1131 / 1080 | 0 / 0 | 0 | 0 | 3181 | 19.0 | 0.00171 |
| #28 | mask | 2817 / 1831 | 393 / 350 | 361 / 1115 | 5964 | 6078 | 3502 | 17.5 | 0.00359 |
| #43 | reference | 7286 / 3308 | 1627 / 1196 | 0 / 0 | 0 | 0 | 885 | 23.5 | 0.00200 |
| #43 | mask | 4738 / 2261 | 617 / 353 | 1557 / 1763 | 9435 | 6973 | 1149 | 22.6 | 0.00895 |
| #40 | reference | 3862 / 1570 | 2245 / 1155 | 0 / 0 | 0 | 0 | 12485 | 10.2 | 0.00290 |
| #40 | mask | 2088 / 278 | 898 / 240 | 378 / 53 | 2481 | 4144 | 13318 | 9.8 | 0.00350 |
| all | reference | 17359 / 7987 | 5003 / 3431 | 0 / 0 | 0 | 0 | 16551 | 23.5 | 0.00290 |
| all | mask | 9643 / 4370 | 1908 / 943 | 2296 / 2931 | 17880 | 17195 | 17969 | 22.6 | 0.00895 |

Runtime max: reference 0.403 s, mask 0.464 s. #28 f-plus per row (left, uncovered px, reference -> mask): 382: 12 -> 7,
394: 12 -> 3, 538: 14 -> 3, 550: 15 -> 2, 562: 14 -> 3; right 382: 19 -> 16, 538: 10 -> 0; at 598 the garment's hem
reaches the row in mask (L 3 -> 26, R 0 -> 56). Hem bottom on #28 f-plus, measured on the r10 test fixture during the diagnosis (columns 250 / 350 / 400): 611 -> 605 px
(hem_c column 300: 625 -> 624).
Sheets with the whole T-shirt (owner 2026-11-13, `FULL=1`: neck -> below the hem, full width, 2x, short labels) are in
`out/sheet_side12_<id>.png`; the side-crop sheets are kept in `out/side12_side_crops/`. Numbers unchanged.

**Round 12, second pass (owner 2026-11-13: keep "mask" as the base; three issues).**
(1) Hem tongue: no "mask" floor rows in the hem band (`SIDE_FLOOR_HEM_BAND` = 8 % of shoulder -> hem target); the
removed rows are reported (`info["side_floor_mask"]["hem_band_removed_rows"]`, e.g. #28 f-slim 577 / 589 / 601, f-plus
598 / 610). New metric hem_tongue_px = max drop of the bottom edge (alpha >= HARD_EDGE) in the middle 20 % of the torso
hem below the line between its corners (only columns whose bottom is within 60 px of the hem target row; the first
attempt measured the sleeve-level bottoms at the corners and gave 149-267 px: not valid).
(2) Tube in the reference: on (report present, no side skipped); sleeve-source px visible beyond the tube cuff line:
19 / 29 (#28 f-slim). The MLS sleeve px the tube does not draw stay where they lie over the arm (layering fix), next
to the tube. Clearing them over the arm beyond half the axis was tried and reverted: 117-144 px of new holes inside
the sleeve (#28 m-slim / m-average, #40 f-plus), the tube is narrower than the arm there (its arm floor stops at the
armhole line).
(3) `hem_mode="smooth"` (keyword, default "off", adapt only, `smooth_hem`): on the torso-hem columns (bottom within
`HEM_SMOOTH_NEAR` = 60 px of the hem target; the first version also took sleeve-level bottoms, max move 98-107 px),
the bottom edge is low-passed (Gaussian, sigma = `HEM_SMOOTH_WAVE` 0.15 x width / 3); the edge moves down, or up only
where every uncovered row is background; vertical remap of the layer inside `HEM_SMOOTH_BAND` (8 % of the torso
length). Tests: default / keep_shape 0 px, smooth never uncovers a figure px, no mask rows in the hem band. 346 backend
tests pass, none skipped.

| garment | variant | side strip L / R | arm-touch rows L / R | new holes side L / R | new holes hem band | newly covered | hem tongue px (max) | hem wave px (max) | excess | fold (max) |
|---|---|---|---|---|---|---|---|---|---|---|
| #28 | reference | 6211 / 3109 | 1131 / 1080 | 0 / 0 | 0 | 0 | 7.5 | 3.5 | 3181 | 0.00171 |
| #28 | mask | 3032 / 1841 | 393 / 350 | 570 / 1126 | 6541 | 6065 | 20.8 | 7.4 | 3508 | 0.00394 |
| #28 | mask + smooth | 2926 / 1744 | 393 / 350 | 464 / 1029 | 6010 | 6065 | 20.3 | 6.9 | 3508 | 0.00393 |
| #43 | reference | 7286 / 3308 | 1627 / 1196 | 0 / 0 | 0 | 0 | 13.5 | 4.3 | 885 | 0.00200 |
| #43 | mask | 4920 / 2304 | 617 / 353 | 1762 / 1806 | 9581 | 6995 | 27.6 | 11.2 | 1148 | 0.00960 |
| #43 | mask + smooth | 4621 / 1997 | 617 / 353 | 1462 / 1499 | 8975 | 6994 | 25.6 | 9.5 | 1147 | 0.00976 |
| #40 | reference | 3862 / 1570 | 2245 / 1155 | 0 / 0 | 0 | 0 | 16.0 | 6.9 | 12485 | 0.00290 |
| #40 | mask | 2088 / 278 | 898 / 240 | 378 / 53 | 2481 | 4144 | 13.1 | 4.5 | 13318 | 0.00350 |
| #40 | mask + smooth | 2088 / 278 | 898 / 240 | 378 / 53 | 2211 | 4180 | 9.8 | 3.6 | 13316 | 0.00349 |
| all | reference | 17359 / 7987 | 5003 / 3431 | 0 / 0 | 0 | 0 | 16.0 | 6.9 | 16551 | 0.00290 |
| all | mask | 10040 / 4423 | 1908 / 943 | 2710 / 2985 | 18603 | 17204 | 27.6 | 11.2 | 17974 | 0.00960 |
| all | mask + smooth | 9635 / 4019 | 1908 / 943 | 2304 / 2581 | 17196 | 17239 | 25.6 | 9.5 | 17971 | 0.00976 |

Runtime max: reference 0.353 s, mask 0.437 s, mask + smooth 0.450 s. Runs with hem tongue > reference + 1 px: mask 6 /
18, mask + smooth 7 / 18; hem wave > reference + 1 px: 8 / 18 both; smooth max edge move 8 px. Sheets
(`out/sheet_side12_<id>.png`, `FULL=1`): reference | mask | mask + smooth; the two-column run is in `out/side12_2col/`.

### Hem and tube, round 12b (2026-11-15, NOT production, no winner picked)
Owner 2026-11-15: report the tongue, fix every new hole of "mask", tube with the underarm fix in the reference, a
garment-hem mode, an extra hem_c column, the #28 f-plus armpit. Runner `run_hem12b.py` (data: round 8b exporter,
`data/side12`) -> `out/table_hem12b.md`, `out/results_hem12b.json`, `out/sheet_hem12b_<id>.png` (clean, whole T-shirt:
reference | + smooth | + garment | + hem_c), `out/sheet_tube12b_40.png` (tube r11 | tube fit). Exit status 1 when a
run has new holes > 0.

**Round 12 numbers asked for (before 12b).** hem_tongue_px reference / mask / mask + smooth: #28 f-slim 5.5 / 20.8 /
20.3, #43 f-slim 9.5 / 17.0 / 18.0, #43 f-average 10.5 / 27.6 / 25.6, #43 f-plus 10.0 / 14.5 / 16.0, #43 m-plus
13.5 / 19.6 / 16.5, #28 f-plus 5.5 / 9.0 / 10.5; the other 12 runs within 1.1 px of the reference. The hem-band
exclusion was active in every mask run (rows removed: slim 577 / 589 / 601 or 579 / 591, average 605 / 617 or 609 /
621, plus 606 / 618 / 630, f-plus 598 / 610). New holes of mask (vs the landmark floor, whole canvas, alpha >= 128):
#28 m-slim 638 ... #43 f-plus 3602 px; in the round 12 table 18603 of 24298 px (77 %) in the hem band (the hem rises
between corner and centre, components ~100 px wide, 7-41 px high), the rest 1-12 px wide side slivers and 5-18 px
spots at the armpits.

**Why the #28 f-plus "grey hole" was not flagged.** Its px were NOT covered by the round 12 reference either (the
reference leaves the whole underarm strip open there); mask covered more around them and left an island, so it looked
like a hole. "New holes" counts only px the reference covered, so it could not see it. Besides, the counts were
reported, never asserted (no test compared mask with the landmark floor). Now: no island (the 12b reference shows the
open strip of the round 12 reference); the side strip under the arm is still open (side coverage, not solved).

**Method.** All keywords default off (pixel-identical), adapt only (keep_shape 0 px on #44 / #45), render_tryon never
passes them.
- side_floor_mode "mask", no new holes: (1) `_blend_new_holes`: figure px covered by the landmark floor solve and not
  by the mask solve (warped alpha, eroded like remove_halo, >= HARD_EDGE, the owner's neck hole applied) get the
  landmark floor map back locally (region grown 4 px x round, Gaussian ramp sigma 4 px; at most 4 rounds; blend 4666 -
  54261 px, 1-3 rounds, residual 0 in every run). (2) Last guard: the finished landmark floor layer is built too; a
  figure px it covers and the mask layer does not takes its px (`patched_px`: #43 m-plus 13, #43 f-average 1, #40
  m-average 1, others 0). Tried first and dropped: anchor pairs at the holes (4 rounds, 17-597 px left per run, new
  holes at the shoulders); the guard alone on the round 12 mask (2524 px patched on #28 f-plus, visible patch seams).
- `tube_arm="fit"`: arm extents per cross-section also from the straight arm fit (`_arm_fit_extent`, `_arm_at`
  converted to the cross-section direction), max with the march; half-widths clamp(ramp, arm x 1.1, arm x
  TUBE_ARM_MAX 1.25); the MLS sleeve px beyond the tube cuff line (strip of the cuff width x 1.25) cleared. Tried and
  dropped: a round 11 tube map fallback (the last guard does it).
- `hem_mode="garment"` (`garment_hem`): target = line between the hem targets + s x the garment's own hem offset
  (alpha bottom minus the line between its end bottoms; offsets 0-8.8 / 0-25.0 / 0-17.5 garment px on #28 / #43 / #40),
  down freely, up only through background; band max(8 % torso, 2 x largest move). `_hem_column_remap` (shared with
  smooth) puts back a figure px the remap uncovered (garment: 0-124 px per run, slanted corner edges; smooth: 0-1).
- `hem_c_pair=True`: adapt already has hem_c (garment hem landmark row at the centre -> torso centre on the hem target
  row); this replaces q with the garment's alpha bottom at the centre column (5.0 / 14.0 / 15.0 px below the landmark
  row on #28 / #43 / #40) and p with the midpoint of the hem targets.

| garment | variant | hem tongue px (max) | hem wave px (max) | max band stretch | side strip L / R | new holes | beyond cuff px | balloon L / R | arm-band skin L / R | fold (max) | runtime s (max) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| #28 | r12ref | 7.5 | 3.5 | - | 6211 / 3109 | - | - | 1610 / 659 | 196 / 229 | 0.00171 | 0.267 |
| #28 | reference | 7.5 | 3.5 | - | 3551 / 1410 | 0 | 1596 | 563 / 531 | 601 / 785 | 0.01202 | 0.646 |
| #28 | + smooth | 6.5 | 3.5 | - | 3551 / 1410 | 0 | - | 563 / 531 | 601 / 785 | 0.01200 | 0.668 |
| #28 | + garment | 6.2 | 1.2 | 1.5 | 3547 / 1404 | 0 | - | 563 / 531 | 601 / 785 | 0.01152 | 0.716 |
| #28 | + hem_c | 2.0 | 3.2 | - | 3585 / 1423 | 2678 | - | 562 / 531 | 601 / 785 | 0.01005 | 0.647 |
| #43 | r12ref | 13.5 | 4.3 | - | 7286 / 3308 | - | - | 1247 / 785 | 730 / 1286 | 0.00200 | 0.283 |
| #43 | reference | 19.6 | 7.2 | - | 3439 / 605 | 0 | 63 | 310 / 462 | 772 / 1293 | 0.02116 | 0.748 |
| #43 | + smooth | 15.1 | 4.2 | - | 3362 / 530 | 0 | - | 310 / 462 | 772 / 1293 | 0.02112 | 0.75 |
| #43 | + garment | 12.2 | 2.3 | 1.5 | 3286 / 456 | 0 | - | 310 / 462 | 772 / 1293 | 0.01982 | 0.753 |
| #43 | + hem_c | 11.4 | 7.6 | - | 3527 / 727 | 4684 | - | 306 / 459 | 772 / 1293 | 0.01633 | 0.761 |
| #40 | r12ref | 16.0 | 6.9 | - | 3862 / 1570 | - | - | 6707 / 6835 | 2347 / 2230 | 0.00290 | 0.277 |
| #40 | reference | 13.1 | 4.5 | - | 1857 / 359 | 0 | 54 | 1057 / 1157 | 2168 / 1957 | 0.00784 | 0.703 |
| #40 | + smooth | 9.8 | 2.5 | - | 1857 / 359 | 0 | - | 1057 / 1157 | 2168 / 1957 | 0.00784 | 0.696 |
| #40 | + garment | 8.4 | 1.8 | 1.5 | 1857 / 359 | 0 | - | 1057 / 1157 | 2168 / 1957 | 0.00763 | 0.717 |
| #40 | + hem_c | 7.0 | 4.5 | - | 1844 / 297 | 4188 | - | 1057 / 1159 | 2145 / 1910 | 0.00766 | 0.686 |

New holes: reference vs r12ref (px cleared beyond the fit tube cuff not counted, listed as beyond cuff px); the hem
columns vs the reference. FAIL runs: 18 / 72, all + hem_c (365-878 px each: the pair lifts the hem centre over the
body). hem_tongue_px per run, r12ref / reference / + smooth / + garment / + hem_c: #28 f-slim 5.5 / 6.0 / 6.5 / 4.6 /
2.0; #43 f-slim 9.5 / 9.5 / 9.5 / 8.2 / 3.0; #43 f-average 10.5 / 10.5 / 10.0 / 10.2 / 3.0; #43 f-plus 10.0 / 10.0 /
10.0 / 10.2 / 3.5; #43 m-plus 13.5 / 19.6 / 15.1 / 12.2 / 11.4; #28 f-plus 5.5 / 5.5 / 5.5 / 5.2 / 0.5 (all 18 in
`table_hem12b.md`). + garment: max stretch 1.5 in 12 / 18 runs (the 2 x largest move band gives at most 1.5), > 1.25 in
14 / 18; clamped columns 0 except #40 m-plus 186.

**#40 tube before / after** (tube_r11 = reference with tube_arm "r11"): cuff out / in px r11 -> fit, arm out / in in
brackets: m-slim L 38.5 / 38.5 -> 25.0 / 38.5 (20.0 / 34.0), R 39.2 / 41.2 -> 25.5 / 41.2; m-plus L 46.7 / 50.6 ->
35.6 / 50.6 (28.5 / 46.0); f-average L 41.6 / 44.0 -> 28.1 / 44.0 (22.5 / 40.0); f-plus L 39.9 / 39.9 -> 38.1 / 49.8
(30.5 / 45.2). Max (out + in) / arm ratio 1.49-1.94 -> 1.16-1.25. Balloon (#40, all avatars) L / R 6791 / 6973 ->
1057 / 1157; arm-band skin 2141 / 1944 -> 2168 / 1957. Cleared beyond the cuff 133-272 px per side on #40.
Runtime: the last guard builds a second layer, reference max 0.75 s (r12ref 0.28 s).

### Tube sleeve finished, round 13 (2026-11-15, NOT production, no winner picked)
Owner 2026-11-15: underarm fix + leftover cuff px; base (all columns) adapt + sleeve C + side_floor_mode "mask" +
hem_mode "garment" (+ collar_floor, neck_hole polygon). Runner `run_tube13.py` (data `data/side12`) ->
`out/table_tube13.md`, `out/results_tube13.json`, `out/sheet_tube13_<id>.png` (per avatar: no tube | tube a+b | tube a,
whole T-shirt 2x, then 3x crops underarm L / cuff L / underarm R / cuff R).

**Method.** Keyword `tube_arm` (default "r11", pixel-identical; keep_shape 0 px on #44 / #45; render_tryon never
passes it): "finished" = the round 12b fit widths (arm extent from `_arm_at` and the march, half-width clamp(ramp,
arm x 1.1, arm x 1.25)), tube OVER the MLS layer; leftover MLS sleeve px cleared only by (a) over the background beyond
the arm + ease, or (b) over the arm (figure px) below the tube's cuff line (cuff-width strip x 1.25); never in the
protected underarm zone (`_underarm_zone`: armhole line, tube inner edge, cuff line; 108-240 px per side) or inward of
the armhole line. "finished_a" = rule (a) only (the gate fallback). Fix 4: the "mask" last guard now builds its
landmark floor layer with the same tube_arm (before: r11 tube, which patched tube-caused losses back).
Metrics: new holes = figure px covered in "no tube" and not in the tube column, all px (enclosed or open), except the
arm below the cuff line (reported as arm below cuff); holes enclosed = uncovered figure px inside the layer's filled
outer contour, sleeve / underarm zone.

| garment | variant | new holes | arm uncovered below cuff | holes enclosed L / R | arm-band skin L / R | cuff wave max L / R | balloon L / R | fold (max) | runtime s (max) |
|---|---|---|---|---|---|---|---|---|---|
| #28 | no tube | - | - | 0 / 0 | 347 / 514 | 5.9 / 29.8 | 757 / 580 | 0.01344 | 0.5 |
| #28 | tube a+b | 805 | 1177 | 52 / 10 | 601 / 785 | 1.7 / 25.3 | 563 / 531 | 0.01152 | 0.8 |
| #28 | tube a | 0 | 0 | 52 / 10 | 190 / 224 | 2.6 / 29.3 | 563 / 531 | 0.01167 | 0.8 |
| #43 | no tube | - | - | 0 / 0 | 2147 / 2532 | 17.3 / 11.4 | 405 / 677 | 0.02281 | 0.5 |
| #43 | tube a+b | 43 | 17 | 27 / 4 | 772 / 1294 | 27.5 / 38.8 | 310 / 462 | 0.01982 | 0.8 |
| #43 | tube a | 0 | 0 | 27 / 4 | 721 / 1283 | 27.5 / 38.8 | 310 / 462 | 0.01985 | 0.8 |
| #40 | no tube | - | - | 0 / 0 | 2218 / 1987 | 10.3 / 10.2 | 1932 / 2644 | 0.00964 | 0.5 |
| #40 | tube a+b | 108 | 17 | 0 / 0 | 2168 / 1956 | 23.5 / 25.4 | 1057 / 1157 | 0.00763 | 0.8 |
| #40 | tube a | 0 | 0 | 0 / 0 | 2130 / 1931 | 23.5 / 25.4 | 1057 / 1157 | 0.00782 | 0.8 |
| all | no tube | - | - | 0 / 0 | 4712 / 5033 | 17.3 / 29.8 | 3094 / 3901 | 0.02281 | 0.5 |
| all | tube a+b | 956 | 1211 | 79 / 14 | 3541 / 4035 | 27.5 / 38.8 | 1930 / 2150 | 0.01982 | 0.8 |
| all | tube a | 0 | 0 | 79 / 14 | 3041 / 3438 | 27.5 / 38.8 | 1930 / 2150 | 0.01985 | 0.8 |

**GATE (tube a+b): 18 / 18 runs fail**, 3-162 px per run (#28 113-162, #43 3-13, #40 10-36), all at the cuff rows
(y 354-404). On #28 m-slim and #40 f-plus the lost px lie 0-2.0 px ABOVE the cuff line (plus 1-5 px below it on #28
left, outside the cuff-width strip): the remove_halo erosion (2 px) of the new cuff edge that rule (b) creates.
Rule (b) cleared 75-518 px per side. **Fallback (tube a): 0 new holes in 18 / 18 runs**, 0 arm px uncovered below the
cuff; the jagged MLS cuff px below the cuff line stay (crops). Holes enclosed: 0 without the tube, 79 / 14 px with
either tube (#28 52 / 10, #43 27 / 4): px open (uncovered) without the tube that the tube closes around (not new
holes). Cuff wave is measured on each layer's own cuff (MLS pairs vs the tube cuff segment): not comparable between
"no tube" and the tubes. "mask" last guard patched 26 px (a+b) / 16 px (a) over the 18 runs.

**Round 13b (owner 2026-11-15: keep a + b, fix the cut edge, fill enclosed holes).** tube_arm "finished" now (1)
keeps the rule (b) cut out of remove_halo (the cut px count as fabric during the erosion, then go back to transparent;
`rep["cut_b"]`), (2) fills enclosed holes (alpha < 128, not reachable from the canvas border) of the FINAL layer
(torso + tube) inside `sleeve_zone` (rule #63; the neck opening is outside the zone), `info["tube"]["filled_px"]`.
Columns no tube | tube a+b fixed (the round 13 three-column run is kept in `out/tube13_a_b_3col/`).

| garment | variant | new holes | arm uncovered below cuff | holes enclosed L / R | arm-band skin L / R | cuff wave max L / R | balloon L / R | fold (max) | runtime s (max) |
|---|---|---|---|---|---|---|---|---|---|
| #28 | no tube | - | - | 0 / 0 | 347 / 514 | 5.9 / 29.8 | 757 / 580 | 0.01344 | 0.6 |
| #28 | tube a+b fixed | 0 | 728 | 0 / 0 | 136 / 203 | 3.9 / 26.6 | 563 / 531 | 0.01276 | 1.0 |
| #43 | no tube | - | - | 0 / 0 | 2147 / 2532 | 17.3 / 11.4 | 405 / 677 | 0.02281 | 0.5 |
| #43 | tube a+b fixed | 0 | 6 | 0 / 0 | 660 / 1272 | 27.5 / 38.8 | 310 / 462 | 0.01990 | 0.9 |
| #40 | no tube | - | - | 0 / 0 | 2218 / 1987 | 10.3 / 10.2 | 1932 / 2644 | 0.00964 | 0.4 |
| #40 | tube a+b fixed | 0 | 14 | 0 / 0 | 2126 / 1923 | 23.5 / 25.4 | 1057 / 1157 | 0.00795 | 0.8 |
| all | no tube | - | - | 0 / 0 | 4712 / 5033 | 17.3 / 29.8 | 3094 / 3901 | 0.02281 | 0.6 |
| all | tube a+b fixed | 0 | 748 | 0 / 0 | 2922 / 3398 | 27.5 / 38.8 | 1930 / 2150 | 0.01990 | 1.0 |

GATE: 0 / 18 runs fail. Filled px per run: #28 m-plus 11, #28 f-plus 52, #43 m-plus 16, #43 f-plus 27, the other 14
runs 0. Rule (b) cleared 75-518 px per side; "mask" last guard patched 61 px over the 18 runs. Runtime per T-shirt
layer: no tube 0.24-0.60 s, tube a+b fixed 0.62-1.00 s.

### Armpit, round 13c (2026-11-15, NOT production, no winner picked)
Owner 2026-11-15: a small open wedge under both armpits between the sleeve's inner end and the torso (#28). Runner
`run_armpit13c.py` -> `out/table_armpit13c.md`, `out/results_armpit13c.json`, `out/sheet_armpit13c_<id>.png` (per avatar:
no tube L | R, tube fixed L | R, 3x armpit crops). Base as round 13 (sleeve C + "mask" + hem "garment").

**Check before the fix (owner condition 2).** #28 m-plus and f-plus, both sides: the side_floor "mask" targets follow
the interpolated torso edge, which runs along the body (the boundary between torso fabric and arm skin in the crops);
torso fabric is not pulled over the arm. The "crossing" seen earlier came from the straight arm fit (`_arm_at`)
extended above the row where the arm separates, which cuts across the torso there. No interpolation change.
Zone first tried as specified (torso edge -> arm inner edge, armpit row -> cuff line): empty in 11 / 18 runs, the
wedge is not in it. The wedge lies in the protected underarm triangle (armhole line, tube inner edge, cuff line), where
the tube was clipped to the outward side of the armhole line: uncovered there (round 13b tube) #28 f-plus 89 / 107,
#43 m-plus 0 / 51, #43 f-plus 46 / 0, #28 m-plus 0 / 12, #28 m-average 7 / 1, other runs 0.

**Method** (tube_arm "finished", keyword armpit_fix default on; keep_shape 0 px on #44 / #45). Zone `armpit_zone` =
that triangle with the tube's inner edge before widening, continued ARMPIT_BELOW_CUFF = 6 px below the cuff line on
the torso side of the inner edge line extended. (1) `_widen_inner`: per cross-section after t = 0 the inner half-width
grows to the torso edge (`torso_side_edges`) + 2 px, weight 1 - smoothstep(t). (2) The tube may draw in the zone.
(3) `_inpaint_armpit`: figure px of the zone still open: cv2.inpaint (Telea, radius 3), alpha 255, zone px only.
armpit_open_px = uncovered figure px in the zone (same zone for every column).

| garment | avatar | armpit open no tube L / R | tube 13b L / R | tube fixed L / R | covered by widening | inpainted |
|---|---|---|---|---|---|---|
| #28 | m-slim | 2 / 0 | 0 / 0 | 0 / 0 | 0 | 0 |
| #28 | m-average | 34 / 29 | 58 / 32 | 0 / 0 | 0 | 90 |
| #28 | m-plus | 5 / 35 | 0 / 13 | 0 / 0 | 12 | 1 |
| #28 | f-plus | 125 / 132 | 94 / 130 | 0 / 0 | 176 | 48 |
| #43 | m-slim | 5 / 14 | 0 / 0 | 0 / 0 | 0 | 0 |
| #43 | m-average | 18 / 0 | 0 / 0 | 0 / 0 | 0 | 0 |
| #43 | m-plus | 14 / 63 | 0 / 51 | 0 / 0 | 34 | 17 |
| #43 | f-average | 4 / 0 | 0 / 0 | 0 / 0 | 0 | 0 |
| #43 | f-plus | 70 / 11 | 47 / 0 | 0 / 0 | 46 | 1 |
| #40 | f-plus | 8 / 0 | 4 / 0 | 0 / 0 | 0 | 4 |
| other 8 runs | | 0 / 0 | 0 / 0 | 0 / 0 | 0 | 0 |

Totals: no tube 285 / 284, tube 13b 203 / 226, tube fixed 0 / 0; covered by widening 268, inpainted 161. GATE (open
<= 5 per side, new holes = 0): 0 / 18 runs fail. Runtime tube fixed 0.60-0.86 s (no tube 0.22-0.47 s).
**Not in the zone, still visible:** #28 m-slim L 366 and f-slim L 110 uncovered figure px (the avatar's grey tank, base
BGR ~140) within 30 px of the inner cuff end, 0-28 px below the cuff line, all on the arm side of the inner edge line
extended (`out/armpit13c_remaining_28_slim.png`). A thin light line along the tube's inner edge over the torso
fabric (`out/armpit13c_zoom_28_slim.png`).

### Armpit wedge, round 14 (2026-11-15, NOT production, no winner picked)
Owner 2026-11-15: the wedge under the armpits is still open after round 13c (white / grey notches, ragged black
fragments); find the root cause from the pixels, a metric that sees it, a geometric fix. Base for every column: adapt +
sleeve C + side_floor_mode "mask" + hem_mode "garment" + tube "finished" (+ collar_floor, neck_hole polygon); data
`data/side12`. Tools: `debug_armpit14.py` (step 1, read-only) -> `out/debug_armpit14_<id>_<avatar>.png`,
`out/table_debug_armpit14.md`, `out/debug_armpit14.json`; `run_armpit14.py` -> `out/table_armpit14.md`,
`out/results_armpit14.json`, `out/sheet_armpit14_<id>.png` (per avatar: current L | R, 13c L | R, fixed L | R, 3x
armpit crops, clean), `out/sheet_armpit14_full_<id>.png` (current | 13c | fixed, whole T-shirt, 3x);
`OVERLAY=1` = wedge px red, px lost vs current yellow (kept in `out/armpit14_overlay/`).

**Root cause (step 1, #28 / #43 / #40 x 6 avatars x 2 sides, `debug_armpit14.py`).**
- The garment splits into sleeve underside and torso side at its own underarm notch (`garment_notch`: the top of the
  transparent gap on the alpha; 3-19 garment px below the marked armpit landmark). The body splits into arm and torso
  at the crease = the first row where the mask separates them. The MLS solve puts the notch 1-74 px ABOVE the crease
  (#28 1-68, #43 21-74, #40 9-56). On the rows between, the body is one silhouette and the garment is already two
  edges with transparent px between them.
- No layer owns those px: the tube ends on its cuff line (2-59 px above the crease in 35 / 36 sides) and is clipped
  outward of the armhole line; below the cuff only the torso side edge could cover, and it sits 2-19 px inside the
  arm/torso boundary (the rounded cove of the notch bows inward between the floor pairs; "mask" floor rows where the
  sleeve is still joined get no pair at all: the run through the axis ends on the sleeve's outer edge; first pair
  14-86 px below the armpit).
- Made worse by: (1) the inner cuff target inside the torso (#28 f-plus R 15.5 px, m-plus R / f-average R 5.5 px:
  the straight arm fit `_arm_at` is extrapolated above the crease); (2) tube rule (b): its strip of the cuff width x
  1.25 reaches torso px beside the arm and clears MLS sleeve px there (#28: 3-68 px per side that "no tube" covered;
  the round 13 "new holes" gate exempted exactly that strip); (3) on f-plus the round 12b blend back to the landmark
  floor map undoes the floor pairs on these rows (#28 f-plus R: 364 px open, 154 without the blend).
- Side floor suspicion (torso fabric pulled over the arm): not confirmed. The interpolated torso edge
  (`torso_side_edges`, linear from the armpit landmark to the crease row) passes -1.5 .. +3 px from the top of the
  background gap on all 36 sides.
- Round 13c: its zone lies above the cuff line, outward of the armhole line; the wedge lies below the cuff on the
  torso side. It changed 0 px on 29 / 36 sides; where it drew (#28 f-plus R: +102 px tube, +45 px inpaint) it filled
  part of the wedge as a blocky patch.
Uncovered torso px between the inner cuff row and the crease, inward from the boundary (per side, no tube / current):
#28 0-364 / 2-364 (widest gap 2-19 px), #43 6-212 / 6-206 (2-8 px), #40 3-176 / 3-175 (2-12 px).

**Metrics** (`mls.armpit_wedge`, `mls.armpit_ragged`; independent of the tube's zones; arm/torso boundary =
`mls.arm_torso_boundary`).
- wedge px per side = open figure px (alpha < 128) (a) on the torso side of the boundary, <= 25 px from it, rows
  armpit landmark -> crease + 2, plus (b) on the arm side, <= 12 px from it, rows armpit -> crease, more than 2 px
  ABOVE the layer's own cuff line (`info["sleeve_hems"]`). Arm skin at / below the cuff line is never counted.
- ragged: fragment px = garment px of the armpit box not connected to the garment's largest piece; spike px =
  garment px of the box removed by an opening with a 5 px ellipse (teeth, 1-4 px slivers; the garment's own wavy
  sleeve hem gives spike px in every column, so it is reported, not gated).
- new holes = figure px the current column covers and the fixed column does not, whole canvas, except arm skin from
  2 px above the current cuff line down (reported as "+ arm": current covers that skin with leftover fabric, fixed
  cuts it on the boundary). arm covered = arm px more than 1 px below the cuff line that fixed covers and current
  does not. neck = px that differ above the armpit row in the inner 40 % between the shoulders.

**Fix** (keyword `mls.tshirt_layer(armpit_mode="off" | "r13c" | "r14")`, default "off", adapt only, keep_shape 0 px
on #44 / #45, `render_tryon` never passes it; it replaces the boolean `armpit_fix`, so tube_arm "finished" without
the keyword is round 13b again; "r13c" = round 13c unchanged, kept only for this comparison, to be deleted after the
owner's review). "r14" (`_add_armpit_pairs`, needs side_floor), per side:
- J = the row where the sleeve's cuff line meets the arm/torso boundary (the crease when the cuff is lower).
- The garment's torso side seam is pinned to the boundary: body rows every `ARMPIT_STEP` = 4 px, from `ARMPIT_LEAD` =
  4 px above J (and above the inner cuff target by the length of the garment's sleeve underside) down to a row >=
  `ARMPIT_RUN` = 24 px lower and never above the crease; garment rows linear from the notch row + 2 to the first
  solve's garment row at the last body row (the fabric's vertical placement is kept there); q = the torso edge of
  the garment alpha on that row, p = the boundary + `ARMPIT_EASE` = 4 px on the arm side (2 px below the crease).
  The garment's corner so lands on the boundary at the cuff row and the seam follows the arm down to the crease.
- Left out of this solve: the "mask" floor pairs on those rows, side pairs out of order with the new ones (#43: the
  chest pair held the seam inside the boundary), and with a tube the sleeve's inner MLS pairs (cuff_in, smid_in: the
  tube draws the sleeve; they only fought the pinned seam). Without a tube the inner cuff target is moved onto the arm
  side of the seam instead (path not benchmarked).
- The solve is used inside a window only (1 within `ARMPIT_KEEP` = 14 px of the new pairs, Gaussian ramp sigma 6 px,
  0 elsewhere): the first version let the pairs act globally (3627 new hole px, neck px changed).
- Tube rules ("finished"): rule (b) works on the arm side of the boundary only; on the arm-touch rows it is no
  longer limited to the cuff strip / the armhole line; torso fabric the ease puts on the arm below the cuff line is
  cut on the boundary (same cut mechanism as rule (b): kept out of remove_halo; also on the separated arm rows).
- Local guard: inside the window a figure px the map without the armpit pairs covers (eroded like remove_halo;
  not eroded on the arm above the cuff line) and the final layer does not is put back from that map; never arm skin
  below the cuff line. Detached garment pieces <= 8 px inside the window are removed. No widening, no inpaint.
Tried and dropped during the round: global pairs (above); q from the first solve's rows only (the junction stayed
open: the notch row landed below J); inner cuff target moved onto the boundary while its pair stayed (#40: the
sleeve underside is horizontal, a 5-8 px knot stayed open at J); the guard without erosion (0 new holes, but 8
fragment px and + 48 spike px).

| garment | avatar | wedge L / R current | 13c | fixed | fragments L / R 13c | fixed | spikes L / R current | 13c | fixed | new holes fixed (+ arm) | arm covered | neck | runtime s current / fixed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| #28 | m-slim | 149 / 33 | 149 / 33 | 0 / 0 | 0 / 0 | 0 / 0 | 12 / 5 | 12 / 5 | 6 / 6 | 0 (+ 0) | 0 | 0 | 0.74 / 0.99 |
| #28 | m-average | 24 / 1 | 6 / 0 | 0 / 0 | 4 / 24 | 0 / 0 | 4 / 0 | 8 / 24 | 0 / 0 | 0 (+ 0) | 0 | 0 | 0.71 / 0.98 |
| #28 | m-plus | 124 / 123 | 124 / 110 | 0 / 0 | 0 / 0 | 0 / 0 | 3 / 4 | 3 / 4 | 2 / 2 | 0 (+ 0) | 0 | 0 | 0.74 / 1.02 |
| #28 | f-slim | 75 / 16 | 75 / 16 | 0 / 0 | 0 / 0 | 0 / 0 | 3 / 1 | 3 / 1 | 3 / 1 | 0 (+ 0) | 0 | 0 | 0.79 / 1.10 |
| #28 | f-average | 104 / 78 | 104 / 78 | 0 / 0 | 0 / 0 | 0 / 0 | 4 / 4 | 4 / 4 | 2 / 2 | 0 (+ 4) | 0 | 0 | 0.78 / 1.13 |
| #28 | f-plus | 412 / 553 | 312 / 398 | 0 / 0 | 0 / 0 | 0 / 0 | 2 / 2 | 2 / 16 | 0 / 2 | 0 (+ 10) | 0 | 0 | 0.83 / 1.14 |
| #43 | m-slim | 122 / 97 | 122 / 97 | 5 / 21 | 0 / 0 | 0 / 0 | 8 / 7 | 8 / 7 | 9 / 12 | 0 (+ 0) | 0 | 0 | 0.74 / 1.03 |
| #43 | m-average | 53 / 88 | 53 / 88 | 7 / 26 | 0 / 0 | 0 / 0 | 4 / 1 | 4 / 1 | 0 / 5 | 0 (+ 0) | 0 | 0 | 0.83 / 1.14 |
| #43 | m-plus | 162 / 230 | 162 / 171 | 7 / 31 | 0 / 0 | 0 / 0 | 4 / 2 | 4 / 2 | 6 / 4 | 0 (+ 0) | 0 | 0 | 0.85 / 1.20 |
| #43 | f-slim | 72 / 93 | 72 / 93 | 7 / 25 | 0 / 0 | 0 / 0 | 7 / 9 | 7 / 9 | 8 / 14 | 0 (+ 3) | 0 | 0 | 0.76 / 1.16 |
| #43 | f-average | 72 / 103 | 72 / 103 | 5 / 23 | 0 / 0 | 0 / 0 | 9 / 5 | 9 / 5 | 9 / 11 | 0 (+ 13) | 0 | 0 | 0.92 / 1.28 |
| #43 | f-plus | 322 / 126 | 263 / 126 | 4 / 13 | 0 / 0 | 0 / 0 | 2 / 5 | 2 / 5 | 3 / 8 | 0 (+ 23) | 0 | 0 | 0.86 / 1.28 |
| #40 | m-slim | 252 / 63 | 252 / 63 | 3 / 3 | 0 / 0 | 0 / 0 | 11 / 5 | 11 / 5 | 14 / 10 | 1 (+ 5) | 0 | 0 | 0.66 / 0.97 |
| #40 | m-average | 129 / 50 | 129 / 50 | 2 / 0 | 0 / 0 | 0 / 0 | 1 / 6 | 1 / 6 | 6 / 4 | 0 (+ 1) | 0 | 0 | 0.63 / 0.86 |
| #40 | m-plus | 225 / 116 | 225 / 116 | 10 / 1 | 0 / 0 | 0 / 0 | 4 / 1 | 4 / 1 | 13 / 4 | 0 (+ 0) | 0 | 0 | 0.77 / 1.08 |
| #40 | f-slim | 204 / 168 | 204 / 168 | 4 / 0 | 0 / 0 | 0 / 0 | 8 / 14 | 8 / 14 | 15 / 11 | 0 (+ 0) | 0 | 0 | 0.79 / 1.09 |
| #40 | f-average | 190 / 70 | 190 / 70 | 1 / 2 | 0 / 0 | 0 / 0 | 6 / 12 | 6 / 12 | 10 / 18 | 0 (+ 27) | 0 | 0 | 0.63 / 0.93 |
| #40 | f-plus | 261 / 67 | 257 / 67 | 0 / 0 | 0 / 0 | 0 / 0 | 3 / 4 | 3 / 4 | 8 / 5 | 0 (+ 35) | 0 | 0 | 0.81 / 1.24 |

Totals (L / R): wedge current 2952 / 2075 (torso side 2527 / 1659, arm above cuff 425 / 416), 13c 2771 / 1847, fixed
55 / 145 (torso side 5 / 0, arm above cuff 50 / 145); fragments current 0 / 0, 13c 4 / 24, fixed 0 / 0; spikes
current 95 / 87, 13c 99 / 125, fixed 114 / 119 (above current on 21 / 36 sides, by 1-9 px). New holes 13c 0; fixed 1
(+ 121 arm skin px at / below the cuff line). Arm covered 0, neck 0 in 18 / 18 runs.
**GATE (fixed: wedge <= 5 per side, fragments 0, new holes 0): 8 / 18 runs fail.**
- #43, 6 runs (wedge R 13-31, L 7 in three runs) and #40 m-plus (wedge L 10): all arm skin above the nominal cuff
  line, 2.5-5.8 px above it, under the garment's own curved / wavy sleeve hem at its inner end (torso side 0-2 px
  in these runs; the same px are open in current: arm part 7-10 / 33-49 on #43). The tube maps the straight chord
  between the cuff landmarks to the cuff line; the garment's hem rises above that chord near the inner end. Not closed
  by this round (a cuff-shape question, not the torso wedge).
- #40 m-slim: 1 new hole px = a detached 1 px sleeve crumb on the arm above the cuff that current keeps; the crumb
  removal takes it.
Runtime per T-shirt layer: current 0.63-0.92 s (mean 0.77), fixed 0.86-1.28 s (mean 1.09): + 0.23-0.43 s (one more
MLS solve in the layer and one in the "mask" last guard's reference layer, the local guard's remap).
**Limits / not done.** (1) `arm_torso_boundary` relies on the touch test of `torso_side_edges` (edge <= 1.3 x the
landmark half-span): with the older landmarks of the r10 test fixture, f-slim left reports no arm-touch rows and r14
skips that side (reported as skipped; with the `data/side12` landmarks all 12 sides have 41-93 rows). (2) r14
without a tube (sleeve_mode "mls") is built but not benchmarked. (3) Spike px on #43 / #40 are higher than current
(the sleeve's thin hem px on the arm are kept by the guard instead of 2-4 lost px). (4) A faint line along the tube's
inner edge is visible on #28 m-slim L in the 3x crop.
Tests: `ArmpitWedgeTests` (default off, unknown mode, finished = 13b again, keep_shape 0 px for r13c / r14, no-op
without side_floor, wedge / fragments / new holes / arm / outside-window identical on #28 x 4 and #40 x 2 avatars,
helpers); `ArmpitFixTests` now passes armpit_mode="r13c". 363 backend tests pass, none skipped.

### Production wiring of the adapt T-shirt config (2026-11-15, docs/09 #105)
`TRYON_WARP` now defaults to `mls`. For an adapt T-shirt `render_tryon` calls `mls.tshirt_layer` with sleeve C +
`side_floor=True, side_floor_mode="mask"` + `sleeve_mode="tube", tube_arm="finished"` + `armpit_mode="r14"` +
`hem_mode="garment"` (`warp._mls_adapt_kwargs`), i.e. the "fixed" column of round 14; keep_shape is called as before.
Settings `TRYON_MLS_TUBE`, `TRYON_MLS_SIDE_FLOOR`, `TRYON_MLS_ARMPIT`, `TRYON_MLS_HEM` (first value = on, second =
the behaviour before): 1 | 0, mask | off, r14 | off, garment | mls. The armpit mode is off whenever the tube or the
side floor is off. Tube skipped on a side (`info["tube"][side]["skipped"]`): the T-shirt is rendered again without
the tube and the armpit mode, quality warning `tube_fallback`. `debug["tshirt_config"]` / job result `tshirt_config`
= the values actually used; job result `render_ms`. Round 13c (`armpit_mode="r13c"`) is deleted; the 13c numbers
above stay as history, `run_armpit14.py` / `debug_armpit14.py` no longer render a 13c column.
Numbers: production layer vs the benchmark call 0 px on #28 / #43 / #40 x 6 avatars; keep_shape #44 / #45 x 6: 0 px
(`tools/tryon_check/prod_vs_bench.py`). `render_tryon` for an adapt T-shirt 1114-1487 ms (mean 1333) called
directly, `render_ms` 922-1095 ms in the worker; keep_shape 97-137 ms; before this change adapt took about 150 ms.
Through `POST tryon/` (`tools/tryon_check/post_path.py`, sheets `tools/tryon_check/out/post_path/sheet_<id>.png`,
before | after): 21 renders, 9 refused by the gender rule; px that differ before vs after: adapt 59656-99511 per
render, keep_shape 0.
**Known issues (owner 2026-11-15, not blockers):** the round 14 gate fails on 8 of 18 runs (#43 cuff slivers, #40
m-plus, 1 px #40 m-slim); render time about 1.1 s per adapt T-shirt layer (to optimize later, likely the "mask" last
guard's comparison layer, which builds a second full layer); a stepped torso edge (2-5 px) beside the gap below the
armpit on #28; r14 skips a side when `torso_side_edges` finds no arm-touch rows (older landmarks).


### Cuff hem, round 15 (2026-11-15; in production since docs/09 #106)
Owner 2026-11-15: close the cuff slivers of round 14 (arm skin above the cuff line on #43 / #40), option A = the hem
lands on the cuff line (not option B, a metric change). Base for both columns = the production config (docs/09
#105): adapt + sleeve C + side_floor_mode "mask" + hem_mode "garment" + tube "finished" + armpit_mode "r14"
(+ collar_floor, neck_hole polygon); data `data/side12`. Runner `run_cuff15.py` -> `out/table_cuff15.md`,
`out/results_cuff15.json`, `out/sheet_cuff15_<id>.png` (per avatar: current L | R, fixed L | R, 3x crops at the inner
cuff end, clean; `OVERLAY=1` = wedge px red, px lost vs current yellow).

**Causes found (pixels, #43 / #40).**
- The tube maps the straight chord between the cuff landmarks to the body cuff line. Where the garment's hem lies
  above the chord, transparent garment px land above the cuff line (#40 both sides, #43 right: hem 2.7-6.8 body px
  above the chord).
- #43 left: the inner cuff landmark lies outside the fabric, so the chord leaves the fabric 3 garment px from its
  midpoint (through the hem). The marched garment half-width was 3.0 px of a 49.5 px half chord: the whole inner
  half of the output cuff (48-52 body px on m-average / m-plus) sampled a 3 px strip.
- The tube's end on the cuff line is an outer contour: remove_halo took HALO_ERODE = 2 px off it, so the edge sat
  2-3 px above the line (the wedge metric's margin is 2 px) with the leftover MLS px below it as lumps.

**Fix** (keyword `mls.tshirt_layer(cuff_mode="chord" | "hem")`, default "chord" = pixel-identical; tube sleeves
only, so a no-op without a tube and in keep_shape; `render_tryon` never passes it). "hem", per side in `tube_sleeves`:
- Cuff width: a marched half-width below `CUFF_HEM_SHORT` = 0.85 x the landmark half-chord is measured again by
  `_hem_half_width` (the fabric counts when it is on the chord or within `CUFF_HEM_MAX` = 0.25 x the sleeve axis
  behind it), up to the cuff landmark. Above 0.85 the march stands (the chord left through the sleeve's side edge).
- Hem: per strip column the garment's t = 1 point moves back along the column to HALO_ERODE body px inside the
  fabric edge (rise = distance back; 0 where the fabric reaches further than that beyond the chord); the garment
  rows are pulled back by rise x smoothstep over t >= `CUFF_HEM_FROM` = 0.5. The body cuff line does not move.
- The tube's end on the cuff line is kept out of remove_halo (a cut of clean fabric, same mechanism as the rule
  (b) cut, `cut_b`; report `cuff_cut_px`).
- Edge guard: a px of the tube domain the chord mapping covers with more alpha keeps the chord source (the pull
  moves the sleeve's wavy side edges by up to 1 px; report `cuff_guard_px`).
Tried and dropped during the round: the hem pull alone (gate 3 / 18: #43 left, rise 0 measured inside the 3 px
strip); the landmark cuff width on every side (the outer edge moved in, 2 px lost on 3 runs); the edge guard on
figure px only (2 px lost on #43 f-plus through the erosion from background px).

Hem rise = max over the columns, body px, the 2 px inset included.

| garment | avatar | hem rise L / R (body px) | wedge L / R current | fixed | arm above cuff current | fixed | fragments fixed | spikes L / R current | fixed | new holes fixed (+ arm skin below the cuff) | arm covered below cuff | neck | outside | runtime s current / fixed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| #28 | m-slim | 1.5 / 1.1 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 6 / 6 | 4 / 5 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.976 / 1.003 |
| #28 | m-average | 1.5 / 1.0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.952 / 1.008 |
| #28 | m-plus | 1.5 / 0.9 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 2 / 2 | 2 / 2 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.028 / 1.064 |
| #28 | f-slim | 1.6 / 1.1 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 3 / 1 | 3 / 1 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.999 / 1.059 |
| #28 | f-average | 1.5 / 1.0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 2 / 2 | 3 / 2 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.994 / 1.068 |
| #28 | f-plus | 1.5 / 1.1 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 2 | 0 / 2 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.105 / 1.246 |
| #43 | m-slim | 3.7 / 4.8 | 5 / 21 | 0 / 0 | 5 / 21 | 0 / 0 | 0 / 0 | 9 / 12 | 1 / 4 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.125 / 1.189 |
| #43 | m-average | 3.8 / 5.0 | 7 / 26 | 2 / 0 | 5 / 26 | 0 / 0 | 0 / 0 | 0 / 5 | 0 / 2 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.015 / 1.061 |
| #43 | m-plus | 4.0 / 5.4 | 7 / 31 | 1 / 0 | 6 / 31 | 0 / 0 | 0 / 0 | 6 / 4 | 0 / 4 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.135 / 1.166 |
| #43 | f-slim | 3.6 / 4.7 | 7 / 25 | 1 / 0 | 6 / 25 | 0 / 0 | 0 / 0 | 8 / 14 | 4 / 9 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.051 / 1.113 |
| #43 | f-average | 3.8 / 5.0 | 5 / 23 | 0 / 0 | 5 / 23 | 0 / 0 | 0 / 0 | 9 / 11 | 2 / 4 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.067 / 1.167 |
| #43 | f-plus | 3.7 / 4.9 | 4 / 13 | 1 / 0 | 3 / 13 | 0 / 0 | 0 / 0 | 3 / 8 | 0 / 2 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.207 / 1.265 |
| #40 | m-slim | 7.6 / 7.4 | 3 / 3 | 0 / 0 | 3 / 3 | 0 / 0 | 0 / 0 | 14 / 10 | 2 / 4 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.906 / 0.961 |
| #40 | m-average | 8.1 / 7.8 | 2 / 0 | 0 / 0 | 2 / 0 | 0 / 0 | 0 / 0 | 6 / 4 | 1 / 1 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.852 / 0.933 |
| #40 | m-plus | 8.8 / 8.5 | 10 / 1 | 0 / 0 | 10 / 1 | 0 / 0 | 0 / 0 | 13 / 4 | 2 / 0 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.005 / 1.072 |
| #40 | f-slim | 7.3 / 7.1 | 4 / 0 | 0 / 0 | 4 / 0 | 0 / 0 | 0 / 0 | 15 / 11 | 2 / 4 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.99 / 1.068 |
| #40 | f-average | 8.0 / 7.8 | 1 / 2 | 0 / 0 | 1 / 2 | 0 / 0 | 0 / 0 | 10 / 18 | 3 / 7 | 0 (+ 0 arm) | 0 | 0 | 0 | 0.869 / 0.938 |
| #40 | f-plus | 7.8 / 7.5 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 8 / 5 | 0 / 0 | 0 (+ 0 arm) | 0 | 0 | 0 | 1.142 / 1.218 |

Totals (L / R): wedge current 55 / 145 (torso side 5 / 0, arm above cuff 50 / 145), fixed 5 / 0 (torso side 5 / 0,
arm above cuff 0 / 0); fragments 0 / 0 in both; spikes current 114 / 119, fixed 29 / 53 (below current on 24 / 36
sides, above on 1: #28 f-average L + 1); new holes fixed 0 (+ 0 arm skin below the cuff); arm covered below the
cuff 0, neck 0, px that differ outside the sleeve zone (+ 12 px) 0, in 18 / 18 runs.
**GATE (fixed: wedge <= 5 per side, fragments 0, new holes 0): 0 / 18 runs fail** (current: 8 / 18).
Runtime per T-shirt layer: current 0.85-1.21 s (mean 1.02), fixed 0.93-1.27 s (mean 1.09).
**Limits / not done.** (1) The cuff edge is a straight cut 2 body px inside the garment's hem: a curved or wavy hem
is drawn straight. (2) The pull stretches the lower half of the sleeve by the rise (up to 8.8 body px on #40).
(3) Wired into production later the same day (docs/09 #106, `TRYON_MLS_CUFF`); the demo results are not rebuilt. (4) keep_shape
sleeves (#44 / #45) are not tube sleeves and are unchanged.
Tests: `CuffHemTests` (unknown mode, default = chord, tube default = round 14 again, no-op without a tube and in
keep_shape on #44 / #45, arm above cuff 0 / nothing lost / outside the sleeve zone identical on #43 x 4, #40 x 2,
#28 x 2 avatars, `_hem_half_width`). 375 backend tests pass, none skipped.

### Tube fringe, round 16 (2026-11-15; in production since docs/09 #106)
Owner 2026-11-15: the faint line along the sleeve's inner edge (#28 m-slim L, 3x crop; rounds 13c / 14). Base for
both columns = the production config (docs/09 #105) + cuff_mode "hem"; data `data/side12`. Runner `run_fringe16.py`
-> `out/table_fringe16.md`, `out/results_fringe16.json`, `out/sheet_fringe16_<id>.png` (per avatar: current L | R,
fixed L | R, 4x crops at the middle of the tube's inner edge, clean).

**Cause (pixels).** The tube layer is drawn OVER the MLS layer. Along the tube's own edge its px come from the
garment's alpha edge = the photo's light fringe (partial alpha, lighter colour). On the outer contour remove_halo
takes them off; where the tube's edge lies over solid MLS fabric (the sleeve underside over the torso, the inner
cuff end) nothing does, and they show as a thin light line: #28 m-average 25 / 26 px, up to 76 grey levels lighter
than the fabric below.

**Fix** (keyword `mls.tshirt_layer(tube_fringe="keep" | "drop")`, default "keep" = pixel-identical; tube sleeves
only, a no-op without a tube and in keep_shape). Fringe px = tube px whose source lies within HALO_ERODE body px of
the garment's alpha edge (alpha >= 250 eroded by ceil(HALO_ERODE / s) garment px) and whose MLS px below is solid
(alpha >= 250). They are counted in both modes (`info["tube"]`: `fringe_px`, `fringe_visible_px` = those that change
the fabric below by more than `TUBE_FRINGE_VISIBLE` = 6 grey levels, `fringe_max_grey`, `fringe_zone`); "drop" does
not draw them, the MLS fabric below stays (never a new hole).

Line px = fringe px at least 4 px inside the final garment contour whose grey value differs between the columns by
more than 6 (the fixed column shows the MLS fabric there). Changed outside = visible px that differ between the
columns farther than 3 px from a fringe px.

| garment | avatar | fringe px over fabric | line px L / R (current; fixed 0) | max grey difference | new holes | px changed | changed outside | runtime s current / fixed |
|---|---|---|---|---|---|---|---|---|
| #28 | m-slim | 572 | 6 / 30 | 26.3 | 0 | 340 | 0 | 1.059 / 1.09 |
| #28 | m-average | 601 | 25 / 26 | 76.0 | 0 | 371 | 0 | 1.121 / 1.118 |
| #28 | m-plus | 492 | 5 / 13 | 13.0 | 0 | 252 | 0 | 1.101 / 1.082 |
| #28 | f-slim | 797 | 19 / 25 | 35.0 | 0 | 434 | 0 | 1.18 / 1.127 |
| #28 | f-average | 1213 | 3 / 48 | 34.3 | 0 | 565 | 0 | 1.131 / 1.145 |
| #28 | f-plus | 657 | 3 / 21 | 16.0 | 0 | 339 | 0 | 1.287 / 1.302 |
| #43 | m-slim | 519 | 22 / 17 | 36.7 | 0 | 265 | 0 | 1.128 / 1.133 |
| #43 | m-average | 419 | 20 / 12 | 34.0 | 0 | 210 | 0 | 1.088 / 1.089 |
| #43 | m-plus | 403 | 7 / 6 | 32.7 | 0 | 96 | 0 | 1.158 / 1.177 |
| #43 | f-slim | 589 | 34 / 34 | 38.3 | 0 | 347 | 0 | 1.226 / 1.132 |
| #43 | f-average | 982 | 25 / 39 | 40.0 | 0 | 460 | 0 | 1.119 / 1.188 |
| #43 | f-plus | 469 | 7 / 10 | 31.3 | 0 | 197 | 0 | 1.215 / 1.303 |
| #40 | m-slim | 482 | 16 / 12 | 60.7 | 0 | 165 | 0 | 1.094 / 1.056 |
| #40 | m-average | 463 | 7 / 6 | 58.7 | 0 | 183 | 0 | 0.991 / 0.969 |
| #40 | m-plus | 848 | 11 / 4 | 43.3 | 0 | 305 | 0 | 1.215 / 1.215 |
| #40 | f-slim | 585 | 26 / 17 | 55.3 | 0 | 204 | 0 | 1.14 / 1.144 |
| #40 | f-average | 738 | 12 / 15 | 47.3 | 0 | 120 | 0 | 1.082 / 1.074 |
| #40 | f-plus | 481 | 15 / 8 | 44.0 | 0 | 303 | 0 | 1.42 / 1.389 |

Totals: fringe px 11310; line px current 263 / 343 (L / R), fixed 0 / 0; new holes 0; changed outside 0 in 18 / 18
runs. **GATE (fixed: new holes 0, changed outside 0): 0 / 18 runs fail.** Runtime per T-shirt layer (mean): current
1.15 s, fixed 1.15 s.
**Limits / not done.** (1) The join between the sleeve fabric and the torso fabric stays visible where their
shading or pattern differs (#43 sleeve underside darker, #40 stripes): two fabrics, not a fringe. (2) The stepped
torso edge on #28 is not touched.
Tests: `TubeFringeTests` (unknown mode, default = keep, no-op without a tube and in keep_shape, fringe px reported
/ nothing lost / nothing changed farther than 3 px on #28 x 2, #43, #40).

### Production wiring of rounds 15 and 16 (2026-11-15, docs/09 #106)
For an adapt T-shirt with tube sleeves `render_tryon` now also passes `cuff_mode="hem"` and `tube_fringe="drop"`
(`warp._mls_adapt_kwargs`). Settings `TRYON_MLS_CUFF` (hem | chord) and `TRYON_MLS_FRINGE` (drop | keep), first
value = default, second = the behaviour before; both are off whenever the tube is off or fell back
(`tshirt_config.cuff` / `.fringe`). Numbers: production layer vs the benchmark call 0 px on #28 / #43 / #40 x 6
avatars, keep_shape #44 / #45 x 6: 0 px (`tools/tryon_check/prod_vs_bench.py`, DB data); `render_tryon` for an adapt
T-shirt 1075-1457 ms (mean 1235), keep_shape 100-130 ms. 379 backend tests, 78 vitest, tsc. The round 15 section
above is "in production" since #106 too. The demo results are not rebuilt.

### Finish pass, round 17 (2026-11-16; "r17" in production since docs/09 #107)
Edges, shading and contact shadow on the production T-shirt render. Keyword `render_tryon(finish="r60" | "r17")`
(own default "r60") changes what the three effects (`shading`, `contact_shadows`, `edge_feather`) do when they are
on; as a benchmark round nothing changed by default (the wiring is the next section). New in `warp.py`: `soft_coverage`, `smooth_edges`, `form_shading_map`; debug keys `tshirt_final`
(the T-shirt layer as composited) and `arm_weight` (arm overlay weight, float).
- **finish "r60"** (docs/09 #60, as before): `soften_edges` drops the 1 px rim and feathers; shading = avatar
  luminance; contact shadow under the garment only (the arm overlay pastes the unshaded arm back).
- **finish "r17":** edge = `smooth_edges`: alpha = ramp(Gaussian(alpha >= 128, sigma 1.2 px), gain 2.0), every
  covered px keeps >= 128 / 255 and every uncovered px stays < 128 / 255 (nothing eroded), colour under the fringe
  grown from the covered px; the arm overlay border gets the same soft weight. Shading = `form_shading_map`: up to
  10 % darker at the left / right end of each row run of the garment, falling to 1 / e in 14 px, blurred 2 px; the
  avatar is not read. Contact shadow as before (2 px inward, 3 px down, sigma 4, opacity 0.25) and also on the arm
  under the cuff.

Runner `tools/warp-benchmark/run_finish17.py` (DB garments and avatars, through `render_tryon` with the settings
flags): adapt #28, #43, #40 and keep_shape #44, #45 x 6 avatars = 30 renders per variant. Variants: off | all (the
three effects, r60) | smooth (edge only, r17) | smooth_shadow (edge + shadow, r17) | r17 (edge + shadow + form
shading). Metric definitions in the runner's docstring. Totals over 30 renders:

| variant | hard edge px | hard cuff px | new holes | lost px | gained px | mean dL fabric | mean dL skin near | changed outside | runtime s mean |
|---|---|---|---|---|---|---|---|---|---|
| off | 25001 | 1253 | 0 | 0 | 0 | 0.00 | 0.00 | 0 | 0.858 |
| all (r60) | 0 | 1064 | 25192 | 49975 | 0 | -0.31 | -6.53 | 0 | 0.923 |
| smooth | 8424 | 1108 | 0 | 0 | 0 | 0.07 | -0.28 | 0 | 0.883 |
| smooth_shadow | 8424 | 1108 | 0 | 0 | 0 | 0.04 | -8.41 | 0 | 0.903 |
| r17 | 8424 | 1108 | 0 | 0 | 0 | -2.79 | -8.64 | 0 | 0.918 |

(Table of the last run, 2026-11-16 11:25. The first run at 10:36, which the owner's sheets came from, had off
24911 / 1249 and smooth 8437 / 1104: #43 and #40 differ by 4-44 px per render between the two runs, #28, #44, #45
are identical; three fresh processes give identical layers. Cause: the owner re-marked the landmarks of #43 and
#40 between the two runs (confirmed by the owner).)
Hard edge px per garment, off -> smooth: #28 7532 -> 1558, #43 7770 -> 1527, #40 8044 -> 1732, #44 688 -> 1766,
#45 967 -> 1841 (the keep_shape layers already have a bilinear alpha edge; `smooth_edges` rebuilds the edge from
alpha >= 128). Hard cuff px per garment, off -> smooth: #28 28 -> 17, #43 13 -> 13, #40 39 -> 39, #44 900 -> 793,
#45 273 -> 246. **GATE (new holes 0, changed outside 0): "all" (r60) fails 30 / 30 runs (516-1319 new holes per
render, the eroded rim); smooth, smooth_shadow, r17 fail 0 / 30.** Extra time per render: smooth + 0.025 s,
smooth_shadow + 0.045 s, r17 + 0.060 s.
**Seen in the sheets.** The r60 shading prints the avatar's tank-top strap on white T-shirts (#43, #45 shoulder
crops); the r17 form shading does not read the avatar.
**Limits / not done.** (1) The px that remain "hard" are the ones the no-uncover clamp holds at 128 / 255 (corners,
1 px wide features). (2) The contour is not moved: the 2-5 px torso steps of #28, the armpit flap of #43 and the
ragged cuff of #40 are only anti-aliased. (3) Pants go through the same code but are not in the runner.
(4) Moire on #40 not touched.
Sheets: `out/sheet_finish17_<id>.png` (rows = avatars, columns = variants, clean), `out/zoom_finish17_<id>.png` (3x
crops shoulder / cuff / side / hem), `out/table_finish17.md`. Tests: `FinishR17Tests` (5). 384 backend tests pass,
`tools/tryon_check/prod_vs_bench.py` 0 px on 30 pairs.

### Production wiring of the round 17 finish (2026-11-16, docs/09 #107)
Owner chose "r17" on the round 17 sheets, T-shirts only. Setting `TRYON_FINISH` (r17 | off, default r17; an
invalid value stops startup): with r17 `flags.render_flags` passes `finish="r17"` and the three effects on
(`TRYON_SHADING` / `TRYON_CONTACT_SHADOW` / `TRYON_EDGE_FEATHER` are then not read); with off the three flags decide
as before (`finish="r60"`). In `render_tryon`, finish "r17" applies to the T-shirt layer only, every engine (MLS,
`parts`, fallbacks) and fit mode: a pants layer is composited plain, and the arm overlay border is soft only within
`FINISH_ARM_NEAR` = 12 px of the T-shirt layer. `debug["finish"]` and the job result `finish` = "r17" when a T-shirt
got it, else "off". `render_tryon`'s own default stays "r60".
Gates (`run_finish17.py` with `VARIANTS=off,r17,prod,setting_off`, 30 renders): final image production flags vs the
benchmark r17 call 0 px; flags under `TRYON_FINISH=off` vs the off call 0 px; new holes 0 / 30, changed outside
0 / 30. T-shirt layer before the finish vs the benchmark layer: 0 px on 30 pairs (`prod_vs_bench.py`).
`render_tryon` adapt T-shirt 1095-1431 ms (mean 1280). Tests: `FinishWiringTests` (4), `TaskTests` (result
`finish`); the fixture tests of `tests_neck_hole.py` pin the finish off (the fixtures predate #107). 389 backend
tests, 78 vitest, tsc. **Not done:** pants (one pair in the DB, #18; a later round once more pants are uploaded);
the demo results are not rebuilt.

### Finish pass on pants, round 17b (2026-11-16; in production since docs/09 #108)
The round 17 finish on the pants layer. Keyword `render_tryon(finish_pants=True)` (own default False): with finish
"r17" the pants layer gets the same three effects as the T-shirt; the arm overlay border is soft within 12 px of
any finished layer. As a benchmark round production was unchanged (the wiring is two sections below).
Runner: `run_finish17.py` with `PANTS=1 GARMENTS=18,48,49,51` (pants alone, DB garments, 6 avatars = 24 renders per
variant; files `*_finish17b_*`). Garments: #18 demo pants, #48 jeans, #49, #51 red joggers (the owner's uploads of
2026-11-16; all three are stored as `unisex`). Same variants and metrics as round 17. Totals over 24 renders:

| variant | hard edge px | new holes | lost px | gained px | mean dL fabric | mean dL skin near | changed outside | runtime s mean |
|---|---|---|---|---|---|---|---|---|
| off | 4926 | 0 | 0 | 0 | 0.00 | 0.00 | 0 | 0.128 |
| all (r60) | 0 | 8408 | 60264 | 0 | 0.26 | -2.49 | 0 | 0.186 |
| smooth | 7021 | 0 | 0 | 0 | -0.22 | -0.08 | 0 | 0.145 |
| smooth_shadow | 7021 | 0 | 0 | 0 | -0.22 | -3.20 | 0 | 0.155 |
| r17 | 7021 | 0 | 0 | 0 | -3.31 | -3.35 | 0 | 0.171 |

Hard edge px per garment, off -> smooth: #18 887 -> 1711, #48 1130 -> 2104, #49 899 -> 1471, #51 2010 -> 1735
(the pants layer already has a bilinear alpha edge, as the keep_shape T-shirts do; the px counted after `smooth_edges`
are the ones the no-uncover clamp holds at 128 / 255). Hard cuff px 0 in every variant (pants alone).
**GATE (new holes 0, changed outside 0): "all" (r60) fails 24 / 24 (2003-2303 new holes per garment over 6 renders);
smooth, smooth_shadow, r17 fail 0 / 24.** Extra time per render: smooth + 0.017 s, smooth_shadow + 0.027 s,
r17 + 0.043 s.
**Not measured:** shorts; white or black pants (a T-shirt and pants worn together: round 17c below).
Sheets: `out/sheet_finish17b_<id>.png`, `out/zoom_finish17b_<id>.png` (3x crops waist / hip / crotch / hem),
`out/table_finish17b.md`. Test: `FinishWiringTests.test_finish_pants_keyword_finishes_the_pants_and_uncovers_nothing`.

### Finish pass on outfits, round 17c (2026-11-16)
A T-shirt and pants worn together. Runner `tools/warp-benchmark/run_finish17c.py` (DB garments, through
`render_tryon` with the settings flags): outfits #28 + #51, #43 + #48, #40 + #49, #44 + #18, #45 + #51 x 6 avatars =
30 renders per variant. Variants: off | tshirt (finish on the T-shirt layer only, production of #107) | both
(`finish_pants=True`). Against "off", totals over 30 renders:

| variant | new holes T-shirt | new holes pants | changed outside | pants px changed farther than 24 px from the T-shirt | runtime s mean (off 0.884) |
|---|---|---|---|---|---|
| tshirt | 0 | 0 | 0 | 0 | 0.938 |
| both | 0 | 0 | 0 | 2923902 | 0.977 |

**GATE (new holes 0, changed outside 0, "tshirt" leaves the pants untouched away from the T-shirt): 0 / 60 runs
fail.** Sheets: `out/sheet_finish17c_<tshirt>_<pants>.png`, `out/zoom_finish17c_<tshirt>_<pants>.png` (3x crops at
the T-shirt hem corners over the waistband, hip, crotch), `out/table_finish17c.md`.

### Production wiring of the finish on pants (2026-11-16, docs/09 #108)
Owner: "yes, wire r17 for pants too". Setting `TRYON_FINISH_PANTS` (1 | 0, default 1; an invalid value stops
startup): with `TRYON_FINISH=r17`, `flags.render_flags` passes `finish_pants=True`; 0 = T-shirts only (the
behaviour of #107); without `TRYON_FINISH=r17` it does nothing. The job result `finish` is "r17" when any garment
got the finish (a pants-only outfit now reports "r17").
Gates, final image, 0 px each: outfits (30): production flags = "both", flags under `TRYON_FINISH_PANTS=0` =
"tshirt"; pants alone (#18, #48, #49, #51 x 6 = 24): production flags = the r17 call, flags under
`TRYON_FINISH_PANTS=0` = "off", flags under `TRYON_FINISH=off` = "off"; T-shirts alone (30): production flags =
the r17 call of #107, `TRYON_FINISH=off` = "off". New holes 0 in every run. Real `POST tryon/` through the worker
(`tools/tryon_check/post_path.py`, `GARMENTS=48,49,51,28`): 18 pants jobs + 3 T-shirt jobs done, all `finish: r17`.
Tests: `FinishWiringTests` (5). 390 backend tests, 78 vitest, tsc. **Not done:** shorts and white / black pants
are not measured; the demo results are not rebuilt.

### Pants under the T-shirt, round 18 (2026-11-16; in production, docs/09 #109)
Seen on the round 17c sheets: from the waist row to the T-shirt hem the pants were wider than an adapt MLS T-shirt
and showed beside it (the `parts` engine widens the T-shirt over the pants with `under`; MLS did not).
Keyword `render_tryon(pants_tuck=True)` (own default False; setting `TRYON_PANTS_TUCK`, default 1), MLS + adapt +
pants only, before the finish pass:
1. `drape_over_pants(shirt, pants alpha, axis)`: per side, row stretch k = (pants edge + 2 px) / shirt half width
   where the pants are wider, the hem's own rows (half width < 97 % of the side's median) ask for nothing, k held
   from its widest row down to the hem, Gaussian along y (sigma 6 rows), clipped to 1..1.35; one premultiplied
   `cv2.remap`; rows with k = 1 keep their bytes; coverage only grows.
2. `tuck_pants(pants, shirt alpha, mask, axis)`: pants px left / right of the T-shirt's torso run above its hem
   corner (10-row taper) are dropped unless within 3 px of the figure mask.

| outfit | runs | pants px beside the T-shirt, off | with pants_tuck | figure px uncovered |
|---|---|---|---|---|
| #28 + #51 | 6 | 25573 | 1273 | 0 |
| #43 + #48 | 6 | 19121 | 2618 | 0 |
| #40 + #49 | 6 | 12349 | 2468 | 0 |
| #44 + #18 (keep_shape) | 6 | 1375 | 1375 | 0 |
| #45 + #51 (keep_shape) | 6 | 8210 | 8210 | 0 |

Runner `tools/warp-benchmark/run_tuck18.py`, sheets `out/sheet_tuck18_<tshirt>_<pants>.png` (per avatar: off |
tuck), `out/table_tuck18.md`. **Not done:** keep_shape (the pants still show beside #45 on wide hips); the px left
are pants on the figure beside a T-shirt narrower than the hips; the stretch is not in the job result.

### keep_shape scale, round 19 (2026-11-16; in production, docs/09 #112)
keep_shape #44, #45 x 6 avatars, T-shirt alone, production flags; "shoulder" = before, "fit" = `keep_shape_scale`.

| metric (ranges over 12 renders) | shoulder | fit |
|---|---|---|
| scale / shoulder scale | 1.00 | 1.00-1.33 (#45 m-plus 1.00, #45 f-plus 1.33) |
| torso px not covered (shoulder..hip rows) | 0-10033 (8 renders > 0) | 0 (11 renders), 192 (#45 f-plus) |
| hem row - hip row, px | -42..+31 (8 renders above the hip) | +6..+80 (none above) |
| crotch row - hem row, px | 37..96 | 15..48; -34 on #45 f-plus (hem below the crotch) |
| skin outside the garment, shoulder..armpit rows, px | 0-1160 (f-plus 621, 1160) | 0-1 |
| garment top above the shoulder / arm, mean px per side | -4.5..29.0 | 1.4..34.0 |
| the same, max px | 4..41 | 5..66 (f-plus 63-66) |
| garment px over the background, shoulder..armpit rows | 1063-3872 | 1586-8644 (f-plus 8207, 8644) |

**Got worse with "fit":** the larger garment floats higher above the shoulders / arms and its sleeves stand
further out (last three rows), most on f-plus; the shoulder seam is not laid on the arm and the sleeves do not
follow the arm direction (not done: directions 2 and 3 of the keep_shape report). With pants: the pants beside the
T-shirt are gone on #44 x 6 and mostly on #45 (sheets). Sheets: `out/sheet_keep19_<tshirt>_<pants>.png` (per
avatar: shoulder | fit). Tests: `PantsTuckTests.test_keep_shape_scale_fit`, `TaskTests.test_mls_complete_tshirt`.

### Tube clip, round 20 (2026-11-16; in production, docs/09 #113)
Keyword `mls.tshirt_layer(tube_clip="armhole" | "arm")` (own default "armhole"), `render_tryon(mls_tube_clip=)`,
setting `TRYON_MLS_TUBE_CLIP` (default arm). In `tube_sleeves`, after the armhole-line clip: rows from the body
armpit row down, limit x = `arm_torso_boundary` on the touch rows and the crease x below; a tube px beyond the
limit + `TUBE_CLIP_EASE` (2 px) towards the torso is dropped when the MLS layer under it has alpha >= 250 (eroded
5 x 5), so nothing is uncovered. Report `tube[side]["clip_arm_px"]`.

| garment (as adapt) | runs | tube px clipped | new holes | px changed outside the sleeve band |
|---|---|---|---|---|
| #28 | 6 | 3825 | 0 | 0 |
| #40 | 6 | 2320 | 0 | 0 |
| #43 | 6 | 2711 | 0 | 0 |
| #45 | 6 | 4412 | 0 | 0 |
| #47 | 6 | 5320 | 0 | 0 |

Runner `tools/warp-benchmark/run_clip20.py`, sheets `out/sheet_clip20_<id>.png` (per avatar: armhole | arm),
`out/table_clip20.md`. The first version without the "solid fabric under it" condition uncovered 4 figure px on
one #47 render. Not done: see docs/09 #113.

### Pants fit, round 21 (2026-11-16; in production, docs/09 #114)
`warp.warp_pants_fit` (keyword `warp_pants(engine="fit")`, `render_tryon(pants_engine="fit")`, setting
`TRYON_PANTS_ENGINE`, default fit until docs/09 #116, now rows). Pants #18, #48, #49, #51 alone x 6 avatars, production flags
(`tools/warp-benchmark/run_pants21.py`):

| garment | engine | body px uncovered | new holes vs rows | outer edge kinks (sum) | thigh width / body, mean | warnings |
|---|---|---|---|---|---|---|
| #18 | rows | 6806 | - | 116 | 1.26 | 11 |
| #18 | fit | 6286 | 0 | 110 | 1.18 | 0 |
| #48 | rows | 6896 | - | 138 | 1.19 | 14 |
| #48 | fit | 6444 | 287 | 110 | 1.07 | 1 |
| #49 | rows | 6854 | - | 88 | 1.27 | 4 |
| #49 | fit | 6410 | 0 | 86 | 1.18 | 0 |
| #51 | rows | 6438 | - | 100 | 1.31 | 4 |
| #51 | fit | 6365 | 0 | 97 | 1.30 | 0 |

"body px uncovered" counts the same px in both engines (about 1050 per render: hands and fingers outside the arm
overlay mask), the difference between the engines is what matters. The 287 new-hole px of #48 all lie in the last
7-8 rows above the ankle on every avatar: the jeans' own hem slit ("rows" drew half the leg stretched over the
slit, "fit" draws the slit, the ankle shows through it). Warnings = distortion / width warnings of the render
(33 -> 1). Hip factor fx: #18 1.15-1.67, #48 1.18-1.70, #49 1.05-1.51, #51 1.00-1.32; the leg factor returns to
1.00 on every render. Sheets: `out/sheet_pants21_<id>.png` (the garment, then per avatar rows | fit),
`out/table_pants21.md`. Tests: `PantsTuckTests.test_pants_fit_engine_covers_the_legs_and_keeps_a_wide_leg_wide`,
`test_pants_leg_profile_is_smooth_and_above_the_need`. With a T-shirt (`run_tuck18.py`): figure px uncovered 0 / 30.

### Pants leftovers, round 22 (2026-11-16; in production, docs/09 #115)
Crotch fringe cleaning (`clean_crotch_gap`), outward-only edge smoothing (`_smooth_outward`), a slower hip taper,
a hem square to a leaning leg (`_tilt_hem`) and the open gap between the legs kept out of the hole filling; details
and numbers in docs/09 #115. `run_pants21.py` after round 22:

| garment | engine | body px uncovered | new holes vs rows | outer edge kinks (sum) | thigh width / body | warnings |
|---|---|---|---|---|---|---|
| #18 | fit | 6286 | 0 | 110 | 1.17 | 0 |
| #48 | fit | 6380 | 223 | 105 | 1.09 | 1 |
| #49 | fit | 6410 | 0 | 87 | 1.21 | 0 |
| #51 | fit | 6365 | 0 | 98 | 1.32 | 0 |

### Rows pants, one horizontal scale, round 24 (docs/09 #117, #118) - replaced by round 26
Round 23 (`smooth`) and round 24 (`fit_x`, its underlay, `hang_straight`; settings `TRYON_PANTS_FIT_X`,
`TRYON_PANTS_HANG`) were removed in round 26 (docs/09 #120, "Pants fit, round 26" above); so was the round 25
benchmark (`pants_top`, variants A-E), which was never in production.

### Pants fit, round 26: measurements (2026-11-20, docs/09 #120)
Diagnosis first (`tools/tryon_check/pants_diag.py`, read-only, 4 pants x 6 avatars, production flags):
1. **Belly bulge**: `warp.py` (e475f76, #118) widened the block to the garment's own width x `sx`, with `sx` taken
   from the thigh rows (up to 1.7 x `s`); before #118 it blended to the garment's own hip width x `s` (#59). It never
   followed the body.
2. **Edge pixels**: `remove_halo` ran BEFORE the warp and recoloured a 4 px ring from the nearest interior px
   (8b99250, round 2: ring `px` -> `2 * px`; kept for pants by 38c0517): each interior px was copied across the ring
   (vertical stripes at the hem, print smeared sideways along the legs). Large photos are prescaled to the final size
   before it, so the 6 px band lands 1:1; `fit_x` widened it by `sx`. No row was literally repeated (0 / 12 last rows
   in 24 renders); the hem stripes came from the ring.
3. **Centre seam**: the legs started at the garment's crotch mapped with `s` (19e8692c), 23-46 px above the body
   crotch, as two strips cut at the axis (8b99250) drawn over the block with their own mapping: colour jump at the
   axis 10-240 x the neighbouring columns in that band (block alone 0.5-4.7, source 0.9-1.8). The block itself
   centred the garment's span middle, not its crotch x, on the body.

Runner `tools/warp-benchmark/run_pants26.py` (MODE=before on the old code, then MODE=after; every pants in the DB x 6
avatars, and 5 outfits x 6 avatars; 54 renders). Sheets `out/pants26/sheet_<case>.png` (rows = avatars, before |
after), 3x crops for avatar 5 `out/pants26/crop_p<id>_{waist,leg,hem}.png`, table `out/pants26/table26.md`.

| measure (24 pants renders) | before | after |
|---|---|---|
| block px past the figure's torso run (sum per pants, 6 avatars) | #18 42 743, #48 51 869, #49 29 853, #51 32 930 | 7 600 each |
| largest row past the figure | 49-93 px | 10 px (3 % ease + px rounding) |
| first 10 % of the block (waistband corners) | 9-25 px | 4-8 px |
| colour jump at the axis / neighbours (source) | #49 0.4-3.2 (1.4), #48 1.7-5.5 (1.8) | #49 1.7-3.1, #48 3.8-4.8 (its own fly seam) |
| print share in the outer ring of the warp vs deep | #18 0.16 / 0.37 | 0.02 / 0.37 |
| pants px above the waist row | 0 | 0 |

Gates (after vs before, 54 renders): pants above the waist 0; figure px uncovered above the new hem 0-383 per render
(#48 240-348: its hem slit; the rest 1-2 px rows along the hem line and the ankles); below the new hem 343-2 853 per
render (the hem is on the ankle line now: length rule, not holes); new holes 20 px: 18 px in #47 + #51 on avatar 4 (a
background pocket between #47's hem "ear" corner and the narrower pants, the known #47 corner, T-shirt unchanged)
and 1 px in #49 on avatar 6 (the open gap between the legs). T-shirt regression fixtures pixel-identical; 229
`apps.tryon_engine` tests pass.

### Sized render, round 28 (2026-11-26, benchmark, NOT production, no decision)
Idea (owner): draw a T-shirt at its real size (cm, docs/11) on the body. Keyword
`mls.tshirt_layer(..., sized_scale=None)` (keep_shape path only; `render_tryon` never passes it; None = the output
before, fixtures green, `SizedScaleTests`). With `sized_scale=s`:
- s replaces the shoulder / "fit" scale, no drop; translation as before (shoulder-line centres).
- k = 0 on x and y for shoulder, armpit, chest, waist, hem: each target is the aligned real-size point (no hem rule).
- Side floor of round 10 (landmark mode) on armpit / chest / waist / hem x, applied after the collar shift
  (`mls.sized_floor`), plus the round 10 second stage.
- Collar (owner): the whole garment moves down so the collar sits on the regular collar row (`keep_neck_dy`, #121);
  the shoulder targets are NOT bound to the body's shoulder row.
- Cuffs: arm direction from the aligned shoulder point, length and width = the garment's own x s.
- `info["sized"]`: s, neck_dy, floor_moved, floor_dx_px, hem_y, body_hem_y, shoulder_x.

Runner `tools/warp-benchmark/run_sized.py` (GARMENTS = size clones, PPC = chest | shoulder | length): production
render_tryon with keep_shape and production flags, the layer patched in the runner only. body_ppc = figure px /
height_cm; garment_ppc = chest span / chest_width, shoulder span / shoulder_width, (hem.y - collar.y) / length.
Data: #110 (S: chest 43, shoulder 36, length 61.5), #111 (M: 46 / 37.5 / 63.5), #112 (XL: 52 / 40 / 68), one photo
(Uniqlo crew, ghost-mannequin product shot, not a flat lay), 6 avatars.

garment_ppc (px / cm): chest 11.49 / 10.74 / 9.50, shoulder 16.47 / 15.81 / 14.83, length 16.85 / 16.32 / 15.24;
spread 46.6 / 51.9 / 60.4 %. On this photo the chest landmark span is 494 px, the shoulder span 593 px (the flat chart
says chest 43 > shoulder 36): the visible front of a rounded torso is about 0.7 x its flat width; shoulder and
length agree within 2 %.

| PPC | size | seam width on body cm | hem vs body hem row cm | neck dy px | floor moved pairs | uncovered px | excess px | fold max |
|---|---|---|---|---|---|---|---|---|
| chest | S / M / XL | 51.6 / 55.2 / 62.4 | +26.5..+32.9 / +32.7..+39.2 / +45.3..+51.7 | 21-43 | 0-4 | 3756-8472 | 15014-120497 | 0.0070 |
| shoulder | S / M / XL | 36.0 / 37.5 / 40.0 | -0.7..+5.6 / +1.7..+8.2 / +6.0..+12.6 | 3-17 | 0-6 | 2062-13518 | 0-11399 | 0.0073 |

Growth S -> XL per avatar (PPC=shoulder): hem +43.6..+46.7 px = +6.7..+7.1 cm (chart length +6.5 cm), seam width
+25.8..+26.6 px = +4.0 cm (chart +4.0 cm), each seam 12.9-13.3 px out per side. PPC=chest: hem +18.8..+19.0 cm,
seam width +10.8 cm (the whole photo scaled by the chest ratio 52 / 43).
Problems seen on the sheets and 2x crops, PPC=shoulder: skin and the grey tank on top of the shoulders between
the collar and the sleeve, every size, every avatar (largest on av3, av6, smallest on av1 / av4 XL; the real seam
line is narrower than the body's shoulders, which the shoulder targets are no longer bound to: uncovered
6007-13518 px on av3 / av6, floor moved 6 pairs up to 211.5 px); small round fabric knobs at the armpit / inner
cuff (av1, av2, av3, av5, av6 on S and M, fewer on XL); a grey strip between the sleeve underside and the torso
below the armpit (av2 S, av6 S / M); the sleeve hem cuts straight across the arm and the sleeves stand out
straight from the seam (MLS sleeves, keep_shape path, no tube); grey tank visible at the neck where the collar
moved down (av2, av3, av5 every size, av1 XL; not on av4, av6); XL hem corners flare slightly outward (av5, av6).
PPC=chest: every size about 1.4x its chart size, a dress (hem +26.5..+51.7 cm below the body hem row, mid-thigh
to knee; seam line 51.6-62.4 cm for a 36-40 cm chart); sleeves reach the elbow and stand out wide, puffed on the
female avatars (av4, av5); a large grey tank band at the neck on every avatar (neck dy 21-43 px); on XL the torso
side edge runs over the forearm with a stepped edge and round knobs at the sleeve hem (av4); excess 15014-120497
px outside the figure. Runtime 0.32-0.46 s (PPC=shoulder), 0.30-0.43 s (PPC=chest).
Outputs (gitignored): `tools/warp-benchmark/out/sized_chest/`, `tools/warp-benchmark/out/sized_shoulder/`.

### Sized render, round 29 (2026-11-26, benchmark, NOT production, no decision)
Owner changes after round 28 (all keyword-only on the sized path; `sized_scale=None` stays pixel-identical, the r7 /
r10 / neck-hole / keep_neck fixtures pass; `render_tryon` passes neither `sized_scale` nor `sized_seam_inset`):
- PPC: garment_ppc from the ARMPIT span / chest_width (chart chest = armpit to armpit), shoulder span /
  shoulder_width, (hem.y - collar.y) / length; runner `PPC=median` (default, the median of the three) | armpit |
  shoulder | length; a source more than 10 % from the median is a warning naming it (`ppc_warning`).
- Seam floor: shoulder x targets = max(real seam, body shoulder point - `sized_seam_inset`) (left mirrored);
  `SHOULDER_SEAM_INSET` 0 px, runner `INSET=4` to compare; a larger size still moves the seam out.
- Sleeves: the adapt (round 7) cuff rule, shared code `mls._cuffs_on_arm` (adapt output unchanged): cuff on the arm
  centre line, perpendicular to the arm, width min(real cuff width x s, arm width x `CUFF_ARM_EASE`), mid-sleeve
  pairs, cuff_mid (variant C); only the length is real: cuff middle at |cuff mid - shoulder point| x s from the
  seam target, along the arm.
- Collar: (a) kept; with source="avatar" and the avatar image (runner) the shift is capped so the front neckline
  point (neck_c) never goes below the avatar's own top edge on the neck centre column (`mls.avatar_top_edge`, first
  non-skin row below neck.y); source="body": no cap. `info["sized"]`: neck_dy_wanted, neck_dy, neck_cap (none | tank
  | no_base), avatar_top_edge_y, seam_floor_moved.

Data: #110 (S), #111 (M), #112 (XL), 6 avatars. garment_ppc armpit / shoulder / length (spread): S 11.98 / 16.47 /
16.85 (40.7 %), M 11.20 / 15.81 / 16.32 (45.7 %), XL 9.90 / 14.83 / 15.24 (53.8 %); warning on all three: armpit
-27.3 / -29.2 / -33.2 % from the median (the median is the shoulder value).

| run | seam width on body cm (S..XL) | hem vs body hem row cm | hem S -> XL | collar dy used / wanted (cap) | seam floor | side floor pairs (max dx px) | uncovered px | excess px | fold max | runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| median, inset 0 | av1 38.5 -> 40.0, av2 41.9, av3 46.7, av4 36.0 -> 40.0, av5 41.6, av6 39.9 -> 40.0 | -1.5..+11.8 | +6.3..+6.9 cm | 0 / 3-11 (tank) on av1, av2, av3, av5; 12-13 / 12-17 on av4; 12-16 / 12-16 (none) on av6 | 0-2 | 0-6 (211.5) | 1020-9574 | 0-7829 | 0.0032 | 0.39-0.63 |
| armpit, inset 0 | 49.5 / 53.0 / 59.9 | +19.7..+41.2 | +15.2..+16.3 cm | 0-15 / 18-40 (tank) | 0 | 0-4 (58.0) | 1323-3011 | 6268-98361 | 0.0189 | 0.32-0.44 |
| median, inset 4 | as inset 0 minus 8 px where the floor holds (av2 263, av3 294, av5 261 px) | as inset 0 | +6.3..+6.9 cm | as inset 0 | 0-2 | as inset 0 | 1024-9828 | 0-7829 | - | - |

Per avatar, median inset 0, S -> XL: hem +40.6 px (+6.3 cm) on av1-av5, +44.6 px (+6.9 cm) on av6 (chart +6.5 cm);
seam width +9.6 px / +1.5 cm (av1), +26.6 px / +4.0 cm (av4, chart +4.0), +0.4 px (av6), 0 on av2, av3, av5 (the
body shoulders, 41.6-46.7 cm, are wider than the XL seam, 40 cm: the floor holds every size); uncovered S -> XL
2010 -> 1075 (av1), 2707 -> 1222 (av2), 9317 -> 4306 (av3), 2374 -> 2022 (av4), 2136 -> 1020 (av5), 9574 -> 7468 (av6).

Remaining problems (median, inset 0, sheets + 2x crops of all 6 avatars): skin and the grey tank on top of the
shoulders between the collar and the sleeve on the plus avatars (av3, av6, every size) and a sliver on av5 S: the seam
floor holds the width but the garment's straight shoulder line stays below the body's sloped shoulder top (k = 0 on
y), and on av6 the uncapped 12-16 px collar shift lowers it further (no tank edge found there); the sleeves balloon
into a puff with a gathered / ruffled cuff edge (av4, av5, av1 XL): the cuff is capped to the arm width while the
sleeve body keeps its real width; the knobs remain at the inner cuff (av5 S / M, av6 S / M / XL) and the cuff edge is
ruffled on av5 XL; the grey tank still shows inside the neckline on av2, av5 (every size) with the shift capped to 0:
the cap measures from the neck_c landmark point, the neckline hole polygon opens lower than it; a grey strip between
the sleeve underside and the torso below the armpit (av6 S / M); the seam does not grow with the size on avatars whose
shoulders are wider than the XL seam (av2, av3, av5). PPC=armpit: every size about 1.37x its chart size again (a
dress: hem +19.7..+41.2 cm, seam 49.5-59.9 cm for a 36-40 cm chart, excess up to 98361 px).
Outputs (gitignored): `tools/warp-benchmark/out/sized_median_inset0/`, `sized_armpit_inset0/`, `sized_median_inset4/`.

### Sized render, round 30 (2026-11-26, benchmark, NOT production, no decision)
Owner review of round 29: the size difference is visible and correct; two defects fixed, plan B column added.
- Shoulders rest on the body (`mls.shoulder_rest`, keyword `sized_shoulder_rest=True`; False = round 29), after the
  collar shift: the shoulder targets' y never below the body shoulder row (up allowed); per side a slope pair from
  the garment's top edge at 50 % between the collar edge and the shoulder point to (aligned x, body top edge -
  `SHOULDER_SLOPE_LIFT` 3 px), added only when the aligned point lands below that target.
- Sleeve cap: sized cuff width = min(real cuff x s, arm width across the arm x `sized_sleeve_ratio`, default
  `SLEEVE_MAX_ARM_RATIO` 1.35); `_cuffs_on_arm(cap_ratio=CUFF_ARM_EASE)` keeps adapt unchanged; `info["sized"]["cuff"]`.
- Plan B (runner only, no engine change): the production adapt render with the T-shirt layer changed before the
  compositor: rows below the chest target row remapped so the hem lands on collar row + real length x body_ppc;
  from the armpit row down the torso run (alpha run through the axis) scaled around the axis by
  f = max(1, 2 x chest_width / body chest), ramped over 20 rows.
Runner `run_sized.py` (`SLEEVE_RATIO`, `SHOULDER_REST`); shoulder_top_skin_px = the round 8b band anchored on the body
shoulder points (the same box in every cell), measured on each sized cell rendered with and without the shoulder rest.
Data #110 S / #111 M / #112 XL, 6 avatars, PPC=median, inset 0.

shoulder_top_skin_px round 29 -> round 30 (S / M / XL), SLEEVE_RATIO 1.35:
| avatar | S | M | XL | slope pairs (S / M / XL) | seam y floored |
|---|---|---|---|---|---|
| av1 male slim | 828 -> 828 | 883 -> 883 | 1011 -> 1011 | 0 / 0 / 0 | 0 |
| av2 male average | 1004 -> 960 | 925 -> 925 | 1067 -> 1067 | 2 / 0 / 0 | 0 |
| av3 male plus | 1007 -> 812 | 946 -> 816 | 795 -> 793 | 2 / 2 / 1 | 0 |
| av4 female slim | 1583 -> 1169 | 1578 -> 1247 | 1432 -> 1372 | 2 / 1 / 0 | 2 / 2 / 2 |
| av5 female average | 1004 -> 1004 | 999 -> 999 | 1103 -> 1103 | 0 / 0 / 0 | 0 |
| av6 female plus | 1650 -> 983 | 1837 -> 1086 | 1978 -> 1231 | 2 / 2 / 2 | 2 / 2 / 2 |

Cuff / arm width: 1.35 (the cap) on av1, av2, av4, av5 every size; av3 1.19-1.34 and av6 1.17-1.32 (the real cuff is
narrower than the cap). SLEEVE_RATIO 1.2 / 1.5: the ratios follow the cap (av2 1.36-1.50 at 1.5); shoulder top skin
within 12 px of 1.35; uncovered within 220 px (av6 XL 6501 at 1.2), excess within 300 px of 1.35 (e.g. av1 S uncovered 1982 / 1947 / 1925,
excess 2243 / 2368 / 2543 at 1.2 / 1.35 / 1.5).

| column | hem vs body hem row cm | hem S -> XL | width | uncovered px | excess px | shoulder top skin |
|---|---|---|---|---|---|---|
| sized (1.35) | -1.5..+11.8 | +6.3..+6.9 cm | seam 36.0-46.7 cm (floor holds on av2, av3, av5) | 987-9460 | 0-8343 | 793-1372 |
| plan B | S -4.8..+2.4, XL +1.7..+8.9 | +6.5 cm (42.0-43.3 px) | f S 1.0 (av4 1.049), XL 1.0 (av3, av6), 1.061 (av2), 1.156 (av1, av5), 1.268 (av4); widened by up to 75 px | 1185-11044 | 923-11669 | 559-1055 (the adapt render's) |
Fold max 0.0032 (sized), runtime 0.33-0.51 s per sized render.

Remaining problems (sheet + 2x crops, SLEEVE_RATIO 1.35): a slanted skin strip on the outer deltoid between the
garment's top edge and the sleeve on the plus avatars (av6 every size, smallest on XL; av3 S / M) and a sliver at the
left shoulder top on av4 S and av5 S: the slope pair only acts at 50 % between the collar and the seam, the skin left
is outside the seam point, where the body silhouette (deltoid) is wider than the floored seam; av1 and av5 got no
slope pair (their aligned top edge is already above the body edge - 3 px) and their skin is unchanged; a little grey
tank at the shoulder tops near the neck on av6 S / M; the sleeves still balloon on av5 every size and flare out like
wings on av4 S / M (the cap makes the cuff wider, the sleeve body between the seam and the cuff stays a puff); the
XL right cuff of av5 is ruffled with knobs; the knobs at the inner cuff remain on av6 S / M; the grey tank still
shows inside the neckline on av2 and av5 (collar shift capped to 0, the hole polygon opens below neck_c). Plan B: on
the widened XL (av1, av4, av5) the torso steps out under the sleeves at the armpit row and the sleeve bottoms are cut
flat where the torso run starts (at that row the sleeve is part of the torso run and is scaled with it); the plan B
shoulders and sleeves are the adapt render's (no size change there).
Outputs (gitignored): `tools/warp-benchmark/out/sized_median_inset0_ratio1.35_rest1/`, `..._ratio1.2_rest1/`,
`..._ratio1.5_rest1/`.

### Sized render, round 31 (2026-11-27, benchmark, NOT production, no decision)
Owner review of round 30: the sized path is better than plan B, the sleeves are bad (bell / wing shapes). Plan B is
dropped from the runner.
Cause (pairs dumped on av4 / av5 / av6, S and XL): the sized armpit target is the real-size aligned point, and the
flat garment's armhole is deep: on av4 S it lands at y 388 against the body armpit row 323, next to cuff_in (195, 383),
so the sleeve has no underside and fans out from the shoulder; and the cuffs were placed before the collar shift
(neck_dy 12-16 px moved them down, off the arm centre line) and the shoulder rest.
- `mls.tshirt_layer(sized_sleeve="r30" | "adapt")`, default "r30" (= round 30, pixel-identical; render_tryon never
  passes it). "adapt" (`mls.sized_adapt_sleeves`), after the collar shift, the shoulder rest and the side floor:
  armpit target as production adapt (body armpit row, underarm torso edge + SIDE_EASE, x floored); cuff_* / smid_* /
  cuff_mid set again by `_cuffs_on_arm` from the FINAL shoulder targets: sleeve length = garment shoulder point -> cuff
  middle x s along the arm direction, cuff width = min(real x s, arm x SLEEVE_MAX_ARM_RATIO 1.35); arm centre line,
  perpendicular cuff, smid pairs, `_validate_fitted` crossing clamp, cuff_mid for variant C. Torso, shoulders
  (round 30 rest + slope pair), collar, hem and side floor unchanged.
- Ablation (prototype, av3-av6, S / XL): "adapt" without the armpit move (`mls.SIZED_SLEEVE_ARMPIT = False`) makes the
  wings larger; the armpit move is what gives the sleeve its underside.
Runner `run_sized.py` (`SLEEVE_VARIANT` r7 | C, `CROP_AVATARS`): columns current adapt | S M XL round 30 (production
variant C) | S M XL round 31 | XL round 31 C; every size labelled with its verdict and rendered (a short-lived X
placeholder for "mos emas" was removed again in round 32; the totals below have every cell).
Metrics: arm_band_skin_px (figure px not covered, outward of the body armpit x, from the round 8b band top down to
the cell's cuff line), cuff_wave_px (drawn sleeve end along the arm at 15 points across the cuff, max - min offset),
gap / excess px, fold, cuff / arm ratio, sleeve length shoulder target -> cuff middle.
Data #110 S / #111 M / #112 XL, 6 avatars, PPC=median, ratio 1.35.

Totals over the 6 avatars (arm band skin L + R, cuff wave L + R):
| column | arm band skin | cuff wave | shoulder top skin | gap | excess | max fold |
|---|---|---|---|---|---|---|
| round 30 S / M / XL | 3171 / 2445 / 1516 | 150 / 153 / 141 | 5756 / 5956 / 6577 | 27019 / 20832 / 15864 | 7506 / 11402 / 22048 | 0.0032 / 0.0023 / 0.0031 |
| round 31 r7 S / M / XL | 5415 / 4634 / 3477 | 104 / 104 / 93 | 5159 / 5429 / 6105 | 32078 / 25607 / 20256 | 6163 / 8976 / 16608 | 0.0050 / 0.0058 / 0.0075 |
| round 31 C S / M / XL | 1953 / 1383 / 710 | 74 / 71 / 62 | 5120 / 5406 / 6111 | 28667 / 22420 / 17584 | 5999 / 8557 / 15504 | 0.0057 / 0.0068 / 0.0084 |

Per avatar, arm band skin round 30 -> round 31 C (S, XL): av1 349 -> 286, 98 -> 46; av2 433 -> 338, 214 -> 157;
av3 643 -> 320, 362 -> 121; av4 288 -> 167, 16 -> 11; av5 212 -> 168, 28 -> 30; av6 1246 -> 674, 798 -> 345.
Sleeve length: round 31 = 17.5-18.0 cm (S), 18.2-18.7 (M), 19.5-20.0 (XL) from the shoulder target, the same in r7
and C (round 30 measured the same way on its own targets: 17.5-19.6 / 18.3-20.5 / 19.5-22.0, the collar shift made
it longer). #110's chart sleeve_length 34.5 cm is not comparable: it matches centre back -> cuff (half the shoulder
width 18 + 17.7 = 35.7), not shoulder seam -> cuff; #111 / #112 have no sleeve_length.
Cuff / arm ratio unchanged (1.35 on av1, av2, av4, av5; av3 1.19-1.34, av6 1.17-1.32). Runtime 0.44-0.52 s.

Reading: variant r7 is worse than round 30 (its smid_out sits on the arm centre + ease, not on the deltoid edge, so a
slanted skin strip opens on the outer upper arm on every avatar); variant C (smid_out from the deltoid edge, cuff_mid)
is better on every size: arm band skin -38 / -43 / -53 %, cuff wave -51 / -54 / -56 %, excess -20 / -25 / -30 %,
shoulder top skin -11 / -9 / -7 %. Sleeves now hang along the arm on av4 / av5 (no wings), the knobs at the inner
cuff are gone on av4 / av5 / av6 S.
Remaining problems: gap +6 / +8 / +11 % (C): the armpit target on the body armpit row leaves a few uncovered px at the
torso side under the sleeve (light grey tank / background slivers at the inner cuff on av5); a slight bulb at the
sleeve end (the cuff at 1.35 x the arm, the mid-sleeve at 1.1); av6 still 286 / 59 px of deltoid skin on XL (674 on S);
fold up to 0.0084 (round 30 0.0032), still < 1 %; the grey tank inside the neckline on av2 / av5 (round 30, unchanged).
Outputs (gitignored): `tools/warp-benchmark/out/sized31_median_ratio1.35_r7/`, `..._C/` (sheet_sized.png,
crop_sleeves_av4.png, crop_sleeves_av5.png, table_sized.md, results_sized.json).

### Plan B sleeve split + hem clamp, round 32 (2026-11-27, benchmark, runner only, NOT production, no decision)
Owner review of the round 30 sheet: every plan B cell with width x1.0 looks clean, every cell with a larger factor has
broken sleeves, worse as the factor grows (av4 XL x1.268 worst): the torso width scaling is the only cause (from the
armpit row the alpha run through the axis was scaled, and below the armpit the sleeve is part of that run). Owner
2026-11-27: every size is rendered on every sheet, "mos emas" included (labelled, no fit gate; the round 31 X
placeholders are removed).
Runner `run_sized.py PLAN_B=1` (no engine change): columns current adapt | sized round 31 C S / M / XL | plan B S /
M / XL (`compare_sized_planB.png`); `planB_sleeve_check.png`: per avatar, the 2x shoulders + sleeves of the x1.0 cell
(av4 has none: the production adapt render, the same layer with factor 1) | its widest plan B cell in round 30 /
split / overlay. Three plan B modes:
- round 30 (before);
- split (the approved plan): per row the torso between the body torso edges (`mls.torso_side_edges`, the arm/torso
  boundary while the arm touches) is scaled around the axis, the px outward of them shifted by the distance that edge
  moved. Fails: the sleeve spans the armpit row and the factor ramps in below it, so the sleeve part above the armpit
  stays and the part below moves out by the full shift: the ramp skew = 2.5-30.6 px over the 20 ramp rows (L / R:
  av1 XL 17.6 / 18.4, av4 M 13.9 / 13.7, av4 XL 30.6 / 30.0, av5 XL 19.8 / 18.8), the sleeve is torn at the
  armpit row;
- overlay: the sleeves (px outward of the body torso edges, rows above the lowest adapt cuff target +
  `CUFF_MARGIN` 10) are cut out, the torso alone is widened around the axis, the sleeves are put back on top unchanged
  (shift 0: the shoulders and sleeves are the adapt render's, as in round 30). Used in `compare_sized_planB.png`.
Both fixed modes: hem clamp (below) and the vertical stretch starts below the sleeve bottom (max(chest target row,
lowest cuff target + 10)), so the sleeves keep their rows.
Hem (item 3): "hem cm" = (plan B hem row - the body hem-rule row) / body px per cm, the hem-rule row is where the
production adapt render puts the hem (its hem targets, 0.0 cm on every avatar); negative = the real length puts the
hem that much above it, shorter than production, the shorts' waistband / underwear shows. Rule: the plan B hem is never
above the adapt hem; T-shirts have no length zone in `apps/sizing` (chest and shoulder only), so no size is "mos emas"
for length and the clamp always applies. Clamped: av2 S -2.1 -> 0.0, M -0.1 -> 0.0; av3 S -4.8 -> 0.0, M -2.8 -> 0.0;
av5 S -0.9 -> 0.0; av6 S -3.2 -> 0.0, M -1.2 -> 0.0; every other cell unchanged (+1.1 .. +8.9 cm).
Sleeve shape diff = per side min over a constant dx of |x1.0 sleeve XOR cell sleeve shifted back by dx| (rows body
shoulder - 10 .. sleeve bottom, outward of the torso edge; for round 30 / split the edge line moves with the torso
edge), summed over L + R. Lost px = figure px from the chest row down covered by the adapt render and not by plan B.

| avatar | size | verdict | factor | hem cm before -> after (adapt) | sleeve diff px round 30 / split / overlay | lost px round 30 / split / overlay |
|---|---|---|---|---|---|---|
| av1 | S | mos emas | 1.0 | +1.5 -> +1.5 (0.0) | - (x1.0) | 58 / 52 / 52 |
| av1 | M | ok | 1.022 | +3.5 -> +3.5 | 306 / 197 / 26 | 51 / 17 / 17 |
| av1 | XL | ok | 1.156 | +8.0 -> +8.0 | 1807 / 1364 / 210 | 0 / 0 / 0 |
| av2 | S | mos emas | 1.0 | -2.1 -> 0.0 | - | 3145 / 0 / 0 |
| av2 | M | mos emas | 1.0 | -0.1 -> 0.0 | - | 34 / 0 / 0 |
| av2 | XL | ok | 1.061 | +4.4 -> +4.4 | 776 / 641 / 102 | 0 / 0 / 0 |
| av3 | S | mos emas | 1.0 | -4.8 -> 0.0 | - | 8594 / 0 / 0 |
| av3 | M | mos emas | 1.0 | -2.8 -> 0.0 | - | 4962 / 0 / 0 |
| av3 | XL | mos emas | 1.0 | +1.7 -> +1.7 | - | 62 / 57 / 57 |
| av4 | S | ok | 1.049 | +2.4 -> +2.4 | 767 / 563 / 56 | 0 / 0 / 0 |
| av4 | M | ok | 1.122 | +4.4 -> +4.4 | 1893 / 1444 / 153 | 0 / 0 / 0 |
| av4 | XL | katta | 1.268 | +8.9 -> +8.9 | 4167 / 3111 / 352 | 0 / 0 / 0 |
| av5 | S | mos emas | 1.0 | -0.9 -> 0.0 | - | 1457 / 0 / 0 |
| av5 | M | mos emas | 1.022 | +1.1 -> +1.1 | 210 / 181 / 32 | 0 / 0 / 0 |
| av5 | XL | ok | 1.156 | +5.6 -> +5.6 | 1764 / 1241 / 245 | 0 / 0 / 0 |
| av6 | S | mos emas | 1.0 | -3.2 -> 0.0 | - | 6426 / 0 / 0 |
| av6 | M | mos emas | 1.0 | -1.2 -> 0.0 | - | 2444 / 0 / 0 |
| av6 | XL | ok | 1.0 | +3.3 -> +3.3 | - | 759 / 759 / 759 |

Sleeve diff, sum over the 8 widened cells: round 30 11690, split 8742 (-25 %), overlay 1176 (-90 %); overlay per
cell 26-352 px (the widened torso showing under the arm between the sleeve and the torso, rows armpit .. sleeve
bottom). Lost px after the clamp: 0 on every widened cell; 17-57 px on av1 S / M and av3 XL and 759 on av6 XL
(x1.0, hem +3.3 cm: not the hem; the vertical stretch moves the side contour below the sleeves; also in round 30).
Remaining (overlay): a small step where the widened torso comes out from under the sleeve's inner cuff corner (av4
XL, av5 XL); the shoulders are not widened with the torso (adapt seam), so on x1.268 the sleeve sits on a torso
wider than its own armhole.
Outputs (gitignored): `tools/warp-benchmark/out/sized32_planB_median/` (compare_sized_planB.png,
planB_sleeve_check.png, table_planB.md, results_planB.json).

### Sized render, round 33: sleeve along the arm (2026-11-30, benchmark, NOT production; docs/09 #131)
Owner 2026-11-30: the sized C path is chosen over plan B; the sleeves must change (puff / bell at the sleeve end);
option 3 (redraw the sleeve along the arm, cuff perpendicular to the arm) with the REAL sleeve length.
Cause of the puff: on the sized (keep_shape) path the sleeve is warped by the single MLS field (`sleeve_mode="mls"`),
which only moves points: between the shoulder and the cuff targets the field bulges the sleeve.
- `mls.tshirt_layer(sized_sleeve="arm")` (default "r30", pixel-identical; render_tryon never passes it; without
  `sized_scale` it is ignored): the round 31 pairs (`sized_adapt_sleeves`: armpit on the body armpit row, cuffs on
  the arm centre line, real length x s from the final shoulder target, width min(real x s, arm x 1.35)), then the
  sleeve is redrawn by `tube_sleeves` with the production adapt tube config (`mls.SIZED_ARM_TUBE`: tube,
  tube_arm finished, cuff hem, fringe drop, clip arm; docs/09 #105, #106, #113). No new geometry code: the tube is
  a strip along the body sleeve axis (armhole -> cuff), cuff segment perpendicular to it.
- Tests: `SizedScaleTests.test_sized_sleeve_arm_redraws_the_sleeve_along_the_arm` (same pairs as round 31, tube on
  both sides, drawn cuff = tube cuff, perpendicular to the axis within 2 %, cuff middle at real length x s along the
  arm, rtol 5 %), `test_sized_sleeve_arm_needs_sized_scale`.
Runner `run_sized.py ARM=1` (run `sized33_arm_<PPC>_<VARIANT>`): columns current adapt | round 31 S M XL | round 33
S M XL; crops round 31 | round 33. Gate "new holes vs r31": figure px covered by round 31 and not by round 33,
excluding the hands overlay and the arm past the round 33 cuff line (arm side of `torso_side_edges` from the armpit
row, armpit x above; the arm below a sleeve is never a hole, as round 14).
Data #110 S / #111 M / #112 XL, 6 avatars, PPC=median, variant C.

| column | arm band skin | cuff wave | shoulder top skin | gap | excess | max fold | runtime s | new holes vs r31 |
|---|---|---|---|---|---|---|---|---|
| round 31 C S / M / XL | 1953 / 1383 / 710 | 74 / 71 / 62 | 5120 / 5406 / 6111 | 28667 / 22420 / 17584 | 5999 / 8557 / 15504 | 0.0057 / 0.0068 / 0.0084 | 0.45-0.49 | - |
| round 33 S / M / XL | 371 / 262 / 186 | 57 / 51 / 58 | 5064 / 5386 / 6108 | 27480 / 21732 / 17431 | 3942 / 5645 / 10739 | 0.0083 / 0.0091 / 0.0098 | 0.92-0.94 | 149 / 115 / 47 |

Arm band skin -81 / -81 / -74 %, excess -34 / -34 / -31 %, gap -4 / -3 / -1 %. Per avatar (S, L + R): av1 286 -> 46,
av2 338 -> 35, av3 320 -> 71, av4 167 -> 44, av5 168 -> 104, av6 674 -> 71 (av6 cuff wave 32 -> 9). Worse: av5 XL
30 -> 37, cuff wave +1..+5 on av1 / av3; fold up to 0.0098 (< 1 %); runtime x2 (0.45 -> 0.93 s, the tube).
Gate: 0-2 px on av1-av5; av6 147 / 115 / 42 px = a 1-3 px column on the arm/torso boundary itself (x 186-188 and
416-419, rows 371-391, below the cuff line), arm skin against the torso fabric, not visible at 6x; round 31 covered
it with the bulging sleeve. Cause: the tube clears the MLS sleeve px below its cuff outward of the body armhole line,
and on av6 that line runs 1-3 px inside the torso edge there. **Owner 2026-11-30: accepted** (docs/09 #131; no change
in `tube_sleeves`). Speed after docs/09 #132: 0.62-0.65 s per sized render.
Other open: tiny light specks at the inner cuff corner (av5 crop), the cuff end of av3.
Outputs (gitignored): `tools/warp-benchmark/out/sized33_arm_median_C/` (sheet_sized.png, crop_sleeves_av4.png,
crop_sleeves_av5.png, table_sized.md, results_sized.json).

### Shoulder lift, round 34b (2026-11-30; production #136, replaced by round 34d, #137)
Problem: in the sized render the T-shirt's top edge between the collar and the body shoulder point sits 5-21 px
below the figure's top edge (skin triangles on the shoulders, worst on own body 24). Nearly all of it is inside the
shoulder point (outside it 0-11 px in total).
Round 34 (removed): more slope pairs in `shoulder_rest` at 25 / 50 / 75 / 90 % (and 4 subsets). Gap only
-10..-13 % (3570 -> 3103-3230), new holes 929-1746, collar box diff 59-82 k px, fold +541..+1597: the extra MLS
pairs move the whole field.
Round 34b: `mls.shoulder_lift` (keyword `tshirt_layer(sized_shoulder_lift="r34b")`, default "off" = pixel-identical)
on the final layer: per column from the collar target (exclusive) out to the shoulder point + 10 px, when the figure
top is 1..30 px above the garment top and the 12 px below it are solid, that band is stretched up to the figure top
- 3 px (line smoothed, sigma 3 px). Only adds px. `run_shoulder34b.py` on #110-#113 x 6 avatars + body 24 (28 cells):
gap 3223 -> 2 px (av3 #113 1 + 1), new holes 0, collar box diff 0, fold 15656 -> 15656; 0-136 columns raised per
side, at most 17 px. Seen: the raised edge is slightly jagged on av3 (left) and av4 (right).

### Shoulder lift, rounds 34c / 34d (2026-12-01; r34d in production, docs/09 #137)
Problem: the 34b edge alternates 1-3 px (saw teeth) where the garment top flips between level with the figure (not
lifted) and 1 px below it (lifted to figure - 3 px): av3 #113 left 251, 250, 251, 249, 250 ... Round 34c: also lift
gap 0 columns: teeth 371 -> 319 but av6 #110 8 -> 13 / 1 -> 12 (new steps where a neighbour fails the band test);
removed. Round 34d (`mls.shoulder_lift(mode="r34d")`, `_lift_r34d`): one line per side = the figure top - 3 px,
gaps interpolated, Gaussian sigma 3, at least 1 px above the figure; a column whose solid top lies below the line
(by <= 33 px) is stretched up to it (same band stretch as 34b), the others keep their top. Teeth = columns where the
second difference of the top edge is > 1 px (shoulder point - 12 px to the collar target). #110-#113 x 6 avatars +
body 24: teeth 371 -> 170, new holes 0, collar box diff 0, fold unchanged, gap 2 -> 0. `run_shoulder34c.py`.

### Sized render in production (2026-11-30; docs/09 #134)
Round 33 is wired: `tasks._do_warp` -> `mls.sized_scale_for` -> `render_tryon(sized_scale=)` for every T-shirt with
`sizes` (no setting). Same call as `run_sized.py ARM=1 SLEEVE_VARIANT=C`: 0 px on 18 / 18 (layer + final image).
Fallbacks: tube skipped -> round 31 sleeves; no height -> as before + `sized_skipped`.

### Speed, 2026-11-30 (production, pixel-identical; docs/09 #132)
Team lead: renders are slow. Measured on the production path (render_tryon with the worker flags, 6 avatars x
T-shirts 28 / 43 / 40 adapt, 45 keep_shape, pants 18 / 49, outfit 28 + 18, round 33 sized #111 = 48 cases):
`tools/tryon_check/speed_check.py` (MODE=save | compare: final images bit-equal, median of 3 renders, the memo
cleared before each timed render).
- `mls_rigid_inverse`: every weighted sum as one product w @ A (identities sum w (p - p*).(q - q*) = sum w p.q -
  W p*.q*, same for the cross product): 7-8x faster per solve, values within ~1e-11 px.
- `tube_sleeves`: the strip triangles are drawn in order into one int32 label image and the maps filled once from
  the per-triangle `cv2.getAffineTransform` matrices (was ~1600 Python iterations per sleeve).
- `warp.memo`: `find_arms` and `mls.torso_side_edges` computed once per mask content + arguments (deep copies out).
- Body uploads reuse one `u2net_human_seg` session per process (`apps.avatars.prep.body_session`; before, every
  upload loaded the model: 0.3-0.9 s each).
| case (mean of 6 avatars) | before s | after s |
|---|---|---|
| T-shirt adapt | 2.45 | 1.29 |
| T-shirt + pants | 2.72 | 1.56 |
| T-shirt keep_shape | 0.31 | 0.25 |
| sized round 33 | 0.90 | 0.65 |
| pants | 0.42 | 0.42 |
Total 72.68 -> 42.9 s, 0 / 48 cases with a pixel diff.
Round 12b last guard (the whole T-shirt layer rendered a second time with the landmark floor): ~0.53 s of the 1.29 s.
`tshirt_layer(last_guard="full" | "fast" | "both" | "off")`, default "full" (= before; render_tryon never passes
it). Measured on 48 adapt MLS renders: "full" patches 65 layer px in 19 renders (1-14 px each, the arm/torso crease
below the armpit, a cuff corner, 3 single px near the collar); "off" = 1.288 -> 0.758 s median, the final images
differ in those 19 renders by 25-422 px (2420 total, the finish pass spreads the 65 px); "fast" (the landmark floor
MLS map remapped alone) is NOT usable: it patches 1227-6775 px the full guard never patches (arm below the cuff,
neck opening). Sheet `tools/tryon_check/out/speed/guard_off.png` (5x: full | off | off + the lost px in red).
**Owner 2026-11-30 (docs/09 #133): off in production.** After: T-shirt adapt 0.77 s, T-shirt + pants 1.01 s,
keep_shape 0.23 s, sized round 33 0.62 s, pants 0.40 s (total 72.68 -> 29.89 s; the 15 / 48 cases that differ are
exactly the guard renders). `speed_check.py` baseline saved again after this change.
Worker: `--concurrency=$CELERY_CONCURRENCY` (default 4, was the CPU count 10) and `REMBG_PRELOAD=1` (each worker
process loads the garment and body rembg models at start: a cold process paid 1.1-1.4 s on its first upload). Worker
memory idle 0.44 GB -> 1.52 GB (4 processes with both models). rembg inference itself is unchanged (isnet-general-use
2.4-3.3 s per garment; u2netp 0.5 s, silueta ~0.9 s: quality not compared yet). Frontend polls every 0.5 s for
15 s, then 2 s (was 2 s).
