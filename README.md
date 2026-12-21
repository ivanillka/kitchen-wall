# Kitchen Wall

A wall-mounted Android tablet turned into a **kitchen dashboard + voice satellite** for Home Assistant:
a custom HTML "wall" UI (today's menu, what expires first, baby feeding log, app launcher, apartment map,
Grocy-backed storage map), a barcode scanner, and voice control ("Hey Franky") via Kiosk Satellite.

Built for Home Assistant Green + Samsung Galaxy Tab A11 (any Android tablet with a modern WebView works).

![status](https://img.shields.io/badge/Home%20Assistant-2026.12%2B-blue)

## What's inside

| Path | What it is |
|---|---|
| `www/wall.html` | Main wall UI (single self-contained HTML, no build step): kitchen, apps, map, storage, baby screens + HA WebSocket live states |
| `www/cook.html` | Step-by-step recipes ("Поварёнок") with `#<index>` deep links |
| `www/kitchen.html`, `storage.html`, `map.html` | Grocy stock / storage map / apartment map |
| `www/scan.html` | Barcode scanner (camera + Open Food Facts + Grocy add) |
| `www/recount.html` | Per-location inventory count |
| `packages/kitchen_*.yaml` | HA packages: wall control scripts, stock/vision hooks, wake word, announcements, watchdog, timers |
| `packages/voice_source_tracker.yaml` | Remembers which satellite spoke last (so the wall only obeys voice from the wall, not from another room) |
| `scripts/*.py` | Helper scripts run by HA `shell_command`: Grocy stock ops, vision (OpenRouter), recipe search, stock match builder |

## Requirements

- Home Assistant (Core 2026.12+), packages enabled (`homeassistant: packages: !include_dir_named packages`)
- [HACS](https://hacs.xyz/) custom frontend: `kiosk-mode` (optional)
- [Grocy](https://grocy.info/) add-on (stock + expiry)
- Tablet: **Kiosk Satellite** (kiosk browser + native HA voice satellite), optional **FreeKiosk** as device owner for screen on/off over REST
- Python 3 in the HA host container (scripts run via `shell_command`)

## Install

1. Copy the files to your HA config (or run `install.sh` on the HA host):

   ```bash
   cp www/*      /config/www/kitchen/
   cp packages/* /config/packages/
   cp scripts/*  /config/scripts/
   ```

2. Add the secrets the packages expect (`/config/secrets.yaml`):

   ```yaml
   freekiosk_api_key: "..."      # FreeKiosk tablet REST API key (only if you use screen on/off/brightness)
   grocy_api_key: "..."          # Grocy API key (also read by scripts, or set GROCY_API_KEY env)
   openrouter_vision_key: "..."  # OpenRouter key for stock_vision.py (barcode photo fallback + best-before OCR)
   ```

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

## Voice: what the wall can do

`packages/kitchen_wall_control.yaml` defines `script.kitchen_wall_*` scripts (show kitchen/apps/map/storage,
open a page, reload). They are guarded by `voice_source_tracker.yaml`: a script is only executed when the last
voice command came from the wall satellite (or from Telegram/automation — i.e. no fresh foreign voice), so
asking the ESP32 in another room never controls the kitchen screen.

`script.kitchen_recipe_find` (see `packages/kitchen_recipe_search.yaml`) searches `recipes.json` by title, tag or
ingredient, puts a short answer into `input_text.kitchen_recipe_answer` (for a voice agent to read aloud) and
outputs top-3 matches to `/local/kitchen/recipe_find.json`.

## License

MIT — see [LICENSE](LICENSE).
