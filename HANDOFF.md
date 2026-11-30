# Handoff (2026-11-30)

Yangi sessiyani shu fayldan boshlang. Bitta handoff fayl (tarixi git da, raundlar tarixi `docs/06`, qarorlar
`docs/09`, oxirgisi #133). Ish qoidalari: `CLAUDE.md` "How to work with me" (avval reja, egasining roziligini kutish,
bitta qadam, raqamlar, yangi teshik 0, toza rasmlar).

## 1. Holat

- Remote: `origin` = GitHub `Zarnigor/Virtual-Try-On`. Branch `feat/fit-check-ui` (main dan; PR ni egasi bitta
  qilib ochadi, base: main). `03ed566` gacha push qilingan (fit-check UI, `own_body_path.py`, #130, docs/02 rule 20).
  Faqat lokal (push qilinmagan, egasi keyin push qiladi):
  - `ec3c8c8` docs(handoff), `b14fbb5` feat(garments): `clone_garment` buyrugʻi
  - `c89818a` sized render round 28, `1151cff` round 29, `9e40f82` round 30, `85c1292` round 31,
    `09a1734` (runner X, round 32 da qaytarildi), `51edb54` round 32 (plan B), `87c0edb` handoff
- **Commit qilinmagan (2026-11-30), egasi commit qilishni aytmagan:**
  - round 33 (#131): `mls.py` (`sized_sleeve="arm"`, `SIZED_ARM_TUBE`), `run_sized.py` (`ARM=1`), `tests_mls.py`
  - tezlik (#132, #133): `mls.py` (`mls_rigid_inverse`, tube label rasm, `last_guard`), `warp.py` (`memo`,
    `_mls_adapt_kwargs` -> `last_guard="off"`), `avatars/prep.py` (`body_session`), `tryon_studio/celery.py`
    (rembg preload), `docker-compose.yml` + `.env.example` + README (`CELERY_CONCURRENCY=4`, `REMBG_PRELOAD=1`),
    `frontend/src/components/usePoll.ts` + `usePoll.test.ts`, `frontend/src/api/types.ts` + docs/04
    (`tshirt_config.last_guard`), `tests_mls.py` (+6, production config testlari #133 ga moslandi)
  - vositalar: `tools/tryon_check/speed_check.py` (yangi), `tools/tryon_check/prod_vs_bench.py` (#113 `tube_clip`,
    #133 `last_guard`, KEEP=45), `tools/rembg_compare/run.py` (yangi), `.gitignore` (`tools/rembg_compare/out/`)
  - docs/06 ("Sized render, round 33", "Speed, 2026-11-30"), docs/09 #131-#133, HANDOFF, CLAUDE.md
- Commit qilinmaydi: `smt.txt`, `tools/warp-benchmark/run_pants28.py`, har qanday `out/` papka. `flags.py` va
  `prompts/04` ga tegilmaydi (shuning uchun #133 sozlamasiz, `render_tryon` ichida).
- Testlar (2026-11-30): 563 backend (~6 min), tsc, lint, 100 vitest; `prod_vs_bench.py` 0 / 24 juft;
  `speed_check.py` bazasi #133 dan keyin qayta saqlangan. `own_body_path.py` bu sessiyada ishlatilmagan.
- Worker: 4 jarayon, har biri rembg modellarini ishga tushganda yuklaydi (xotira ~1.5 GB / 7.8 GB). Engine
  oʻzgargandan keyin `docker compose restart backend worker` (qilingan).
- Dev DB: #110 (S: koʻkrak 43, yelka 36, uzunlik 61.5), #111 "Uniqlo crew M", #112 "Uniqlo crew XL" (user 16)
  bitta rasmning oʻlcham nusxalari (`clone_garment`). #44 endi `adapt`, keep_shape kiyim faqat #45. Tasdiqlangan
  oʻz tana yoʻq.
- `.env`: `AI_DEV_BYPASS=1`, `BODY_AI_CHECK_ENABLED=0`, `TRYON_WARP=mls`; `FIT_CHECK_ENABLED` default 0.
- Worker konteynerining `~/.u2net` (volume `u2net`) da 711 MB `tmpim6fyqpj` (eski tugamagan yuklash) bor: egasi
  oʻchirishni hal qilmagan. U yerga taqqoslash uchun `u2netp.onnx` va `silueta.onnx` ham yuklangan.

## 2. Oxirgi ishlar (2026-11-30)

- **#133 oxirgi himoya production da oʻchiq** (egasi): round 12b himoyasi butun futbolka qatlamini ikkinchi marta
  chizardi (~0.53 s). `render_tryon` adapt + side floor "mask" uchun `last_guard="off"` beradi, `tshirt_layer`
  default i `full` (benchmark, fixture lar). Qabul qilingan istisno: 48 adapt renderdan 19 tasida 1-14 px
  (qoʻl/torso burchagi, manjet burchagi, yoqa yonida 3 ta 1 px), yakuniy rasmda 25-422 px.
  Taqqoslash: `tools/tryon_check/out/speed/guard_off.png`. "fast" himoya varianti yaroqsiz (1227-6775 px ortiqcha).
- **#132 tezlik, piksel-bir xil (48 / 48):** `mls_rigid_inverse` bitta matritsa koʻpaytmasi (7-8x), tube
  uchburchaklari bitta label rasmda, `warp.memo` (`find_arms`, `torso_side_edges`), tana yuklashda bitta rembg
  sessiyasi (0.3-0.9 s tejaladi), worker 10 -> 4 jarayon + rembg preload (sovuq jarayonda 1.1-1.4 s), polling
  0.5 s (15 s gacha, keyin 2 s).

  | holat (6 avatar oʻrtachasi) | boshida | #132 | #133 (hozir) |
  |---|---|---|---|
  | futbolka adapt | 2.45 s | 1.29 s | 0.77 s |
  | futbolka + shim | 2.72 s | 1.56 s | 1.01 s |
  | futbolka keep_shape | 0.31 s | 0.25 s | 0.23 s |
  | sized round 33 | 0.90 s | 0.65 s | 0.62 s |
  | shim | 0.42 s | 0.42 s | 0.40 s |

- **rembg taqqoslash** (`tools/rembg_compare/run.py`, sheet `tools/rembg_compare/out/sheet.png`, 8 xom foto:
  `test-garments/` + Uniqlo `first.jpg` (AVIF, PNG ga oʻgirilgan)): isnet-general-use 2.60 s | u2netp 0.48 s
  (futbolkalarda IoU 0.995-0.997, manekenda 0.83, shimda 0.28) | silueta 0.89 s (0.987-0.992, 0.82, 0.57).
  Model oʻzgartirilmagan.
- **#131 sized C + round 33** (egasi): plan B emas, sized C; yeng qoʻl boʻylab qayta chiziladi, haqiqiy uzunlik.
  `tshirt_layer(sized_sleeve="arm")` = round 31 juftlari + production adapt tube (`mls.SIZED_ARM_TUBE`). Round 31 C
  ga nisbatan S / M / XL: qoʻldagi teri -81 / -81 / -74 %, ortiqcha -34 / -34 / -31 %, av6 manjet toʻlqini 32 -> 9.
  Gate: av1-av5 0-2 px, av6 147 / 115 / 42 px (qoʻl/torso chegarasida 1-3 px ustun) - **egasi qabul qildi**.
  Production ga ulanmagan. Natijalar `tools/warp-benchmark/out/sized33_arm_median_C/`.
- Avvalgi ishlar (sized round 28-32, `clone_garment`, fit check #125-#129, fit-check UI, #130 oʻz tana asosiy yoʻl,
  #122-#124): docs/06 va docs/09 da, git tarixida (`87c0edb` handoff).

## 3. Keyingi qadam (egasi tanlaydi)

- **rembg modeli:** egasi sheet ni koʻradi. Taklif: futbolkaga u2netp (2.1 s tejaladi), shimga isnet qoladi
  (tez modellar shim va manekenda yomon). Ochiq: katta kiyim rasmlarini yuklashda kichraytirish (shim 2752x1536).
- **Sized render (round 33) ni production ga ulash:** sozlama, faqat oʻlchami bor kiyimlar; `render_tryon` dan
  `sized_scale` + `sized_sleeve="arm"`. Ochiq kichik nuqsonlar: manjet ichki burchagidagi mayda och nuqtalar (av5),
  av3 manjet uchi.
- **docs/11 5-qadam:** mavjud kiyimlarga haqiqiy sm (`set_garment_sizes`; dev DB da faqat #110-#112 da oʻlcham bor,
  flag 1 da qolganlari `GARMENT_SIZE_MISSING`), 6 avatar x kiyim jadvali, `FIT_RULES` ni sozlash,
  `FIT_CHECK_ENABLED=1`, `build_demo` qayta.
- Yangi sahifalarni brauzerda qoʻlda tekshirish (`/body/confirm` 2 qadam, try-on xabarlari, yangi polling): Claude
  ochmagan.
- #130 dan oldin tasdiqlangan tanalarda oʻlcham yoʻq: "oʻlchamlaringizni kiriting" + havola (backfill yoʻq).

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
docker compose exec -T backend python manage.py test apps --noinput      # 563 test, ~6 min
docker compose exec -T frontend npx tsc --noEmit
docker compose exec -T frontend npm run lint
docker compose exec -T frontend npx vitest run
docker compose exec -T backend python manage.py migrate                  # yangi migratsiyadan keyin
docker compose restart backend worker                  # engine kodi oʻzgarganidan keyin (worker kodni qayta yuklamaydi)
docker compose up -d --force-recreate backend worker  # migratsiya / docker-compose oʻzgarganidan keyin
# tezlik: production renderlar oldin / keyin piksel-bir xil (baza /tmp/speed_base, backend konteynerida):
docker compose exec -T -e MODE=save backend python manage.py shell < tools/tryon_check/speed_check.py
docker compose exec -T -e MODE=compare backend python manage.py shell < tools/tryon_check/speed_check.py
# production = benchmark chaqiruvi (adapt #28 / #43 / #40, keep_shape #45):
docker compose exec -T backend python manage.py shell < tools/tryon_check/prod_vs_bench.py   # pairs that differ: 0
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
