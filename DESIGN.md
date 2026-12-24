# Kitchen Wall - design system (DESIGN.md)

Source of truth for tokens and components: `www/ui.css` (dark neutral base + one blue accent).
Every page links `ui.css`; `wall.html` loads it before its inline theme styles so the 10 themes only
override tokens. Allowed components list lives in `docs/STYLE.md`.

## Tokens (base, classic "Ночь")
| Token | Value | Use |
|---|---|---|
| --bg / --bg2 | #0b0d10 / #111418 | page / recessed fill (inputs) |
| --card / --card2 | #15181d / #1b1f26 | surfaces / chips, hover rows |
| --line | #262b33 | 1px borders everywhere |
| --txt | #e8eaed | primary text |
| --mut | #9aa3ae | secondary text, placeholders |
| --dim | #868f9c (>= 5.05:1 on every surface) | tertiary labels, icons |
| --accent | #3b82f6 | borders, links, fills without white text |
| --accent-btn | #2563eb | filled buttons / active segments (white text 5.17:1) |
| --blue | #60a5fa | accent TEXT on dark (6.4:1+) |
| --green / --amber / --red | #34d399 / #fbbf24 / #f87171 | ok / warn / bad |
| --r / --r-sm | 12px / 8px | radii |
| --fs-xs .. --fs-xl | 11 / 12 / 13 / 14 / 17 / 24 px | type scale (base 13px) |
| --tap / --tap-sm | 44px / 36px | touch targets |
| --chrome-top / --chrome-nav | 52px / 56px | fixed chrome (content = 493px at 602px height) |

## Components (classes)
`.ui-card` surface - `.ui-sec-h` section head (title + small count) - `.ui-row` list row (42px) -
`.ui-chip` pill 28px (+ `.ok .warn .bad .accent`) - `.ui-btn` 44px (+ `.primary .ghost .danger`, `.sm` 36px) -
`.ui-field` input 44px - `.ui-sheet` bottom sheet - `.ui-banner` tinted full-border note -
`.ui-empty` empty state - `.ui-stat` number + label - `.ui-toggle` switch - `.ui-seg` segmented control -
`.ui-iconbtn` 44px square icon button.

## Rules
- Sans only (`--font`), no serifs, no gradients outside the media synth stage, no zero-offset glows.
- Contrast: body/placeholder >= 4.5:1, large >= 3:1; never gray text on colored surfaces without tint.
- Each step is spoken once per cooking session (kw_cook_spoken); manual replay via «Озвучить шаг».
- Density & touch: see docs/STYLE.md "Density and touch"; media stage `#scr-media` is the exception.
- Impeccable detector baseline (PR #59): 0 errors; remaining warnings are the #scr-media synth stage
  (dark-glow, one low-contrast) plus two advisories (pixel swatch stripes, Russian em dashes).
