# Kitchen Wall

A wall-mounted Android tablet turned into a **kitchen dashboard + voice satellite** for Home Assistant:
a custom HTML "wall" UI (today's menu, what expires first, baby feeding log, app launcher, apartment map,
Grocy-backed storage map), a barcode scanner, and voice control ("Hey Franky") via Kiosk Satellite.

Built for Home Assistant Green + Samsung Galaxy Tab A11 (any Android tablet with a modern WebView works).
The wall UI is tuned for a **1007×602 CSS px** touch tablet (compact density scale in `www/ui.css` / `docs/STYLE.md`).

![status](https://img.shields.io/badge/Home%20Assistant-2026.12%2B-blue)

## What's inside

| Path | What it is |
|---|---|
| `www/wall.html` | Main wall UI (single self-contained HTML, no build step): kitchen, apps, map, storage, media (old-school synth dashboard), settings (10 colour themes) + HA WebSocket live states; shared look in `www/ui.css` and `docs/STYLE.md`; cache **`2026-12-24-y`**. **Kitchen** tab: one smart **«Покупки и сроки»** module - expiring stock (≤2 days) and the HA shopping list in one scrollable list; tap ○ on an expiry row → used (`kitchen_consume`) / thrown away (`kitchen_spoil`, spoiled consume) / add to shopping. **Routine layer** (`kw_routine_stats` in `localStorage`, shared with `scan.html`): each inventory action increments daily counters; a calm **«День учёта»** summary once after 19:00; streak milestones (3/7/14/30 days); optional evening nudge when expiry rows wait and nothing was logged today; **⚙️ Настройки → «Рутина»** shows streak + today’s tally. **Baby** tab: one hero card (today's feeding + 3 actions), «Дальше» (3 days, expandable calendar), «Аллергены» (top 3), clothes+camera in one compact card; duplicate kv cards removed; after «Покормили» the feeding reminders (новое/праздник/заметка/пилюля «✓ покормлен») are hidden until the fed flag is cleared. |
| `www/cook.html` | Step-by-step recipes ("Поварёнок") with `#<index>` deep links |
| `www/kitchen.html`, `storage.html`, `map.html` | Grocy stock / storage map / apartment map |
| `www/scan.html` | Barcode scanner (camera + Open Food Facts + Grocy add); the "Куда положить?" sheet renders the kitchen storage plan from `kitchen.json` (same plan as `kitchen.html`). **One-screen calm board** (1007×602, no page scroll): expiring / refill / stats lists sit behind **«Ещё ▾»** (`scan-more`). **Rear camera by default** (`kw_cam_facing`, tap video to flip). **Instant save feedback** via `tsMs()` so UTC `last_add.json` timestamps match `Date.now()`. **Delight result card (v31):** hero image on top (session photo → cached Open Food Facts front image → tinted emoji tile), group pill under the title, big quick-action pills (**＋ Добавить** / **📂 Открыл** / **Убрать** / **🍽 −1**), **📷 Ещё фото** for new items; edit/qty/date and secondary chips behind **«Ещё действия ⌄»** (`sheet-more`). Unknown barcodes open the sheet with **📷 Распознать по фото** and auto-launch the camera once. After every successful action the sheet closes and the **after-bar** (`#after`) shows result text plus **📷 Скан ещё** / **↩ Отменить** / **🗺 Где лежит**; pure-barcode names show as «Товар» plus digits. Successful adds/opens/eats/removes/audit fixes also bump the shared **routine** counters (`kw_routine_stats`). **Vision photos** are JPEG-resized before the HA webhook (~90 KB cap); `stock_vision.py` tries **OpenClaw** (`openclaw/eyes`, 25 s) then **OpenRouter** when the gateway reply is not valid JSON/name (tool-talk included), sets `via` in `vision.json`, UI polls up to ~42 s. **New products** cannot be saved with an empty or bare-barcode name. Products without Grocy `ao` use `offAo`. Redate: `kitchen_redate_9b3f6c2a71d4`. **Nutrition:** kcal + Б/Ж/У per 100 g from the label (vision) and Open Food Facts, stored in `nutrition.json` and Grocy `calories`, editable in the audit card: when the audit queue is done, a **«Спасибо!»** praise screen with fix count. **‹ Стена** → `wall.html`; 3 min idle auto-return. |

**Bulk staples vs batch products:** potatoes, carrots, onions, apples, and greens (g/kg, longer shelf) use a **check-by date** flow on the scanner («проверить ок», «пополнить» via redate with optional `add`, portion −100 g / −0.1 kg). Milk, eggs, meat, and other **batch** items keep FEFO expiry, pack-size chips (1/6/10/12 + `kw_last_amt`), multi-batch facts when several due dates exist, and «Открыл» / «ещё 1». `build_match.py` writes `stock.json` as **one row per product** with total amount and a sorted `batches[]` array for FEFO display on the wall and scanner.
| `www/plan/*.webp` | Section illustrations for the storage plan map (fridge, freezer, cabinet, pantry, pantry floor, shelf above the fridge) |
| `www/recount.html` | Per-location inventory count |
| `www/anatomy.html` | Interactive isometric explainer «Кухонный комбайн учёта» built with the Anatomy skill (`anatomy/build.mjs` regenerates it; SVG-only kit, MIT, `anatomy/kit/LICENSE`). Live numbers come from `stock.json` + `audit.json` next to the page (demo fallback: 17 / 3 / 1 / 12 · «демо»): drums «в наличии», dial needle «дней до истечения» (red sector ≤ 1 day), cabinet slots (min(inStock, 12)), lamp (expiring > 0), readout. Buttons **СКАН** / **ТИК** (keyboard S / T, or tap the engraving); calm motion, still figure under reduced motion. Opened from the wall: **Приложения → Анатомия** |
| `packages/kitchen_*.yaml` | HA packages: wall control scripts, stock/vision hooks, wake word, announcements, watchdog, timers |
| `packages/voice_source_tracker.yaml` | Remembers which satellite spoke last (so the wall only obeys voice from the wall, not from another room) |
| `scripts/*.py` | Helper scripts run by HA `shell_command`: Grocy stock ops, vision (OpenClaw `openclaw/eyes` + OpenRouter fallback), recipe search, stock match builder, answer card writer (not committed: `wall_card.json` is runtime data) |
| `scripts/obsidian_recipes.py`, `sync_recipes.py` | Sync the Obsidian recipe notes (`03-Knowledge/Food/Recipes/*.md`) into `recipes.json`: parse → merge (existing keys/entries stay, new titles appended) → upload → rebuild `match.json` (`build_kitchen_match`). Run every 10 min from cron; `--dry-run` shows what would change |
| `scripts/week_menu.py` | Weekly dinner menu (run weekly, e.g. cron `0 8 * * 0 cd ~/kitchen-wall && /usr/bin/python3 scripts/week_menu.py`): picks 7 dinners avoiding repeats within 14 days and similar titles in the same week, mirrors the baby menu from `03-Knowledge/Food/Baby/Baby Meal Calendar.md` (note section «Детское меню» + `baby` array in `week_menu.json`), writes `03-Knowledge/Food/Меню на неделю.md`, uploads `/config/www/kitchen/week_menu.json`; the wall kitchen screen shows today's planned dish in the **«Сегодня по меню»** hero card |
| `scripts/menu_state.py` + `packages/kitchen_menu_sensors.yaml` | Week menu sensors `sensor.kitchen_menu_today`, `sensor.kitchen_menu_baby_today`, `sensor.kitchen_menu_week` (attributes `days` + `baby`); deploy `menu_state.py` → `/config/scripts/` and `kitchen_menu_sensors.yaml` → `/config/packages/`, reload; used by the Telegram Dom bot |

- Chrome icons: `www/icons.js` (stroke SVG sprite + `ic()` helper) on `wall.html` and `cook.html`; emoji in recipe/content stays as-is; bump the cache `?v=` when you deploy.

### Cooklang-like annotations (optional)

In the method section of a recipe note you can add inline markers (plain notes without them parse exactly as
before). They are stripped from step text and land in `recipes.json` only when used (`stm`, `cw`, `sec`:
prep/cook/total stays in the existing `tm` object):

- **Timers**: `~{10%мин}` (anonymous) or `~соус{10%мин}` (named timer **соус**). Units: `мин`/`минуты`/`min`,
  `сек`/`sec`, `час`/`ч`/`hour`. Parsed into `stm` (one list of `{"n","s"}` per step); `cook.html` shows an
  inline timer chip and uses the name as the timer label when set.
- **Cookware**: `#сковорода`, `#сковорода{}`, or `#сковорода большая{}` → `cw` (lists per step); shown as
  dim 🍳 chips in the cook overlay (not scaled, not tappable).
- **Sections**: a line `==Соус==` (any number of `=` around the title) starts a new method section → `sec`
  per step; caption in cooking mode and a muted heading in the recipe step list.

### Recipe variations (optional)

A recipe note can offer alternative methods in a `## Вариации` section. Each variant is an `###` heading
and its own numbered step list:

```markdown
## Вариации

- **Бразильская на шампуре**: a one-line idea (not a cooking variant).

### Вариант: в эйр фраере
Optional prose intro paragraph (not a step).

**Время:** 25 мин

#### Ингредиенты
- пиканья - 1 кг
- масло - 1 ч. л.

1. Нарезать стейки поперёк волокон.
2. Прогреть корзину до 200 °C.
3. Готовить 12 минут.
```

- The heading is `### Вариант: <name>` (level 3, name after the colon) or a bare `### <name>` directly
  under `## Вариации`; a bare heading only counts when its block has a numbered list (`1.` or `1)`).
  Headings without numbered steps and the short idea bullets are ignored.
- `st` is the variant's numbered steps; prose lines before the list are not steps. Optional
  `#### Ингредиенты` (or `Состав`) bullets become the variant's `i`, an optional `**Время:** ...` line (or
  `#### Время` block) becomes `tm.total`. Variants may omit ingredients/time and reuse the base ones.
- The parser keeps the base `st` as before and appends `variants: [{id, name, st, i?, tm?}]` (`id` is a
  slug of the name, e.g. `v-eyr-fraere`); recipes without variants get no `variants` key.
- `cook.html` shows "Базовый" plus each variant on the recipe page and in the pre-cook card; the chosen
  variant drives steps, step count, timers, ingredient chips and the cooking session; the cook journal /
  `cook_state.json` / `cooking.json` record the variant. Search (list search, voice `recipe_find.py`,
  library wish matching) also matches variant names.
| `scripts/scan_history.py` | Build median shelf / life / open-day stats from Grocy `stock_log` into `scan_history.json` for the scanner. Run every 10 min from laptop cron, e.g. `python3 scripts/scan_history.py --grocy URL --key-file PATH --ssh ha` (optional `--out` for a local copy) |
| `scripts/cook_log.py`, `sync_cook_log.py` + `packages/kitchen_cook_log.yaml` | Cooking journal: `cook.html` posts the end-of-session entry (steps passed + enough time) to a webhook; HA upserts it in `/config/www/kitchen/cook_log.jsonl` and stores the photo in `cook_photos/`; the laptop sync renders `03-Knowledge/Food/Cooking log.md` in the vault |
| `scripts/cooking.py` + `packages/kitchen_cooking.yaml` | Cooking mode state in `cooking.json`: `cook.html` signals start/cancel; the wall banner shows an active cook timer and, after done/journal, a one-time **ingredient review** sheet (`#cookReview`) to consume/inventory/open matched stock |
| `scripts/cook_timers.py` + `packages/kitchen_cook_timers.yaml` | Step timers in `/config/www/kitchen/cook_timers.json` (webhook `kitchen_cooktimer_8f3c2a9d51b7`): survives leaving `cook.html` or a tablet restart; `sensor.kitchen_cook_timer_due` + automation announces finishes on the wall satellite; `wall.html` shows active timer chips |
| `scripts/cook_state.py` + `packages/kitchen_cook_state.yaml` | Live cook-overlay step state in `/config/www/kitchen/cook_state.json` (webhook `kitchen_cookstate_c7d1f4a8e2b9`): `sensor.kitchen_cook_step` (1-based while active), `sensor.kitchen_cook_step_total`, `sensor.kitchen_cook_dish`; deploy `cook_state.py` → `/config/scripts/`, package → `/config/packages/`, reload |
| `scripts/stock_audit.py` + `packages/kitchen_audit.yaml` | **Daily stock audit** (04:30): flags incomplete Grocy products (name, group, shelf life, expiry, calories, barcode), safely auto-fixes group and `default_best_before_days` when empty, writes `/config/www/kitchen/audit.json`; the wall shows at most one calm notice per day (`kw_audit_notified`); **Разобрать** opens `scan.html?audit=1` for a one-by-one review card; fixes go through webhook `kitchen_product_fix_87c2e4b6f1d9` → `stock_fix.py` → `product_fix.json`. Calories are flagged only (data for a future dietician assistant, no AI logic yet). |
| `scripts/kitchen_expiring.py` + `packages/kitchen_voice_fast.yaml` | **Instant voice answers** for routine kitchen questions: expiring stock (`command_line` sensor `kitchen_expiring_text` from `stock.json`), what is in the fridge, today's menu, recipe search, shopping list, kitchen timers. HA conversation triggers answer locally (0.03-0.4 s) before the OpenClaw LLM, so the ha agent only handles free-form chat. |

- **Inventory routine** (wall + scanner, no server state): `Routine.log` writes per-day counters (`added` / `used` / `thrown` / `shopped` / `opened` / `fixed`) to `localStorage` key `kw_routine_stats` (last 60 days, plus `streak_last`); `kw_routine_summary_day` gates the evening **«День учёта»** notice; `kw_routine_milestone` remembers celebrated streak lengths (3/7/14/30). Respects baby-sleep (`Smart.quiet()`): summaries and nudges are silent; no nagging during the day.

- **Cooking ambience** (optional package `packages/kitchen_cook_ambience.yaml`): cooking starts → kitchen Yeelight warms to 75% / 3500 K only if it was off; cooking session ends → the light goes off only if the helper turned it on.
- **Cook timer media duck** (optional package `packages/kitchen_cook_duck.yaml`): when a cook timer rings and the kitchen announces it, playing living-room media ducks to 15% for 12 seconds, then a scene snapshot restores the previous volume; paused or off players are never touched. While a cooking session is active, playing background media is lowered to 45% of its current volume (minimum 0.05) and restored via a scene snapshot when the session ends.

**Cooking assistant (`cook.html`):** step speech goes through webhook `kitchen_cookvoice` to `assist_satellite.announce` on the wall satellite (toggle with 🔊). Several step timers can run at once (`kw_cook_timers` in `localStorage`, mirrored to HA via `kitchen_cooktimer_8f3c2a9d51b7`); tap any duration in the step text to start one, then pause/resume, ±1 minute, or remove from the active timer chips; warns one minute before long timers end; **timer finish speech** is only from Home Assistant (`sensor.kitchen_cook_timer_due`), while the cook page keeps the beep/vibration and ⏰ alarm chip. Swipe left/right on the cook overlay moves between steps; any tap on the step area (not buttons) silences a ringing timer.
- In cooking mode, step ingredients appear as chips you can tick off; the servings stepper rescales ingredient amounts and food-unit numbers in the step text (timers and cookware never scale; «по вкусу» stays as written).
- **Local voice commands** (conversation triggers in `packages/kitchen_cook_voice_cmds.yaml`): **дальше** / **следующий шаг** / **что дальше** → next step; **назад** / **предыдущий шаг** → previous step; **повтори** → replay the current step; **таймер на N минут** → step timer for *N* minutes; **отмени таймер** / **стоп таймер** → cancel all timers for the current recipe; **это готово?** / **готово ли** / **проверь готовность** → readiness vision (`check_ready`). Step navigation and ingredient Q&A still write `cook_cmd.json` for the overlay (jump step / ingredient card when `cook.html` is open).
- **Find step / amount answers on HA** (`scripts/cook_query.py` + `sensor.kitchen_cook_query_answer`): **перейди к шагу, где …** / **найди шаг, где …** and **сколько нужно …** / **сколько грамм …** are matched against the active recipe in `cooking.json` / `recipes.json` (same `ruStem` / prefix rules as `cook.html`); the wall satellite announces the answer even when the cook overlay is closed; the Assist pipeline stays silent (`set_conversation_response: " "`).
- **Hands-free while cooking** (HA conversation, no cook overlay required): **сколько осталось** → reads `sensor.kitchen_cook_timers_left`; **что на этом шаге** / **какие ингредиенты** → reads `sensor.kitchen_cook_step_use`; **стоп** / **замолчи** / **тихо** → Kiosk Satellite `announceStop` via `scripts/ks_cmd.py` (stops the wall announce, assistant replies with silence).
- **📷 Это готово?** in cooking mode: one tablet photo of the pan/step → OpenRouter vision (`scripts/cook_vision.py`, same `openrouter_vision_key` and `qwen/qwen3-vl-30b-a3b-instruct` as `stock_vision.py`) → short Russian verdict on screen and via `cookSay`.
- Timer finish announce also names the **next step** when the timer was started on a recipe step (`Переходи к шагу …`).
- On the wall kitchen screen, **«Сегодня по меню»** hero has **Готовить** (`cook.html?cook=1#key`); other rows in **«Готовить сегодня»** use a chevron and open the recipe page (`cook.html#key`) on tap.
- `cook.html` publishes overlay progress to `cook_state.json` on start, each step change, finish, and cancel (`sensor.kitchen_cook_step` / `sensor.kitchen_cook_step_total` / `sensor.kitchen_cook_dish`).
- Cook start wakes the tablet (FreeKiosk REST from HA); `cook.html` holds a **Screen Wake Lock** while the cook overlay is open. Step photos live under `/config/www/kitchen/cook_steps/<recipe>/<step>.jpg`: starting a cook queues the recipe key (`kitchen_cookimg` → `cook_queue.py`); on the laptop run `python3 scripts/cook_images.py --ssh ha --key-file ~/.config/fal-key-fotium` from cron (Flux Schnell via fal.ai, default 12 images per run). Daily cron can enqueue favourites without generating: `python3 scripts/cook_images.py --ssh ha --key-file ~/.config/fal-key-fotium --enqueue-favorites 6 --max 0`.

### Design templates (Settings screen)

The wall and subpages share a **unified dark neutral UI** (system sans-serif, blue `--accent`, tokens in
`www/ui.css`). See `docs/STYLE.md` for the allowed-components list.

`⚙️ Настройки` on the wall offers **10 colour themes** as overrides of the same token set: **Ночь** (default),
Синтвейв, Детская, Светлая, Тёплое дерево, Океан, Лес, Космос, Закат, Пиксель. Each theme is plain CSS:
`--bg/--card/--line/--txt/...` scoped to `body[data-tpl=…]` and `section.screen[data-tpl=…]`, plus a few
decorative rules where needed. Two modes:

- **Один на все экраны** — one theme for the whole wall;
- **По умолчанию + исключения** — pick a default theme and override any screen (kitchen, baby, apps,
  map, storage, media) with its own theme (`—` means default).

The choice lives in `localStorage` (`kw_tpl`), so it survives reloads and needs no HA state. The settings
screen itself always uses the default theme so it stays readable. `scr-media` keeps its synth stage design.

### Fridge quick-mark (take / put)

After the fridge door closes (≥3 s open), the wall can show a short hint bar (`🚪 Взял или положил?`) with
rate limits (quiet hours, guest mode, no overlay conflicts, at most 3 shows per hour, 240 s between shows).
Toggle it under **⚙️ Настройки → Холодильник** (`kw_fridge_hint` / `kw_fridge_hint_stats`).

- **Take sheet** on `wall.html`: tap the door pill or **− Взял** on the hint to open `#takeSheet` (fridge
  items from `products.json` + `stock.json`, tap −1 via consume webhook, undo via inventory webhook).
- **Deep links:** `storage.html?loc=<id or name>&take=1` (take mode on the storage map),
  `scan.html?mode=put|take&loc=<id or name>` (pre-selected location and scan UI for put vs take).
- **Fridge auto-scan** (`wall.html` → `scan.html?from=fridge`): opens the rear camera immediately with the fridge strip on top; a saved `kw_scan_draft` is **not** auto-opened (tap the bottom **«Черновик: …»** chip if you want to resume it).

## Requirements

- Home Assistant (Core 2026.12+), packages enabled (`homeassistant: packages: !include_dir_named packages`)
- [HACS](https://hacs.xyz/) custom frontend: `kiosk-mode` (optional)
- [Grocy](https://grocy.info/) add-on (stock + expiry)
- Tablet: **Kiosk Satellite** (kiosk browser + native HA voice satellite), optional **FreeKiosk** as device owner for screen on/off over REST
- Python 3 in the HA host container (scripts run via `shell_command`)

## Feel & sound

- **Calm-style reskin** of the kitchen and baby screens on `wall.html` (soft gradient tiles, big values, pill chips): page-only CSS/markup refresh; all element ids and behaviour unchanged. Wall static cache **`2026-12-24-r`**. The «Сегодня по меню» hero is hidden: today’s planned dish is the first row in **Готовить сегодня** with a **Готовить** pill; recipes and shopping tiles span two columns. Bottom board: three equal action pills inside a dim tile plus seven nav tabs with SVG icons (no emoji). Shopping tile shows **5** compact 26px rows. On Baby, tap the baby-camera snapshot to open a **fullscreen live view** (refreshes every 3.5 s while open; snapshot shows immediately on open). In **⚙️ Настройки**, the **«Маскот»** switch (`localStorage` key `kw_mascot_hidden`) hides Franky and his speech bubble completely on every screen.
- **Notice deck** (`#noticeDeck` / `Notice.push`): calm tinted cards above the nav (queue, pill actions, progress bar without CSS transitions). Short `toast()` messages route through the deck; actionable hints such as the fridge **взял/положил** prompt use the same cards (the legacy `#fridgeHint` node stays for CI). Open the **🔔** journal (`#noticeLog`, `kw_notices`) for the last 20 items; badge `#noticeCount` tracks unseen entries. Works with the mascot hidden; when the baby sleeps, notices stay quiet (no tap sound/vibration, dimmer TTL bar).
- **Smart context-aware notices** (`Smart` / `kw_smart_once`): expiry and feeding reminders use live `SNAP.stock` / `SNAP.feeding` text, deduped once per day; proactive cards pause while the baby sleeps (urgent door alerts stay, dim), while cooking or overlays (`#card`, `#camZoom`, `#announce`) hold the queue until free; after 22:00 or guest mode, only urgent alerts (door/camera) fire. TTS/`announce()` is suppressed in quiet mode; templates can use `{dish}`, `{amount}`, etc. via `Smart.fmt`.

`www/fx.js` and `www/fx.css` give taps and outcomes a soft WebAudio sound, `navigator.vibrate` haptic feedback, and a light ripple plus press squish on buttons. Toggle sound and vibration in the wall header (`#btnFx`, persisted in `localStorage` key `kw_fx`). When the baby sleeps, the wall calls `FX.setQuiet(true)` so UI sounds stay off while vibration still works. Every page in `www/` is layout-tuned down to phone width (stacked columns, `clamp()` type, 44 px touch targets).

- **Kiosk Satellite profile:** the wall reads the tablet’s active user (`getActiveUser()` and `kiosksatellite:active-user`, with `select.kitchen_wall_active_user` / `sensor.kitchen_wall_active_role` as an ESPHome fallback) to greet by name and to follow the Guest profile; recognised Ground Control speakers show in the voice pill (`getVoiceMatch()` / `sensor.kitchen_wall_speaker`).

## Checks

One script is both the local gate and the GitHub Actions job (`.github/workflows/ci.yml`, free on a public
repo): Python compile, inline-JS syntax (`node --check` on every `<script>` in `www/*.html`), YAML parse of
`packages/*.yaml`, the no-personal-data scan (LAN IPs, real tailnet/Nabu Casa hosts, tokens, family names,
runtime json files), a `wall_card.py` smoke test and a few `wall.html` invariants.

```bash
python3 scripts/ci/check.py          # /usr/bin/python3 has PyYAML locally; plain python3 skips that check
```

Behaviour tests sit next to the static gate and run in the same CI job:

```bash
python3 -m unittest discover -s tests -v     # scripts/build_match.py, recipe_idea.py, obsidian/sync, week_menu, shopping_meta, cook_log
npm ci && node --test tests/js/*.test.mjs    # cook.html / wall.html / scan.html rendered in jsdom with a stubbed fetch
```

The jsdom tests load the real pages with their inline scripts (plus `icons.js`, `fx.js`, `mascot.js`) and cover:
the compact recipe search and filter sheet, live recipe/match refresh without reload, keeping the open recipe
across list inserts, smart-list multi-select and the bulk shopping / recipe-idea actions, and the scanner's
"add to shopping list" button on both success and webhook failure.

Version and deployment health helpers:

```bash
python3 scripts/bump_version.py 2026-12-29-a    # bump WALL_VER in wall.html + the check.py needles together (--check to verify)
python3 scripts/ha_health.py [--quiet]          # live check: static files, match.json freshness/coverage, Grocy, HA /api/, disk over ssh
```

`check.py` runs `version-sync` too, so a half-bumped wall version fails CI. `ha_health.py` exits non-zero and
prints a report on problems; `--quiet` prints nothing when healthy (watchdog mode for a cron job).

`version.json` on the wall root is **per-page**:

```json
{"wall": "2027-01-02-c", "scan": "2027-01-02-b", "cook": "2026-12-31-a", "v": "2027-01-02-c"}
```

- `wall.html` polls it (immediately on boot and every 60 s) and reloads itself **only** when `wall` differs
  from its `WALL_VER`; a `scan`/`cook` bump never reloads the wall, and the legacy global `v` is ignored for
  wall reloads. `ha_health.py` and the `version-sync` gate check the same contract.
- The wall rewrites its versioned scanner links from `scan` and exposes `pageVer("scan"|"cook")`, so a
  scanner/cook deploy only bumps its own key and the links pick up the new `?v=` on the next wall poll.
- Bump `wall` together with `WALL_VER` (`scripts/bump_version.py <ver>`) and also set `v` to the same value
  for old clients and health checks. Bump only `scan` or `cook` when those pages change.

Recipe payloads:

- The wall reads `recipes_wall.json`: a compact index with `k`, `t`, `tm` and `i` only
  (`scripts/sync_recipes.py` writes it from the merged library, ~4x smaller than `recipes.json`);
  `cook.html` and the recipe tools keep using the full `recipes.json`. If `recipes_wall.json` is
  missing, the wall falls back to `recipes.json`.
- `ui.css` declares Manrope weights 400-700 but points all of them at the same three 400 subset
  files, so the browser downloads each subset once (the font files are identical across weights).
- Only the idle mascot strip is fetched at boot; other state strips load on first use.

Visual pass:

- Bottom nav has five tabs (Kitchen, Baby, Storage, Map, More); Apps, Media, Settings, sound and help live in the
  More sheet. The top bar keeps the clock/date plus mic, notifications and idle toggle.
- Primary actions use the accent blue; status pills are neutral with a coloured dot; expiry stays warm/red only
  where attention is needed. Wall list metadata is 13px, titles 16px; sheets share 18px headings and 44px buttons.
- Notice cards stack under the top bar (auto-hide 8 s). The mascot dims in sheets and while idle.
- Recipe cards use 56px thumbs, two-line titles, a single stock indicator with a mini bar, no tag row, and an
  empty state with reset/clear actions; skeleton rows show while the list loads.

Polling and tablet efficiency:

- `wall.html` and `cook.html` revalidate `recipes.json` / `match.json` / `cooking.json` / `cook_timers.json` with
  `If-None-Match` (the HA static handler answers `304 Not Modified` with 0 bytes). The wall checks the small
  `match.json` first and fetches the 400 KB `recipes.json` only when `match.ts` changes (plus a 5-minute fallback).
- Wall polling and its 1-second UI timers pause while the screen is off (`document.hidden` or
  `sensor.kitchen_wall_screen == off`) and resume on `visibilitychange`.
- The map and storage iframes load lazily when their screen is opened; the baby camera image is only requested
  while its screen is visible, and a failed snapshot backs off for 60 s instead of retrying on every render.

Real-browser layout checks run in CI on a 1007x602 viewport (Playwright Chromium against a tiny fake HA server):

```bash
pip install playwright==1.60.0 && playwright install chromium
python3 -m unittest discover -s e2e -v    # cook list top < 240px, search result above the fold, filter sheet, refresh, wall multi-select clicks, tap targets >= 40px
```

## Install

1. Copy the files to your HA config (or run `install.sh` on the HA host):

   ```bash
   cp www/*      /config/www/kitchen/
   cp packages/* /config/packages/
   cp scripts/*  /config/scripts/
   ```

   `scripts/fridge_state.py` and `packages/kitchen_wall_scan.yaml` go with those copies; `fridge.json` is written on every fridge door state change (nothing to mkdir or seed).

2. Add the secrets the packages expect (`/config/secrets.yaml`):

   ```yaml
   freekiosk_api_key: "..."      # FreeKiosk tablet REST API key (only if you use screen on/off/brightness)
   grocy_api_key: "..."          # Grocy API key (also read by scripts, or set GROCY_API_KEY env)
   openrouter_vision_key: "..."  # OpenRouter fallback for stock_vision.py when OpenClaw vision is down
   openclaw_vision_url: "http://..."   # OpenClaw gateway POST …/v1/chat/completions (full URL)
   openclaw_vision_token: "..."        # Bearer token for the gateway
   kiosk_satellite_pass: "..."   # Kiosk Satellite REST password (scripts/ks_cmd.py → announceStop)
   ```

   **Scanner photo recognition** (`stock_vision.py`) calls the OpenClaw vision agent first (gateway `/v1/chat/completions`, model `openclaw/eyes`, 25 s); if the reply is missing, tool-talk, or not a valid product name it falls back to direct OpenRouter (25 s), records `via`: `openclaw` or `openrouter` in `vision.json`, and fills name, brand, qty/unit, expiry, Grocy group, storage location, and shelf-life on the delight card.

3. Open the files in the edit panels and replace placeholders:

   | Placeholder | Meaning |
   |---|---|
   | `homeassistant.local` | your HA address (used by `scripts/*.py` and wall links) |
   | `TABLET_IP` | tablet LAN IP for the FreeKiosk REST calls in `packages/kitchen_wake.yaml` / `kitchen_watchdog.yaml` |
   | `your-host.your-tailnet.ts.net` | your tailnet hostnames for optional tailnet-only tiles (n8n / VPS guard / OpenClaw) — remove those tiles if unused |
   | `your-home.ui.nabu.casa` | your remote URL (optional) |

4. Generate the data files the wall reads from `/config/www/kitchen/`:

   ```
   kitchen.json   products.json   stock.json   match.json   stats.json
   recipes.json   map.json        vision.json  baby.json    version.json
   wall_card.json   # written at runtime by script.kitchen_wall_card (answer card)
   ```

   `scripts/build_match.py` builds `match.json` (recipes ↔ what's in stock); `scripts/stock_*.py` maintain stock;
   `scripts/recipe_find.py` powers voice recipe search. `baby.json` is optional (baby feeding screen) — shape: `{feeding, next, allergens, days, age}`.

5. Set your tablet kiosk browser's start URL to:

   ```
   https://<your-ha>/local/kitchen/wall.html?v=1
   ```

   (The wall UI talks to HA over WebSocket using `wall-token.txt` next to it — a long-lived token file in
   `/config/www/kitchen/`, see `packages/kitchen_wall.yaml` comments. Keep it out of git.)

6. Reload HA: **Developer tools → YAML → reload all / restart**.

   For **HA-backed cook timers**, copy `scripts/cook_timers.py` → `/config/scripts/`,
   `packages/kitchen_cook_timers.yaml` → `/config/packages/`, then reload YAML (shell commands, command_line
   sensor, and automations). The wall reads `/config/www/kitchen/cook_timers.json` (created on first timer).

   For **cook voice commands**, copy `scripts/cook_cmd.py` and `scripts/cook_query.py` → `/config/scripts/`,
   `packages/kitchen_cook_voice_cmds.yaml` → `/config/packages/`, then reload YAML.

   For **cook voice extras** (time left, step ingredients, stop announce), add `kiosk_satellite_pass` to
   `secrets.yaml`, copy `scripts/ks_cmd.py` → `/config/scripts/`, ensure updated
   `packages/kitchen_cook_timers.yaml`, `packages/kitchen_cook_state.yaml`, and
   `packages/kitchen_cook_voice_cmds.yaml` are in `/config/packages/`, then reload YAML (`TABLET_IP` in
   `ks_cmd.py` must match the tablet, port **2324** for Kiosk Satellite REST).

   For **cook readiness vision**, copy `scripts/cook_vision.py` → `/config/scripts/`,
   `packages/kitchen_cook_vision.yaml` → `/config/packages/`, then reload YAML (uses
   `openrouter_vision_key` in `secrets.yaml` like stock vision).

### Shopping list tags

The wall shopping list is HA `todo.shopping_list` (summary and status only). Who added an item and which recipe
it is for live in a sidecar file `/config/www/kitchen/shopping_meta.json`, updated by
`scripts/shopping_meta.py` / `the add webhook (todo.add_item + meta)` via webhooks in `packages/kitchen_shopping.yaml`.
On the kitchen screen you pick a person and optional recipe when adding; tags show as chips on each row.
On **Поварёнок** (`cook.html`) use **＋** on an ingredient or **＋ всё в покупки** to add through
`kitchen_shopping_add_7c41b9e2d6a3`.

## Voice: what the wall can do

`packages/kitchen_wall_control.yaml` defines `script.kitchen_wall_*` scripts (show kitchen/apps/map/storage,
open a page, reload). They are guarded by `voice_source_tracker.yaml`: a script is only executed when the last
voice command came from the wall satellite (or from Telegram/automation — i.e. no fresh foreign voice), so
asking the ESP32 in another room never controls the kitchen screen.

- **Help on screen** — tap **❓** in the header (or press `h`, or voice `screen:help`) for the «Что я умею»
  cheat sheet; each phrase row is tappable and runs that text as an assistant turn on the wall (no voice).
  The idle screen keeps a single wake hint line; Franky cycles tips in the mascot bubble on idle.
- **Guest mode**: call `script.kitchen_wall_guest` (`on=true`, optional `hours=4`, default 4 h) or turn on
  `input_boolean.kitchen_wall_guest` when someone who is not the admin is at the wall: the header shows a
  «гость» pill (with «до HH:MM» when `input_datetime.kitchen_wall_guest_until` is set), the **Малыш** tab and
  tailnet app tiles (Paperless, n8n, VPS, OpenClaw) are hidden, and the guarded scripts refuse `screen:baby`
  and those private apps while the flag is on; a once-per-minute automation turns guest mode off after that time.
- **Mascot:** Franky is shared as `www/mascot.css` and `www/mascot.js` (`Mascot.mount(...)` on each page).
  On `wall.html` the robot stays above every screen; on cook, scan, and recount he appears in the same corner
  with the same saved position (`localStorage` key `kw_mascot_pos`). He blinks, follows your finger or cursor,
  reacts to a tap, and on the wall mirrors the voice satellite (and in-page mic chat). Bubble, cards, and
  voice-driven states are wall-only in `wall.html`. The answer card,
  announcements, and the «Что я умею» question chips show as Franky's speech bubble beside the robot (not a
  centred modal). Announcements arrive through the `kitchen_announce` mailbox (`announce.json` plus
  `input_text.kitchen_announce`; native `assist_satellite.announce` only when the wall is offline). On the
  idle screen Franky cycles short tips from live stock, recipes, shopping, and baby data about every 14 s.
  Call `mascotSay(text, ttl)` when you want a one-line spoken hint from the mascot. The in-page voice chat
  transcript (`Слушаю…`, `Думаю…`, `Вы: …`, and the answer) is shown in the robot's bubble, and his mouth
  lip-syncs to the volume of TTS the page plays (WebAudio `AnalyserNode` on a parallel tap; in sprite mode
  `Mascot.setTalk` picks the responding-strip mouth frame, and strips are preloaded on mount with SVG fallback
  if a strip fails to load). All states are Street Fighter style frame-by-frame sprite strips
  (`www/mascot/*.webp`, one generated frame per cell: idle 6, listening 6, thinking 6, responding 6,
  happy/poke 4, error 4, sleepy 4, drag 2; `SPRITES` in `mascot.js` maps state -> strip + fps, the SVG rig
  stays as the fallback when a strip is missing). Frames advance from a timer scheduled at the strip fps
  (not a 60 fps animation frame loop), so the idle tablet WebView is not woken every frame. Strip cells are 300 px for 2× DPR but drawn in a 150×150
  hit box via a translated inner layer (`#m-strip`); ground contact uses a static radial shadow (`#m-shadow`).
- **Fridge lines (`packages/kitchen_fridge_queue.yaml`):** every fridge-door opening gets one fresh line
  from Franky. The automation builds the candidate pool from live state (expiring products, the baby's age
  and feeding plan, shopping list count, fridge usage stats, running kitchen timers, usage tips) and
  `scripts/fridge_pick.py` picks the first item not said before, keeping a small store in
  `/config/kitchen_fridge_queue.json`; when everything was shown it rotates least-recently-shown, so a
  phrase never repeats until the whole pool has been used. 3-minute gap, quiet hours 22-07, sleeping baby,
  `franky_mode` night/quiet, cinema/protection and nobody home are skipped. It joins the shared
  "one fridge phrase per opening" guard (`input_datetime.fridge_last_phrase`): it speaks only in a free
  slot, leaves the 07:00-10:30 slot to the morning-tip automation while that can fire, and stamps the
  guard after its line. It supersedes the live-only fridge age/feeding tip automation (that daily tip is
  part of the pool).
- **WebView note:** the Kiosk Satellite WebView on the tablet never advances CSS transitions (a transition
  stays at time 0, so a transitioned property keeps its old value and `#card` stayed invisible). `wall.html`
  therefore disables transitions globally and reveals `#card` / `#announce` / `#toast` with `@keyframes`.

`script.kitchen_recipe_find` (see `packages/kitchen_recipe_search.yaml`) searches `recipes.json` by title, tag or
ingredient, puts a short answer into `input_text.kitchen_recipe_answer` (for a voice agent to read aloud) and
outputs top-3 matches to `/local/kitchen/recipe_find.json`.

### Answer card with next-action chips

`packages/kitchen_wall_card.yaml` + `scripts/wall_card.py` put a light card on the wall after a voice
answer: the assistant's text, then the follow-up choices as big buttons — tap one to continue the scenario
without voice.

1. The conversation agent calls `script.kitchen_wall_card` (expose the script to Assist, and tell your
   agent to use it when the answer has next steps):

   ```yaml
   action: script.kitchen_wall_card
   data:
     text: "Нашла 3 рецепта: гратен, пюре, винегрет"
     title: "Поварёнок"          # optional
     icon: "🍳"                  # optional
     ttl: 240                    # optional, seconds the card stays (20-1800)
     choices:                    # 2-5 short labels, or "Надпись => что сказать ассистенту"
       - "Открыть рецепт"
       - "Другой рецепт => покажи другой рецепт"
   ```

2. The script writes `wall_card.json` into the wall web root through `scripts/wall_card.py` (which clips and
   validates everything: 6 chips max, 48-char labels) and bumps `input_text.kitchen_wall_card` as the wake-up
   signal. The page only subscribes to `state_changed` (a non-admin token cannot subscribe to custom
   events), so the payload lives in the file and the input_text carries just a `<ms-ts>|<nonce>` value.
3. `wall.html` shows the card. Tapping a chip runs `assist_pipeline/run` on the wall pipeline with
   `start_stage: intent` and the chip's phrase as `input.text` (no microphone), plays the returned TTS and
   keeps `conversation_id`, so the follow-up stays in the same conversation. The tap also marks the wall as
   the last voice source, so the guarded `script.kitchen_wall_*` helpers still obey it.

Notes:
- Set Kiosk Satellite's **Keep the answer on screen** to `0` (`voice.answer_linger`), so its own overlay is
  gone by the time the card appears.
- After copying `wall.html`, reload the kiosk browser (Kiosk Satellite **Reload page** /
  `button.<kiosk>_reload_page`). The WebView can keep serving the cached previous page even after
  `version.json` bumps `?v=`, so the version poll alone is not enough for the first deploy.
- The `ha` CLI used by a voice agent (`ha script <name> key=value …`) passes every field as a string, so
  `choices` also accepts one string: `choices="Открыть рецепт; Другой рецепт; Ничего"` (split on `;`, `|` or
  newlines; `Надпись => фраза` keeps the button label and the phrase apart).
- The card closes on tap outside, on ✕, on Esc, or after `ttl` seconds; the 2-minute auto-idle does not fire
  while it is open.
- Why not Kiosk Satellite's `esphome.<node>_notification`? Those cards are single-tap (one action per card)
  and cannot offer several choices.

## License

MIT — see [LICENSE](LICENSE).
