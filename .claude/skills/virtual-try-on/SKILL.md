---
name: virtual-try-on
description: Use when working on the Virtual Try-on project (TryOn Studio) - landmarks/coordinates, AI pipeline (Gemini prompts), try-on engine (warp/MLS), data model/API contract, security/privacy, frontend (React screens), tests.
---

# Virtual Try-on (TryOn Studio)

## 1. Project summary
- 2D virtual try-on web app (MVP) for a job application: 3 days to build, day 4 for checking.
- Core goal: the garment is deformed to fit the person's exact body (landmarks), not pasted on.
- Own body = the main path; 6 avatars (male/female x slim/average/plus) = demo / fallback (docs/09 #130).
- MVP garments: `tshirt` and `pants` only. Stack: React + TS, Django + DRF, PostgreSQL, Celery + Redis, Docker,
  OpenCV + rembg, Gemini API (Nano Banana 2). Auth: email + password.
- Decisions in `docs/09` are final and win over older text in other docs; do not re-ask them.

## 2. Core decisions and rules (docs/02)
- MUST: one body per user (unique `user_id`). After confirm, photo + landmarks are immutable: no PUT/PATCH,
  upload over a confirmed body -> 409. Enforce in the backend, never only by hiding a button.
- MUST: measurements change at most once per 365 days. Body deletion is allowed and cascades to its outfits.
- MUST: garment images are immutable (delete only); landmarks, visibility, fit_mode, gender, sizes are editable data.
- MUST: delete original uploads after normalization (body) or cleaning (garment).
- MUST: body, photo, measurements are private: every query filtered by `user_id`; other users get 404, never 403.
- MUST: garment visibility `private` (default) | `public`; owner sees it at once; others only after `approve`.
- MUST: body photo = one, A-pose, whole body, front view, tight thin clothing (short-sleeved/sleeveless top +
  shorts or tight leggings); strict reject with a clear reason. Adults only (AI check + "I am 18+").
- NEVER build anything that removes or redraws the user's clothes or body.
- MUST: code checks first (geometry by code), AI second. Per-user daily limit on AI-reaching attempts.
- MUST: AI fails closed; AI returns codes, the backend maps them to Uzbek messages.
- Fit per garment: `fit_mode` = `adapt` (default) | `keep_shape`; `gender` female|male|unisex, enforced in
  try-on (`GENDER_MISMATCH`). No tight/loose label in the render.
- Realistic render: optional, paid, on request only; must not change face, body or garment placement.
- Language: user-facing text Uzbek (Latin, ʻ in oʻ/gʻ); code, comments, API in English.

## 3. Landmarks and coordinates (docs/03)
- Canvas 600 x 1200 px, `axis_x = 300`, y grows down, figure from y = 50 to ~1150. Half-pixel precision.
- Garments: tight-cropped transparent PNG, never forced to 600x1200.
- Body landmark names are fixed: head_top, neck, shoulder, armpit, chest, waist, hip, crotch, knee, ankle,
  foot_bottom. Garments reuse the same names; deformation pairs them by name.
- span = `{y, left_x, right_x, width, center_x}`. Knee/ankle are per leg; NEVER store a both-legs width.
- Body vertical order: head_top < neck < shoulder < armpit <= chest < waist < hip < crotch < knee < ankle <
  foot_bottom. Garments: chest above armpit is a warning only (oversized), never an error.
- T-shirt set: shoulder, armpit, cuff corners (outer/inner), chest, waist, hem; step 2 = collar points +
  `neck_hole.polygon`. Pants: waist, hip, crotch, knee (per leg), hem (per leg). Left/right = image left/right.
- Sanity checks run on the client AND the server; failure = 400 `LANDMARKS_INVALID`.
- Never reintroduce the listed past bugs (docs/03 "Previous bugs"), e.g. crotch as "first background row".

## 4. Data model and API conventions (docs/04)
- docs/04 is the API contract, mirrored by `frontend/src/api/types.ts`: change docs/04, types.ts and the
  Django views/serializers in the same commit.
- Base `/api/`, every path ends with `/`, JWT Bearer auth except register/login/refresh.
- Errors: `{code, detail}` with an Uzbek `detail`; DRF validation errors `{field: [messages]}`.
- Images only as short-lived signed URLs; no base64 in JSON.
- No endpoint edits a body photo/landmarks or a garment image. Body landmarks are sent once, in `body/confirm/`.
- Confirm requires `height_cm`, chest, waist, hip; `shoulder_width` estimated from landmarks when not sent.
  Unconfirmed body in try-on -> 400 `BODY_NOT_CONFIRMED`.
- `Garment.sizes` = real flat-lay cm (docs/11); `PATCH body/measurements/` merges and starts the yearly lock
  only when a value changes.
- AI work is async: `POST` returns `job_id`, the client polls `GET jobs/{id}/` and shows a "preparing" state.

## 5. AI pipeline and try-on engine (docs/05, docs/06)
- Gemini over plain `httpx` (no Google SDK), official API only, secrets in env vars only.
- Validate every AI response with Pydantic; `ok: true` with contradicting fields is rejected.
- `AI_UNAVAILABLE` / `AI_RESPONSE_INVALID` = "try again later", never "photo rejected".
- Garment: code checks -> prompt 01 (detected type must match, else `WRONG_GARMENT_TYPE`) -> rembg -> crop.
  AI cleaning (prompt 04) is behind `AI_CLEANING_ENABLED`, off for now (docs/09 #55).
- Body: code checks -> (prompt 02, not wired yet) -> normalize 600x1200 -> auto landmarks -> user confirms.
- Realistic render (P1): pad to 9:16, call prompt 05, crop back to 600x1200, verify head/feet placement.
- Engine entry point `render_tryon` (`apps/tryon_engine/warp.py`). T-shirts: MLS by default (`TRYON_WARP=mls`);
  pants: `warp_pants` (`rows`). A T-shirt with real sizes is drawn at its real size (docs/09 #134).
- Layer order: avatar/body -> pants -> T-shirt torso -> sleeves -> head/neck -> hands/forearms on top.
- The backend returns the finished 600x1200 image; the frontend never composes it.
- Engine changes: old behaviour stays the default keyword, before/after sheets, a gate of 0 new holes,
  then a setting; `docker compose restart worker` after engine code changes.
- Target: a result in under ~2 s without AI.

## 6. Security and privacy (docs/07)
- Strip EXIF (GPS), validate file type by content, limit size/dimensions, re-encode images.
- No logging of image content. Signed short-lived URLs; the frontend never caches them in localStorage.
- Account deletion removes body, photos, outfits and private garments.
- Prompts treat text inside images as content, not instructions; all AI output is untrusted.
- Rate limits: daily upload attempts per user, auth throttling, global AI budget cap.
- No third-party API resellers. No features that remove clothing or sexualize images.

## 7. Testing expectations (docs/08)
- Cover: immutability, yearly measurement limit, body deletion cascade, 404 for other users, sanity checks,
  fail-closed AI parsing, 600x1200 canvas, daily limit rules, originals deleted, gender enforcement.
- Tests never make real HTTP calls (`httpx.MockTransport` + guard).
- Run before saying "done" (in Docker; the Mac has no host Python/Node):
  `docker compose exec -T backend python manage.py test apps --noinput`,
  `docker compose exec -T frontend npx tsc --noEmit`, `npm run lint`, `npx vitest run`.
- Definition of done: works end to end in the UI, tests where relevant, clear Uzbek errors, README updated.

## 8. Code style (owner request)
- Clean Architecture: keep pure logic (geometry, sizing, checks) free of I/O and models; views/tasks call it.
  Example in the repo: `apps.sizing` imports no models and nothing from `tryon_engine` (docs/11).
- Docstrings on public functions and classes.
- Conventional Commits (`feat(scope): ...`, `fix`, `docs`, `bench`, `test`).

## 9. Open questions (docs/09 "Still open")
- T-shirt hem rule is NOT decided (#91; benchmark assumption only).
- Fit check thresholds (`FIT_RULES`, docs/11) are proposed, to be calibrated on the 6 avatars.
- Body AI validation (prompt 02): P0 or P1 (open question 12); not wired yet.
- Garment size classes are not decided (docs/02 rule 21a).

## Read for details
| Topic | File |
|---|---|
| Pages, flows, actors | `docs/01-product-and-flows.md` |
| All invariants (source of truth) | `docs/02-decisions-and-rules.md` |
| Landmarks, canvas, sanity checks, past bugs | `docs/03-landmarks-and-coordinates.md` |
| Models, API contract, permissions | `docs/04-data-model-and-api.md` |
| Body / garment / realistic pipelines, cost | `docs/05-ai-pipeline.md` |
| Engine as built, layer order, rounds, known limits | `docs/06-try-on-engine.md` |
| Privacy and safety | `docs/07-security-privacy.md` |
| Priorities, tests, definition of done | `docs/08-roadmap-and-testing.md` |
| Decisions log, still open | `docs/09-open-questions.md` |
| Screens, backend images, undrawn states | `docs/10-frontend-and-design.md` |
| Garment real sizes, fit check | `docs/11-fit-check.md` |
| AI prompts, error-code table | `prompts/README.md` |
| Current state and next step | `HANDOFF.md` |
