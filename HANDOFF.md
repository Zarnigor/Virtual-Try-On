# Handoff (2026-11-27)

Yangi sessiyani shu fayldan boshlang. Bitta handoff fayl (tarixi git da, raundlar tarixi `docs/06`, qarorlar
`docs/09`, oxirgisi #130). Ish qoidalari: `CLAUDE.md` "How to work with me" (avval reja, egasining roziligini kutish,
bitta qadam, raqamlar, yangi teshik 0, toza rasmlar).

## 1. Holat

- Remote: `origin` = GitHub `Zarnigor/Virtual-Try-On`. Branch `feat/fit-check-ui` (main dan; PR ni egasi bitta
  qilib ochadi, base: main). `03ed566` gacha push qilingan:
  - `e94324c` feat(frontend): fit-check xabarlari, avatar yoʻlidagi oʻlcham formasi olib tashlandi
  - `e4cd601` fix(tools): `own_body_path.py` hozirgi kiyimlar va oʻlchamlar bilan ishlaydi
  - `8125948` feat(bodies): oʻz tana asosiy yoʻl, confirm oʻlchamlarni talab qiladi (#130)
  - `03ed566` docs(rules): docs/02 rule 20 (avatar yoʻli avatarning oʻz oʻlchamlarini ishlatadi)
  Faqat lokal (push qilinmagan, egasi keyin push qiladi):
  - `ec3c8c8` docs(handoff), `b14fbb5` feat(garments): `clone_garment` buyrugʻi
  - `c89818a` sized render round 28, `1151cff` round 29, `9e40f82` round 30, `85c1292` round 31,
    `09a1734` (runner X, round 32 da qaytarildi), `51edb54` round 32 (plan B), keyin shu handoff commit i
- Commit qilinmaydi: `IMAGE_*.jpg`, `smt.txt`, `tools/warp-benchmark/run_pants28.py`, har qanday `out/` papka.
  `flags.py` va `prompts/04` ga tegilmaydi.
- Testlar (2026-11-27): 557 backend (round 32, ~10 min), tsc, lint, 99 vitest; `own_body_path.py` ALL OK
  (`FIT_CHECK_ENABLED=1`, `TRYON_WARP=mls` va `parts`). Migratsiya `bodies/0003` qoʻllangan.
- Dev DB: #110 (S: koʻkrak 43, yelka 36, uzunlik 61.5), #111 "Uniqlo crew M", #112 "Uniqlo crew XL" (user 16)
  bitta rasmning oʻlcham nusxalari (`clone_garment`), sized benchmark shular bilan ishlaydi.
- `.env`: `AI_DEV_BYPASS=1`, `BODY_AI_CHECK_ENABLED=0`, `TRYON_WARP=mls`; `FIT_CHECK_ENABLED` default 0.

## 2. Oxirgi ishlar (#122–#130, sized render round 28–32)

- **`manage.py clone_garment --id <id> --sizes '<json>' [--name] [--stretch] [--dry-run]`** (`b14fbb5`): yangi
  kiyim, rasm faylining oʻz nusxasi bilan (birini oʻchirish ikkinchisining rasmini oʻchirmaydi), landmarklar,
  turi, fit_mode, gender, visibility, status, egasi koʻchiriladi; oʻlchamlar API qoidasi bilan tekshiriladi.
- **Sized render, benchmark (production oʻzgarmagan, docs/06 "Sized render, round 28 / 29 / 30 / 31 / 32", docs/09 yozuvi
  yoʻq, qaror yoʻq):** keyword `mls.tshirt_layer(sized_scale=s)` (keep_shape yoʻli; `None` = piksel-bir xil,
  `render_tryon` hech qachon bermaydi). Futbolka haqiqiy oʻlchamida chiziladi: s = tana px/sm / kiyim px/sm; tana,
  qoʻltiq, koʻkrak, bel, etak nuqtalari haqiqiy oʻlchamdagi joyida (k = 0, etak qoidasi yoʻq); round 10 yon chegarasi;
  yoqa oddiy yoqa qatoriga tushiriladi (avatarda mayka chetidan pastga emas).
  - Round 28: s koʻkrak landmarkidan -> hammasi ~1.4x katta (kiyim rasmi ghost-mannequin, tana old tomoni tekis
    enining ~0.7 i). Round 29: PPC = qoʻltiq / yelka / uzunlik medianasi (qoʻltiq 27–33 % chetda, ogohlantirish),
    chok chegarasi (tana yelka nuqtasidan ichkariga emas), adapt (round 7) manjet qoidasi umumiy `_cuffs_on_arm` da,
    yoqa cheklovi. Round 30: yelka tanaga tayanadi (chok y tana yelka qatoridan pastga emas + yelka qiyaligi
    juftligi), manjet eni <= qoʻl eni x 1.35 (`SLEEVE_MAX_ARM_RATIO`), "plan B" ustuni (production adapt + etak
    yoqa + haqiqiy uzunlik, tana eni x max(1, kiyim/tana koʻkrak), faqat runner da).
  - Natija (round 30, PPC=median): S -> XL etak +6.3..+6.9 sm (jadval +6.5), chok eni av1 +1.5, av4 +4.0 sm, av2 /
    av3 / av5 da 0 (tana yelkasi XL chokdan keng, chegara ushlab turadi); yelka ustidagi teri av6 1650 -> 983 (S),
    1978 -> 1231 (XL), av1 / av5 oʻzgarmagan.
  - Round 31 (egasi: sized yoʻl plan B dan yaxshi, yenglar yomon; plan B runner dan olib tashlandi): keyword
    `sized_sleeve="adapt"` (default "r30" = piksel-bir xil): yeng nuqtalari yoqa siljishi, yelka cheklovi va yon
    chegaradan keyin production adapt qoidasi bilan oxirgi yelka nishonidan qayta qoʻyiladi, qoʻltiq tana qoʻltiq
    qatoriga (sabab: haqiqiy oʻlchamdagi qoʻltiq manjet qatoriga tushardi, yeng ostki qismi yoʻq edi). Variant C
    r30 ga nisbatan S / M / XL: qoʻldagi teri -38 / -43 / -53 %, manjet toʻlqini -51 / -54 / -56 %, ortiqcha
    -20 / -25 / -30 %; gap +6 / +8 / +11 %, fold <= 0.0084. Variant r7 r30 dan yomon (deltoid terisi). Qolgan
    muammolar docs/06 round 31 da (qoʻltiq ostida tirqish, yeng uchida kichik puf, av6 deltoid terisi).
  - Round 32 (plan B, faqat runner, `PLAN_B=1`): "mos emas" kataklar hamma sheet da chiziladi (X yoʻq). Etak cheklovi:
    plan B etagi production adapt etagidan yuqori emas (S / M da -0.9..-4.8 sm -> 0.0). Yeng: tasdiqlangan "split"
    yengni qoʻltiq qatorida yirtadi (ramp da 2.5-30.6 px siljish), "overlay" (yeng kesib olinadi, tana yolgʻiz
    kengayadi, yeng ustiga qaytadi) x1.0 yengidan farq 8 katakda 11690 -> 1176 px (-90 %). `compare_sized_planB.png`
    va `planB_sleeve_check.png` `out/sized32_planB_median/` da.
  - Runner: `tools/warp-benchmark/run_sized.py` (GARMENTS, PPC, INSET, SLEEVE_RATIO, SHOULDER_REST); natijalar
    `tools/warp-benchmark/out/sized_*` (gitignored).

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

- **Sized render:** egasi round 31 (r7 yoki C, `out/sized31_median_ratio1.35_C/`) va round 32 plan B (split yoki
  overlay, `out/sized32_planB_median/`) ni koʻradi va sized C yoki plan B overlay ni tanlaydi. Qaror boʻlmaguncha
  production oʻzgarmaydi, docs/09 yozuvi yoʻq. Ochiq: sized C da qoʻltiq ostida tirqish (gap +6..+11 %), yeng uchida
  kichik puf, av6 deltoid terisi; overlay da tana yeng ostidan chiqqan joyda pogʻona (av4 / av5 XL), yelka choki
  kengaymaydi, av6 XL da 759 px yon kontur (etak emas).
- **docs/11 5-qadam:** mavjud kiyimlarga haqiqiy sm (`set_garment_sizes`; dev DB da faqat #110–#112 da oʻlcham bor,
  flag 1 da qolganlari `GARMENT_SIZE_MISSING`), 6 avatar x kiyim jadvali, `FIT_RULES` ni sozlash,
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
docker compose exec -T backend python manage.py test apps --noinput      # 557 test, ~10 min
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
docker compose exec -T backend python manage.py clone_garment --id <id> --sizes '<real sizes json>' --name "<name>" --dry-run
# sized render benchmark (round 31; PPC, INSET, SLEEVE_RATIO, SHOULDER_REST, SLEEVE_VARIANT=r7|C, CROP_AVATARS):
docker compose cp tools/warp-benchmark/. backend:/tmp/warp-benchmark
docker compose exec -T -e GARMENTS=110,111,112 -e SLEEVE_VARIANT=C backend python manage.py shell < tools/warp-benchmark/run_sized.py
docker compose cp backend:/tmp/warp_benchmark/sized31_median_ratio1.35_C/. tools/warp-benchmark/out/sized31_median_ratio1.35_C/
# plan B (round 32): compare_sized_planB.png, planB_sleeve_check.png, table_planB.md
docker compose exec -T -e GARMENTS=110,111,112 -e PLAN_B=1 backend python manage.py shell < tools/warp-benchmark/run_sized.py
docker compose cp backend:/tmp/warp_benchmark/sized32_planB_median/. tools/warp-benchmark/out/sized32_planB_median/
```
Engine oʻzgarishlari bir xil tartibda: eski xatti-harakatni default qiladigan keyword, before | after sheet lar va
gate (yangi teshik 0) bilan runner, keyin sozlama (`settings/base.py` + `flags.py`, `docker-compose.yml` x2,
`.env.example`, README, job natijasi oʻzgarsa `frontend/src/api/types.ts`), docs/06 + docs/09, CLAUDE.md status.
