# Handoff (2026-12-01)

Yangi sessiyani shu fayldan boshlang. Bitta handoff fayl (tarixi git da, raundlar tarixi `docs/06`, qarorlar
`docs/09`, oxirgisi #137, qadamlar tarixi `docs/12-status-log.md`). Ish qoidalari: `CLAUDE.md` "How to work with me"
(avval reja, egasining roziligini kutish, bitta qadam, raqamlar, yangi teshik 0, toza rasmlar). Loyiha skill i:
`.claude/skills/virtual-try-on/SKILL.md` (docs 01-11 qisqacha; `CLAUDE.md` unga ishora qiladi).

## 1. Holat

- Remote: `origin` = GitHub `Zarnigor/Virtual-Try-On`. Branch `feat/fit-check-ui` (main dan; PR ni egasi bitta
  qilib ochadi, base: main). **Hammasi push qilingan** (2026-12-01, bu handoff bilan birga).
  Bugungi commitlar: `1d4152b` #134 sized render, `61ead1f` 34b benchmark, `7b9cd15` handoff, `a0ad999` status log
  `CLAUDE.md` dan `docs/12` ga + skill, `342c884` docs eskirgan qatorlar, `83b14d7` test runner da
  `FIT_CHECK_ENABLED` default ga mahkamlandi, `63e723d` #136 34b production, keyingi commit #137 r34d production.
- Commit qilinmaydi: `smt.txt`, `tools/warp-benchmark/run_pants28.py`, har qanday `out/` papka. `flags.py` va
  `prompts/04` ga tegilmaydi.
- Testlar (2026-12-01, #137 dan keyin): 573 backend (~6 min), tsc; `prod_vs_bench.py` 0 / 42 juft (24 eski + 18 sized,
  sized = `r34d`). Testlar endi lokal `.env` ga bogʻliq emas (`tryon_studio/test_runner.py` `FIT_CHECK_ENABLED=False`
  qiladi, `tests_fit` flag ni oʻzi belgilaydi).
- **`.env` (lokal): `FIT_CHECK_ENABLED=1`** (egasi, 2026-12-01; `.env.example` / docker-compose default i 0 qoldi),
  `AI_DEV_BYPASS=1`, `BODY_AI_CHECK_ENABLED=0`, `TRYON_WARP=mls`. Fit check yoqilgani uchun **oʻlchamsiz kiyimlar
  try-on da 400 `GARMENT_SIZE_MISSING`**: dev DB da 17 kiyimdan faqat #110-#113 (futbolka) da oʻlcham bor, 13 tasi
  (barcha shimlar ham) bloklangan, oʻlcham `/garments/:id/sizes` dan kiritiladi.
- Worker: 4 jarayon. Engine oʻzgargandan keyin `docker compose restart backend worker` (qilingan).
- Dev DB: #110 (S), #111 "Uniqlo crew M", #112 "Uniqlo crew XL" (user 16, `clone_garment` nusxalari), #113 (Uniqlo,
  oʻlchami bor, yoqa poligoni bor). Tasdiqlangan oʻz tana: body 24 (ayol, 173 sm), oxirgi try-on job 596.
- Claude Code 2.1.332; `claude update` ikki marta yuklab olishda timeout bilan yiqildi (egasi keyin oʻzi qiladi).

## 2. Oxirgi ishlar (2026-12-01)

- **#137 round 34d production da** (egasi: "notekis chetni silliqla", keyin "ula"). 34b ustunlarni bittalab
  koʻtarardi (faqat tanadan 1..30 px pastdagilar), farq 0 / 1 almashgan joyda chet 1-3 px arra tishi boʻlardi (av3
  chap: 251, 250, 251, 249 ...). r34d: har tomonga bitta chiziq = tana chizigʻi - 3 px, silliqlangan (sigma 3),
  tanadan kamida 1 px yuqori; undan pastdagi ustunlar unga choʻziladi, yuqoridagilar oʻz chetini saqlaydi.
  #110-#113 x 6 avatar + body 24: tishlar 371 -> 170 (av3 #113 20 / 8 -> 2 / 0, av3 #110 22 / 16 -> 2 / 0), yangi
  teshik 0, yoqa sohasi 0, ochiq teri 2 -> 0; 4 katakda +1 tish. av4 / av5 dagi notekislik kiyimning oʻzidan (34b u
  yerda deyarli hech narsa koʻtarmagan). r34c (farq 0 ni ham koʻtarish: 371 -> 319, baʼzi kataklar yomonlashdi)
  oʻchirildi. Runner `tools/warp-benchmark/run_shoulder34c.py` (VARIANT=r34d), natija
  `tools/warp-benchmark/out/shoulder34c_r34d/` (`av3_av4.png`), production sheet
  `tools/tryon_check/out/sized_sheet_34d/` (34b dagisi `sized_sheet_34b/`, undan oldingi `sized_sheet/`).
