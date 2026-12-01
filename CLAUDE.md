# TryOn Studio: instructions for Claude Code

For any work in this repo, use the virtual-try-on skill.

2D virtual try-on web app (MVP) for a job application: 3 days to build, day 4 for checking.
Core goal: the garment is deformed to fit the person's exact body (landmarks), not just pasted on.
Owner: Nursulton (backend developer: Python, Django, PostgreSQL, Docker). The backend is the main stack,
but the frontend must fully work too (React is required). The owner works and reviews in Uzbek.

## How to work with me (read first)
1. **Plan first, then wait.** Before writing code, creating files or changing anything, show a short plan
   (what, which files, in what order) and wait for my explicit confirmation. Applies to every milestone.
2. **Ask instead of assuming.** If a requirement is unclear, or it is still open in `docs/09-open-questions.md`, ask.
   Ask short, specific questions. Do not invent requirements. Decisions already logged in `docs/09` are final: do not ask again.
3. **One milestone at a time.** Small, reviewable steps. Run tests before saying "done".
4. **Share opinions.** If you see a better approach or a risk, say so briefly with a reason, then follow my decision.
5. **Language:** user-facing text in Uzbek (Latin script, use ʻ for oʻ/gʻ); code, comments, commit messages, API fields in English.
6. Keep this file and `docs/` updated when a decision changes. Update the matching diagram in `docs/diagrams/`.

## Decisions already made (details: docs/02 and docs/09)
- **MVP garments: T-shirt (`tshirt`) and pants (`pants`) only.** Other types are rejected.
- Stack: React + TypeScript, Django + DRF, PostgreSQL, Celery + Redis, Docker Compose, OpenCV + rembg.
  Auth: email + password only (no Google sign-in). Image model: **Nano Banana 2 (standard)** via the official Gemini API.
