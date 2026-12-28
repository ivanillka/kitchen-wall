# Kitchen Wall - UI style and allowed components (OpenUI rule)

Every screen uses only the components listed in this document. To add a new visual pattern, propose it first as its own row in the components table below; anything not listed is not allowed. No serif type, no warm paper palette, no decorative gradients outside the media synth stage (`#scr-media` inner stage), no glow shadows.

## Tokens

| Name | Value (default / «Ночь») | Use |
|------|--------------------------|-----|
| `--bg` | `#0b0d10` | Page background |
| `--bg2` | `#1A1C21` | Inputs, inset surfaces |
| `--card` | `#1E2025` | Cards, panels |
| `--card2` | `#282A2F` | Chips, secondary cards |
| `--line` | `#2C3039` | Borders, dividers |
| `--line2` | `#434750` | Toggle track |
| `--txt` | `#E2E2E9` | Primary text |
| `--mut` | `#C3C6D1` | Secondary text |
| `--dim` | `#8D919B` | Muted labels |
| `--accent` | `#A8C8FF` | Primary actions, links |
| `--accent-ts` | `rgba(168,200,255,.14)` | Accent tints |
| `--on-primary` | `#003062` | Text on primary buttons |
| `--green` | `#45DFA4` | OK / success |
| `--amber` | `#FFB95F` | Warning |
| `--red` | `#FFB3AD` | Error / urgent |
| `--blue` | `#A8C8FF` | Info |
| `--violet` | `#B8A6FF` | Sleep / accent alt |
| `--r` | `12px` | Card radius |
| `--r-sm` | `8px` | Buttons, fields |
| `--shadow` | dark drop shadow | Sheets |
| `--font` | `Manrope` (local woff2 in `www/fonts/`) | All UI text |

`www/ui.css` defines the default token set (palette + Manrope typography from the Stitch "Kitchen Wall" design system). `wall.html` loads `ui.css` first, then inline theme CSS: the ten Settings templates override these variables per `data-tpl`. Subpages link `ui.css` and alias local names (`--fg`, `--ink`, `--acc`, …) to the shared tokens.

## Density and touch (tablet 1007×602)

Wall layout targets a landscape **1007×602 CSS px** WebView (Kitchen Wall on a wall tablet).

**Size scale** (`www/ui.css` `:root`): `--fs-xs` 11px, `--fs-sm` 12px, `--fs` 13px (body), `--fs-md` 14px, `--fs-lg` 17px, `--fs-xl` 24px; spacing `--sp-1` 4px through `--sp-5` 12px; touch `--tap` 44px, `--tap-sm` 36px; chrome `--chrome-top` 52px, `--chrome-nav` 56px.

**Chrome:** top bar `min-height: var(--chrome-top)`; bottom nav `min-height: var(--chrome-nav)`.

**Rules:** primary actions and main buttons use at least **44px** hit height (`--tap`); compact chips, list rows, and nav-adjacent controls use at least **36px** (`--tap-sm`); minimum gap between tappable items **6px** (`--sp-2`); body text **13px** (`--fs`). Kitchen, Малыш, Приложения, and Настройки should not scroll at the default content load (e.g. 6 shopping + 6 recipes, ~12–14 apps); inner lists may scroll inside their own boxes. **`#scr-media` synth stage** keeps its decorative layout (exception); it must still fit the viewport above the nav.

## Allowed components

| Component (class) | Where it lives | One-line use |
|-------------------|----------------|--------------|
| `.ui-card` | `www/ui.css` | Bordered content block on any page |
| `.ui-sec-h` | `www/ui.css` | Section title row with optional `.ui-sec-t` and `<small>` |
| `.ui-row` | `www/ui.css` | Full-width list row with top divider |
| `.ui-chip` | `www/ui.css` | Status pill; modifiers `.ok`, `.warn`, `.bad`, `.accent` |
| `.ui-btn` | `www/ui.css` | Touch target button; `.primary`, `.ghost`, `.danger` |
| `.ui-field` | `www/ui.css` | Text / number / date input |
| `.ui-sheet` | `www/ui.css` | Bottom sheet panel |
| `.ui-banner` | `www/ui.css` | Inline hint with accent left bar |
| `.ui-empty` | `www/ui.css` | Centered empty state message |
| `.ui-stat` | `www/ui.css` | Stat block: `<b>` value + `<span>` label |
| `.ui-toggle` | `www/ui.css` | Pill switch (checkbox + `.tr` knob) |
| `.ui-seg` | `www/ui.css` | Segmented control; `.on` on active segment |
| `.ui-iconbtn` | `www/ui.css` | 44×44 icon-only control |

Page-specific class names (e.g. wall `k-btn`, scan `.btn`) should match these visuals (accent primary, `--line` borders, 44px min height) even when the shared class is not applied in markup.

## Pages

**Wall screens** (`www/wall.html`): Кухня, Малыш, Приложения, Карта, Хранение, Медиа (synth stage inside `#scr-media` is a documented exception; header/nav follow tokens), Настройки.

**Subpages** (all include `ui.css`): `storage.html`, `scan.html`, `cook.html`, `recount.html`, `kitchen.html`, `map.html`.