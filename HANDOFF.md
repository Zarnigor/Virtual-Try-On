# Handoff (2026-11-26)

Yangi sessiyani shu fayldan boshlang. Bitta handoff fayl (tarixi git da, raundlar tarixi `docs/06`, qarorlar
`docs/09`, oxirgisi #130). Ish qoidalari: `CLAUDE.md` "How to work with me" (avval reja, egasining roziligini kutish,
bitta qadam, raqamlar, yangi teshik 0, toza rasmlar).

## 1. Holat

- Remote: `origin` = GitHub `Zarnigor/Virtual-Try-On`. Branch `feat/fit-check-ui` (main dan, 4 commit, push
  qilingan; PR ni egasi bitta qilib ochadi, base: main):
  - `e94324c` feat(frontend): fit-check xabarlari, avatar yoʻlidagi oʻlcham formasi olib tashlandi
  - `e4cd601` fix(tools): `own_body_path.py` hozirgi kiyimlar va oʻlchamlar bilan ishlaydi
  - `8125948` feat(bodies): oʻz tana asosiy yoʻl, confirm oʻlchamlarni talab qiladi (#130)
  - `03ed566` docs(rules): docs/02 rule 20 (avatar yoʻli avatarning oʻz oʻlchamlarini ishlatadi)
- Commit qilinmaydi: `IMAGE_*.jpg`, `smt.txt`, `tools/warp-benchmark/run_pants28.py`, har qanday `out/` papka.
  `flags.py` va `prompts/04` ga tegilmaydi.
- Testlar (2026-11-26): 534 backend (~10 min), tsc, lint, 99 vitest; `own_body_path.py` ALL OK
  (`FIT_CHECK_ENABLED=1`, `TRYON_WARP=mls` va `parts`). Migratsiya `bodies/0003` qoʻllangan.
- `.env`: `AI_DEV_BYPASS=1`, `BODY_AI_CHECK_ENABLED=0`, `TRYON_WARP=mls`; `FIT_CHECK_ENABLED` default 0.

## 2. Oxirgi ishlar (#122–#130)

- **#125–#129 fit check** (`docs/11-fit-check.md`): kiyimning haqiqiy oʻlchami (sm) kiritiladi, try-on dan oldin
  tekshiriladi (`apps/sizing`, `fit_gate.py`, flag `FIT_CHECK_ENABLED`). Tor = rad (`SIZE_MISMATCH`), katta =
  ogohlantirish (`fit_warnings`, #128). Tekshiruv render qilinayotgan tananing oʻz oʻlchamlari bilan (#129).
  Kalibrlash vositalari: `manage.py set_garment_sizes`, `tools/fit_check/run.sh`.
- **Fit-check UI** (`e94324c`): avatar yoʻlida oʻlcham formasi yoʻq; har bir tanlangan kiyim uchun qizil
  "Sizga mos emas" / sariq "Sizga katta" + zona qatorlari; natija ostida `fit_warnings` (bir nechta kiyimda nomi
  bilan); avatar + `BODY_SIZE_MISSING` -> "Bu avatarning oʻlchamlari toʻliq emas. Boshqa avatar tanlang.".
- **#130 oʻz tana asosiy yoʻl** (avatarlar demo / zaxira):
  - `POST body/confirm/` boʻy, koʻkrak, bel, son ni talab qiladi (yoʻq -> 400 `MEASUREMENTS_INVALID` + `field`);
    ichki uzunlik ixtiyoriy; yelka kengligi yuborilmasa landmarklardan hisoblanadi (`apps/sizing/body_sizes.py`,
    avatarlar bilan bir funksiya) va `Body.shoulder_width_estimated` = true.
  - Taxminiy qiymat boʻy oʻzgarsa qayta hisoblanadi; foydalanuvchi kiritgan qiymat hech qachon.
  - Tasdiqlanmagan tana bilan try-on / fit-check: 400 `BODY_NOT_CONFIRMED` ("Avval tanangizni tasdiqlang.").
  - Frontend: `/body/confirm` ikki qadam (belgilar, keyin oʻlchamlar, yelka "taxmin, tuzatishingiz mumkin");
    try-on sahifasi tasdiqlangan tanada ochiladi.
  - Audit: MLS `source="body"` da ishlaydi (fallback yoʻq), neck-gap fill oʻz tanada hech qachon ishlamaydi.
- #122 shim oyogʻi tizza egilishisiz (`TRYON_PANTS_LEG`), #123 shim kesimida oyoqlar orasidagi fon, #124 avatar
  tanlash faqat jins boʻyicha.

## 3. Keyingi qadam (egasi tanlaydi)

- **docs/11 5-qadam:** mavjud kiyimlarga haqiqiy sm (`set_garment_sizes`; dev DB da hozir birorta kiyimda oʻlcham
  yoʻq, flag 1 da har bir try-on `GARMENT_SIZE_MISSING`), 6 avatar x kiyim jadvali, `FIT_RULES` ni sozlash,
  `FIT_CHECK_ENABLED=1`, `build_demo` qayta.
- Yangi sahifalarni brauzerda qoʻlda tekshirish (`/body/confirm` 2 qadam, try-on xabarlari): Claude ochmagan.
- #130 dan oldin tasdiqlangan tanalarda oʻlcham yoʻq: "oʻlchamlaringizni kiriting" + havola (backfill yoʻq).

## 4. Hali ochiq ishlar (egasi tartibni hal qiladi)

- **Mahsulot:** prompt 02 (tana AI tekshiruvi) ulanmagan (#110), 18+ faqat tasdiq belgisiga tayanadi; prompt 04
  oʻchiq, 05 yoʻq; screen 8 Save / Cancel yoʻq; P2 (moderatsiya va h.k.).
- **Engine:** #48 etak tirqishi (oyoq koʻrinadi, egasi keyin hal qiladi); #47 + #51 avatar 4 da 18 px fon
  choʻntagi; parts engine da oʻz tanada oʻng yelka chokida teri chizigʻi; keep_shape yenglari yon tomonga turadi;
  #40 siqilgan cuff; qoʻltiqdagi qora nuqta (#43 / #47 / #40); keep_shape yelka choki qoʻl boʻylab emas; etak
  qoidasi ochiq (#91); #28 pogʻonali torso cheti.
- **Shim:** shorts va oq / qora shimlar oʻlchanmagan; uzun shim poyabzalni yopmaydi.
- **Tezlik:** MLS futbolka render oʻz tanada ~1.8–2.3 s; demo natijalari eski.
- Confirm sahifasidagi yelka taxmini saqlangan qiymatdan faqat .x5 holatida 0.1 sm farq qilishi mumkin.

## 5. Buyruqlar

```
export PATH=$PATH:~/.orbstack/bin
docker compose up -d                                   # db, redis, backend :8000, worker, frontend :5173
docker compose exec -T backend python manage.py test apps --noinput      # 534 test, ~10 min
docker compose exec -T frontend npx tsc --noEmit
docker compose exec -T frontend npm run lint
docker compose exec -T frontend npx vitest run
docker compose exec -T backend python manage.py migrate                  # yangi migratsiyadan keyin
docker compose up -d --force-recreate backend worker  # kod / migratsiya oʻzgarganidan keyin
# oʻz tana yoʻli boshidan oxirigacha (vaqtinchalik user, oxirida oʻchiriladi):
docker compose exec -T backend python manage.py shell < tools/tryon_check/own_body_path.py   # ALL OK
FIT_CHECK_ENABLED=1 TRYON_WARP=parts docker compose up -d backend worker # boshqa sozlamada sinash
docker compose cp backend:/tmp/own_body/. tools/tryon_check/out/own_body/
# fit check jadvali va oʻlcham kiritish (docs/11 "Calibration"):
tools/fit_check/run.sh
docker compose cp sizes.json backend:/tmp/sizes.json
docker compose exec -T backend python manage.py set_garment_sizes --file /tmp/sizes.json --dry-run
```
Engine oʻzgarishlari bir xil tartibda: eski xatti-harakatni default qiladigan keyword, before | after sheet lar va
gate (yangi teshik 0) bilan runner, keyin sozlama (`settings/base.py` + `flags.py`, `docker-compose.yml` x2,
`.env.example`, README, job natijasi oʻzgarsa `frontend/src/api/types.ts`), docs/06 + docs/09, CLAUDE.md status.