- **Garment fit is per garment** (`fit_mode`: `adapt` default | `keep_shape`, docs/09 #93); `gender` female|male|unisex.
  Garment real size = `Garment.sizes` (flat-lay cm, docs/09 #125, docs/11). No tight/loose fit label. **keep_shape = MLS per-point k preset A** (docs/09 #96,
  shoulder_* marked at the sleeve seam); wired only in the MLS engine (docs/09 #98). **MLS is the default T-shirt
  engine (`TRYON_WARP=mls`, docs/09 #105);** adapt T-shirts = sleeve C + tube + armpit r14 + side floor "mask" +
  garment hem + cuff hem + fringe drop (flags `TRYON_MLS_*`, docs/09 #105, #106); every T-shirt gets the r17
  finish (`TRYON_FINISH`, docs/09 #107) and so do pants (`TRYON_FINISH_PANTS`, docs/09 #108); an adapt T-shirt hangs
  over the pants (`TRYON_PANTS_TUCK`, docs/09 #109); `parts` = the MLS fallback, and warps keep_shape like adapt; pants use `warp_pants` (`rows`,
  `TRYON_PANTS_ENGINE`, docs/09 #116; `fit` = `warp_pants_fit`, #114); rows = the round 26 fit model (#120: block =
  body + 3 %, legs open to their own width, monotonic edges, `pants_edge`; #118 `fit_x` and round 25 removed).
  **The hem rule is NOT decided.** **A T-shirt with real sizes is drawn at its real size** (round 33 sized render,
  `render_tryon(sized_scale=)`, no setting, any fit_mode, docs/09 #134; shoulder lift r34d, #136, #137); without sizes as above.
  Garment gender is enforced in try-on (#97): body `sex` is required at upload; mismatch -> 400 `GENDER_MISMATCH`.
- **Model (avatar) path: gender only (docs/09 #124, 2026-11-23, owner).** The user picks Erkak/Ayol; the frontend selects that sex's
  `average` avatar (any avatar of that sex if none, else an inline error). No measurements are sent; `avatars/nearest/` stays in the
  backend, unused (may return later).
- **Own body is the main try-on path, avatars are demo / fallback (docs/09 #130, 2026-11-26, owner).** Confirm requires
  height_cm, chest, waist, hip; shoulder_width is computed from the landmarks when not sent (`apps/sizing/body_sizes.py`,
  `Body.shoulder_width_estimated`, recomputed on a height change while estimated). Unconfirmed body in try-on ->
  400 `BODY_NOT_CONFIRMED`.
- Garment AI cleaning (hanger/background removal, prompt 04) is in P0 but **off for now** (`AI_CLEANING_ENABLED=0`, no prepaid
  image credits, docs/09 #55): garments are cleaned by rembg only.
- Realistic render is saved with the outfit. Originals are deleted after processing.

## Hard rules (do not break)
- **One body per user, photo/landmarks immutable after confirmation.** Enforce in the backend (unique `user_id`, no PUT/PATCH for
  photo/landmarks, upload while a **confirmed** body exists fails with 409). A hidden frontend button is not enough.
  An upload while an **unconfirmed** body exists replaces it (docs/09 #33).
  Measurements may change **once per 365 days**. The user **may delete** their body (cascades to its outfits) and create a new one.
- **Garment images are immutable**, only deletable. Landmarks and visibility are data and may be edited.
- Body, photo and measurements are **private to the owner**: every query filtered by `user_id`; other users get 404.
- Garment visibility: `private` (default) or `public`. The owner sees a new garment immediately either way.
  Public garments reach others only after moderation (`approve`).
- Body photo: ONE photo, A-pose, whole body, front view, **tight thin clothing required** (strict reject, clear reason):
  **short-sleeved or sleeveless top** and **shorts or tight leggings**.
  **Never build features that remove or redraw the user's clothes/body.**
- Adults only for body photos (AI suspected-minor rejection + "I am 18+" confirmation).
- **Code checks first, AI checks second** (cost). Geometry (arms touch, legs gap, framing) is checked by code, not AI.
- **AI fails closed, both ways**: invalid/empty AI JSON means rejected, and `ok: true` with contradicting fields is rejected
  with codes derived from those fields. AI returns codes; the backend maps codes to Uzbek messages.
  "AI could not answer" (`AI_UNAVAILABLE`, `AI_RESPONSE_INVALID`) shows "try again later", never "photo rejected".
- Daily limit on AI-reaching upload attempts per user (default 5), race-safe (`select_for_update`, slot reserved before the
  request). Counts responses incl. `AI_RESPONSE_INVALID`; does not count `AI_UNAVAILABLE`, code-check rejections or bypassed jobs.
- Gemini is called over plain `httpx` (no Google SDK). Tests never make real HTTP calls (`httpx.MockTransport` + guard).
- Canvas for body/avatars/results: **600 x 1200 px**, `axis_x = 300`, figure from y = 50 to about 1150.
  Garments: tight-cropped transparent PNG (not forced to 600x1200).
- Gemini image aspect ratios have no 1:2. Cleaning uses 3:4; realistic render pads to 9:16 and crops back (see prompts/README.md).
- Official Google Gemini API only. No third-party resellers. Secrets only in env vars.
- Signed short-lived URLs for images. Strip EXIF. No logging of image content.
- **All images of people and clothes come from the backend API** (bodies, avatars, garments, try-on results, realistic images,
  outfits). The `design/` files draw silhouettes and flat garments only as PLACEHOLDERS: never ship them. No hard-coded garments or
  sample catalog in the frontend. The backend returns the finished try-on image; the frontend does not compose it. See `docs/10`.

## Where things are
| Path | What |
|---|---|
| `docs/01-product-and-flows.md` | Pages, flows, who does what |
| `docs/02-decisions-and-rules.md` | All decisions and invariants (source of truth) |
| `docs/03-landmarks-and-coordinates.md` | Landmark names, definitions, canvas, sanity checks, past bugs |
| `docs/04-data-model-and-api.md` | Models, **API contract** (mirrored by `frontend/src/api/types.ts`), permissions |
| `docs/05-ai-pipeline.md` | Body, garment and realistic pipelines, cost |
| `docs/06-try-on-engine.md` | Mesh warp, risks, day-1 experiment, fallbacks (proposal) |
| `docs/07-security-privacy.md` | Privacy and safety |
| `docs/08-roadmap-and-testing.md` | P0/P1/P2, day plan, tests, definition of done |
| `docs/09-open-questions.md` | Decisions log, proposed defaults, what is still open |
| `docs/10-frontend-and-design.md` | Screen map, what comes from the backend, states the design does not show |
| `docs/11-fit-check.md` | Garment real sizes, fit check, calibration |
| `docs/12-status-log.md` | Per-step history of the 10-step plan (moved out of CLAUDE.md) |
| `HANDOFF.md` | The one end-of-session handoff: git state, latest round, next step, open work, commands |
| `design/` | UI reference: 12 desktop screens (`previews/*.png`, `artboards/*.dc.html`), `tokens.md` |
| `docs/diagrams/` | UML activity diagrams (.puml source, .png/.svg rendered) |
| `prompts/` | The 5 AI prompts (raw .txt), config and Uzbek error-message table |
| `tools/landmark-editor-prototype/` | Working vanilla-JS landmark editor to PORT to React |
| `tools/avatar-prep/` | Script that removes backgrounds and normalizes photos to 600x1200 |
| `seed/avatars.reference.json` | Schema reference only (not final data) |

## Scope and priorities
- **Day-1 experiment first:** one T-shirt and one pair of pants warped onto 3 avatars (criteria in `docs/06`). Stop and ask me if it fails.
- **P0 (days 1-3):** auth, models, `LandmarkEditor` (React), seed 6 avatars by command, own-body flow (with delete and yearly
  measurement change), avatar flow, garment upload with AI cleaning (prompts 01, 04), landmark marking, mesh-warp try-on engine.
  Body AI validation (prompt 02) is recommended for P0 (open question 12).
- **P1:** realistic render (05), saved outfits.
- **P2:** public garments, AI moderation (03), report button, admin queue.
P0 is large: if behind schedule, cut in the order given in `docs/08`. Keep a **demo mode** with precomputed results
for about 10 garments in case the network/API is slow.

## Frontend and design
- Build the UI from `design/` (previews first, `design/tokens.md` for the theme): React + TypeScript, desktop web first, stacks on narrow widths.
- Do not copy `.dc.html` files into the app; rebuild components. Sample names and silhouettes in them are placeholders.
- Build the states the design does not show (loading, empty, error, polling, limits, confirmations): list in `docs/10`.

## Conventions
- AI jobs are asynchronous: the client polls `GET /jobs/{id}`; show a "preparing" state.
- Validate every AI response with Pydantic (schemas follow the JSON blocks in `prompts/`).
- Landmark names are fixed (`docs/03`); garments reuse the same names; deformation pairs them by name.
- Frontend and backend both run the landmark sanity checks (client is only a convenience).
- Tests must cover: immutability, yearly measurement limit, body deletion cascade, permissions (404 for other users),
  sanity checks, fail-closed AI parsing, 600x1200 canvas, daily limit rules, originals deleted after processing.
- Commands (fill in after scaffolding, keep README in sync): run, test, lint, seed avatars, migrate.

## Status and next step (READ THIS FIRST in a new session)
**Latest handoff: `HANDOFF.md` (repo root, the only handoff file): state, next step, open work. Read it first.**
Per-step history: `docs/12-status-log.md` (add a dated line under the step at the end of every step; tick the box
here when a step is done and tested). Decisions: docs/09 (last #137); engine rounds: docs/06.
The owner approved this 10-step plan (2026-11-16). Work it top to bottom, one step per turn.

- [ ] 1. Day-1 experiment (real avatars, sleeves, per-leg pants). Left: staff landmark editor.
- [x] 2. Frontend and backend agree (API contract docs/04 + `frontend/src/api/types.ts`).
- [x] 3. Hard-rule bugs + tests.
- [ ] 3b. Owner tests with real clothes; findings logged in docs/09.
- [ ] 4. Own-body pipeline (main path, #130). Prompt 02 still not wired (`AI_DEV_BYPASS=1`, `BODY_AI_CHECK_ENABLED=0`).
- [ ] 5. One `LandmarkEditor` for body + garments; sanity checks client + server.
- [ ] 6. Garment pipeline. Still to do: prompt 04 (needs credits), quality check, Save/Cancel, delete original.
- [ ] 7. Avatar path: gender only (#124). Not done: screens 3 + 6 as designed.
- [ ] 8. Try-on engine and screens 10-12 (rounds and flags: docs/06, docs/09; latest: #134 sized in prod, 34b benchmark).
- [ ] 9. Test suite, demo mode (results stale: `build_demo`), README commands. No ESLint config yet.
- [ ] 10. P1 if time: realistic render (prompt 05).

Open questions for the owner (ask once, then log the answers in docs/09):
which build day we are on; whether real avatar photos exist; scanline instead of mesh warp OK.
Environment: everything runs in Docker (OrbStack). The Mac has git but no host Python/Node: run Python and npm inside the
containers (`docker compose exec -T backend ...`, `docker compose exec -T frontend ...`). Add `~/.orbstack/bin` to PATH.

Known gaps that are not bugs in the contract: screens 3, 6, 8, 9 are simpler than the design (docs/09 #111). Avatars are real photos (`./avatars`, not in git); the drawn placeholders are only created when an avatar is missing.
