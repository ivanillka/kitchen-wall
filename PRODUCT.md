# Kitchen Wall - product

A wall-mounted touch tablet (1007x602 CSS px, landscape, always-on) that runs the kitchen:
what to eat first, what to cook, the shopping list, the fridge inventory (Grocy), recipes, a scanner,
timers, the living-room lamp, a media console, the child's feeding plan and a voice assistant.
It is a single-page dashboard (`www/wall.html`) plus focused subpages (`cook`, `scan`, `storage`,
`recount`, `kitchen`, `map`) served from Home Assistant (`/local/kitchen/`).

## People and scene
- Two adults use it standing in the kitchen, hands often busy or wet: one taps quickly with one hand,
  the other talks to it ("Hey Franky").
- Viewed from about an arm's length, day and evening; dark room at night. Dark neutral UI, one blue
  accent, no bright white screens.
- Data comes from Home Assistant (todo shopping list, sensors, media players, lights, voice satellite),
  Grocy (stock, batches, recipes ingredients), the Obsidian vault (recipe notes) and a few JSON snapshots
  built by scripts (`recipes.json`, `products.json`, `stock.json`, `match.json`, `scan_history.json`).

## Surfaces (Operate mode)
| Surface | Job |
|---|---|
| Кухня | "Съесть сначала" (expiring stock), recipes to cook today, shopping checklist, actions (Поварёнок/Сканер/Таймеры), lamp mini |
| Малыш (scr-baby) | the child's day: feeding, allergens timeline, next new product, reaction, camera |
| Приложения | app launcher tiles (tailnet / local) |
| Карта / Хранение | embedded plan and storage views |
| Медиа | synth-styled media console (the one loud screen, by design) |
| Настройки | templates (10 themes), fridge hint toggle, reset |
| cook.html | recipe, cooking mode: step-by-step, voice, timers, FAL step photos, post-cook review |
| scan.html | barcode scan -> short decision card (in stock / known / new), redate, open |
| storage/kitchen/recount | stock, plan allocation, recount |

## Truths not to break
- Everything must fit 1007x602 without scrolling (except scrollable lists); touch targets >= 44 px
  primary, >= 36 px compact.
- No CSS transitions on the wall (the tablet WebView never advances them); animate with keyframes.
- Public repo: no personal data (IPs, hosts, tokens, family names); live files carry a personalisation
  map applied at deploy.
- Announcements and voice belong to the wall page and the Kiosk Satellite; a sensor page left open
  must not swallow them (scan.html auto-returns to the wall after 3 min idle).
- Theme system: 10 templates override CSS tokens only; `classic` (Ночь) is the neutral dark base.