- **#136 round 34b production da** (sozlamasiz), keyin #137 bilan almashtirildi. Shu kuni `FIT_CHECK_ENABLED=1`.
- **Finish tekshirildi (oʻzgartirilmadi):** sized futbolkaga ham r17 tushadi (job 596 `finish: r17`); kiyimning
  "tekis" koʻrinishi finish oʻchiqligidan emas, finish burma chizmaydi.
- **Docs:** status tarixi `CLAUDE.md` dan `docs/12-status-log.md` ga koʻchdi (`CLAUDE.md` 32 k -> 13 k belgi);
  eskirgan qatorlar tuzatildi (avatar yoʻli faqat jins #124, body oʻchirilsa outfit ham oʻchadi, `Garment.sizes`,
  tana oʻlchamlari confirm da majburiy #130); loyiha skill i `virtual-try-on`.
- **Koʻz bilan koʻrilgan eng yomon joylar** (sized sheet, 2026-12-01, egasi tartibni tanladi):
  1. yoqa ichida avatarning kulrang maykasi koʻrinadi (av1 / av2 / av5): **egasi: tegilmasin**, yoqasi pastroq
     kiyimdagi yangi avatar rasmlarini yuklaydi;
  2. yelka cheti: #136 / #137 bilan tuzatildi;
  3. qoʻltiq ostida yorugʻ ponalar (yeng / torso ulanishi, av5 oʻng tomon): ochiq;
  4. kiyim tekis koʻrinadi (burma yoʻq, etak va yonlar toʻgʻri): ochiq, finish sababi emas;
  5. XL ayolda koʻylakdek uzun: haqiqiy oʻlcham, xato emas (fit check "sizga katta" deydi);
  6. shim bugun koʻrilmadi (#48 etak tirqishi, uzun shim poyabzalni yopmaydi).

Avvalgi ishlar (2026-11-30: #134 sized render, 34 / 34b, #135 yoqa, #133 oxirgi himoya, #132 tezlik, rembg taqqoslash,
#131 round 33): docs/06, docs/09 va git tarixida (`7b9cd15` handoff).

## 3. Keyingi qadam (egasi tanlaydi)

- **Egasi UI da yangi try-on qiladi** (oʻlchamli #110-#113 bilan) va natijani aytadi.
- **Yangi avatar rasmlari** (yoqasi pastroq kiyimda): egasi yuklaydi; keyin `seed_avatars` / staff editor, landmark
  tekshiruvi, `build_demo` qayta.
- **Qoʻltiq ostidagi yorugʻ ponalar** (3-band) va **tekis koʻrinish** (4-band): egasi qaysi biri.
- **Production matritsasi** (taklif): adapt futbolka, sized, shim, futbolka + shim x 6 avatar + body 24, har bir
  muammo nechta rasmda: kodga tegmaydi.
- **Kiyim nomi maydoni** (egasi soʻragan, javob kutilmoqda): `GarmentUpload.tsx` ga "Nomi (ixtiyoriy)"; savollar:
  faqat futbolkadami yoki shimda ham; Garderob kartochkalarida nom koʻrsatilsinmi.
- **Kiyimlarga oʻlcham kiritish** (fit check yoqilgan, 13 kiyim bloklangan) va docs/11 5-qadam (`FIT_RULES`,
  6 avatar x kiyim jadvali, `build_demo` qayta).
- **rembg modeli:** taklif futbolkaga u2netp, shimga isnet (egasi sheet ni koʻradi).
- Yangi sahifalarni brauzerda qoʻlda tekshirish (`/body/confirm` 2 qadam, try-on xabarlari, polling): Claude ochmagan.

## 4. Hali ochiq ishlar (egasi tartibni hal qiladi)

- **Mahsulot:** prompt 02 (tana AI tekshiruvi) ulanmagan (#110), 18+ faqat tasdiq belgisiga tayanadi; prompt 04
  oʻchiq, 05 yoʻq; screen 8 Save / Cancel yoʻq; P2 (moderatsiya va h.k.).
- **Engine:** #48 etak tirqishi (oyoq koʻrinadi, egasi keyin hal qiladi); #47 + #51 avatar 4 da 18 px fon
  choʻntagi; parts engine da oʻz tanada oʻng yelka chokida teri chizigʻi; keep_shape yenglari yon tomonga turadi;
  #40 siqilgan cuff; qoʻltiqdagi qora nuqta (#43 / #47 / #40); keep_shape yelka choki qoʻl boʻylab emas; etak
  qoidasi ochiq (#91); #28 pogʻonali torso cheti.
- **Shim:** shorts va oq / qora shimlar oʻlchanmagan; uzun shim poyabzalni yopmaydi.
- **Tezlik:** kiyim yuklashda rembg 2.4-3.3 s (model qarori); demo natijalari eski (`build_demo` qayta kerak).
- Confirm sahifasidagi yelka taxmini saqlangan qiymatdan faqat .x5 holatida 0.1 sm farq qilishi mumkin.

## 5. Buyruqlar

```
export PATH=$PATH:~/.orbstack/bin
docker compose up -d                                   # db, redis, backend :8000, worker (4 jarayon), frontend :5173
docker compose exec -T backend python manage.py test apps --noinput      # 573 test, ~6 min
docker compose exec -T frontend npx tsc --noEmit
docker compose exec -T frontend npm run lint
docker compose exec -T frontend npx vitest run
docker compose exec -T backend python manage.py migrate                  # yangi migratsiyadan keyin
docker compose restart backend worker                  # engine kodi oʻzgarganidan keyin (worker kodni qayta yuklamaydi)
docker compose up -d --force-recreate backend worker  # migratsiya / docker-compose oʻzgarganidan keyin
# tezlik: production renderlar oldin / keyin piksel-bir xil (baza /tmp/speed_base, backend konteynerida):
docker compose exec -T -e MODE=save backend python manage.py shell < tools/tryon_check/speed_check.py
docker compose exec -T -e MODE=compare backend python manage.py shell < tools/tryon_check/speed_check.py
# production = benchmark chaqiruvi (adapt #28 / #43 / #40, keep_shape #45, sized #110-#112):
docker compose exec -T backend python manage.py shell < tools/tryon_check/prod_vs_bench.py   # pairs that differ: 0
# yelka cheti round 34d (r34b | r34d, tishlar soni table.md da):
docker compose exec -T [-e GARMENTS=110,111,112,113] [-e BODIES=24] [-e VARIANT=r34d] backend python manage.py shell < tools/warp-benchmark/run_shoulder34c.py
docker compose cp backend:/tmp/warp_benchmark/shoulder34c_r34d/. tools/warp-benchmark/out/shoulder34c_r34d/
# sized production renderlar (toza sheet):
docker compose exec -T -e GARMENTS=110,111,112 backend python manage.py shell < tools/tryon_check/sized_sheet.py
docker compose cp backend:/tmp/sized_sheet/. tools/tryon_check/out/sized_sheet/
# rembg modellari (docstring ga qarang): sheet.png, table.md -> tools/rembg_compare/out/
docker compose exec -T worker mkdir -p /tmp/rembg_in && docker compose cp test-garments/. worker:/tmp/rembg_in/
docker compose exec -T worker python manage.py shell < tools/rembg_compare/run.py
docker compose cp worker:/tmp/rembg_out/. tools/rembg_compare/out/
# oʻz tana yoʻli boshidan oxirigacha (vaqtinchalik user, oxirida oʻchiriladi):
docker compose exec -T backend python manage.py shell < tools/tryon_check/own_body_path.py   # ALL OK
# fit check jadvali va oʻlcham kiritish (docs/11 "Calibration"):
tools/fit_check/run.sh
docker compose exec -T backend python manage.py set_garment_sizes --file /tmp/sizes.json --dry-run
docker compose exec -T backend python manage.py clone_garment --id <id> --sizes '<real sizes json>' --name "<name>" --dry-run
# sized render benchmark (round 33: SLEEVE_VARIANT=C ARM=1; round 31: ARM yoʻq; plan B: PLAN_B=1):
docker compose cp tools/warp-benchmark/. backend:/tmp/warp-benchmark
docker compose exec -T -e GARMENTS=110,111,112 -e SLEEVE_VARIANT=C -e ARM=1 backend python manage.py shell < tools/warp-benchmark/run_sized.py
docker compose cp backend:/tmp/warp_benchmark/sized33_arm_median_C/. tools/warp-benchmark/out/sized33_arm_median_C/
```
Engine oʻzgarishlari bir xil tartibda: eski xatti-harakatni default qiladigan keyword, before | after sheet lar va
gate (yangi teshik 0) bilan runner, keyin sozlama (`settings/base.py` + `flags.py`, `docker-compose.yml` x2,
`.env.example`, README, job natijasi oʻzgarsa `frontend/src/api/types.ts`), docs/06 + docs/09, CLAUDE.md status.
Tezlik ishida: `speed_check.py` bilan oldin / keyin piksel farqi 0 boʻlishi kerak.
