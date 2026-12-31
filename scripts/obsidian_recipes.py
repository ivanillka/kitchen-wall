#!/usr/bin/env python3
"""Parse Obsidian recipe notes (03-Knowledge/Food/Recipes/*.md) into the kitchen recipes.json schema.

The kitchen pages (cook.html, wall.html, build_match.py) read a compact JSON list:

    [{"k": slug, "t": title, "s": servings, "tm": {"prep","cook","total"},
      "tg": [tags], "src": "", "i": [[name, amount, unit, optional], ...], "st": [steps]}]

This module is dependency free: a tiny front-matter reader for the simple YAML the vault uses,
a section splitter and an ingredient/steps parser. Run it directly to see the parsed result:

    python3 obsidian_recipes.py <vault recipes dir> [out.json]
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import unicodedata

_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ý": "y", "č": "c", "ď": "d", "ě": "e",
    "ň": "n", "ř": "r", "š": "s", "ť": "t", "ů": "u", "ž": "z", "ß": "ss",
}

UNIT_MAP = {
    "г": "g", "гр": "g", "g": "g", "кг": "kg", "kg": "kg",
    "мл": "ml", "ml": "ml", "л": "l", "l": "l",
    "ст. л.": "tbsp", "ст.л.": "tbsp", "ст л": "tbsp", "ст.ложка": "tbsp", "столовая ложка": "tbsp", "tbsp": "tbsp",
    "ч. л.": "tsp", "ч.л.": "tsp", "ч л": "tsp", "чайная ложка": "tsp", "tsp": "tsp",
    "зубчик": "clove", "зубчика": "clove", "зубчиков": "clove", "зуб": "clove", "clove": "clove", "cloves": "clove",
    "шт": "pcs", "шт.": "pcs", "штука": "pcs", "штук": "pcs", "pcs": "pcs", "pc": "pcs",
    "щепотка": "pinch", "щепотки": "pinch", "щепотку": "pinch", "pinch": "pinch",
    "пучок": "bunch", "пучка": "bunch", "bunch": "bunch",
    "стакан": "cup", "стакана": "cup", "cup": "cup", "cups": "cup",
    "ломтик": "slice", "ломтика": "slice", "slice": "slice", "slices": "slice",
    "банка": "can", "банки": "can", "банку": "can", "can": "can",
    "упаковка": "pack", "пачка": "pack", "пачку": "pack", "пакетик": "pack", "pack": "pack",
    "головка": "head", "головки": "head", "веточка": "sprig", "веточки": "sprig", "горсть": "handful",
    "долька": "clove", "дольки": "clove", "лист": "leaf", "листа": "leaf",
}

CUISINE_MAP = {
    "italian": "Italian", "italian (sicilian-style)": "Italian", "italian (sicilian)": "Italian", "итальянская": "Italian",
    "french": "French", "французская": "French", "french / italian base": "French",
    "french-russian": "Russian", "russian": "Russian", "czech": "Czech", "japanese": "Japanese", "israeli": "Israeli",
    "middle eastern": "Middle Eastern", "levantine": "Middle Eastern", "mediterranean-style": "Mediterranean",
    "international": "International", "fusion": "Fusion", "european": "European", "европейская": "European",
    "универсальная": "Universal", "american": "American", "polish": "Polish", "portuguese": "Portuguese",
    "german / austrian": "German", "mexican": "Mexican", "hungarian": "Hungarian", "indian": "Indian",
    "турецкая": "Turkish", "turkish": "Turkish", "chinese": "Chinese", "spanish": "Spanish",
    "ukrainian": "Ukrainian", "finnish": "Finnish", "asian": "Asian", "mediterranean": "Mediterranean",
}
CUISINE_TAG_MAP = {
    "italian": "Italian", "french": "French", "russian": "Russian", "czech": "Czech", "japanese": "Japanese",
    "israeli": "Israeli", "middle-eastern": "Middle Eastern", "mediterranean": "Mediterranean", "mexican": "Mexican",
    "indian": "Indian", "polish": "Polish", "portuguese": "Portuguese", "american": "American", "german": "German",
    "hungarian": "Hungarian", "turkish": "Turkish",
}

OPTIONAL_MARKERS = ("по вкусу", "по желанию", "для подачи", "для формы", "для украшения", "для сервировки",
                    "опционально", "по желанию", "garnish", "to serve", "optional", "или по вкусу")

# **Технические** / equipment bullets are dropped; **Для подачи** rows are optional.
_TECH_GROUP_RE = re.compile(r"техническ|техника|инструмент|utensil|equipment", re.I)
_GARNISH_GROUP_RE = re.compile(r"для подачи|подача|garnish|serve", re.I)
_ING_SUBHEAD_RE = re.compile(r"^\s*\*\*(.+?)\*\*\s*:?\s*$")


def slugify(title: str) -> str:
    s = "".join(_TRANSLIT.get(ch, ch) for ch in title.lower())
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:60].strip("-") or "recipe"


def read_front_matter(text: str) -> tuple[dict, str]:
    """Minimal YAML front matter: scalars, inline lists and block lists of scalars."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    head, body = text[3:end], text[end + 4:]
    data: dict = {}
    key = None
    for raw in head.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if val.startswith("[") and val.endswith("]"):
                data[key] = [v.strip().strip("\"'") for v in val[1:-1].split(",") if v.strip()]
                key = None
            elif val == "":
                data[key] = []
            else:
                data[key] = val.strip("\"'")
            continue
        m = re.match(r"^\s*-\s+(.*)$", line)
        if m and key:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(m.group(1).strip().strip("\"'"))
    return data, body


def link_name(s: str) -> str:
    """[[Target|Display]] -> Display, [[Target]] -> Target, drop bold/italic marks."""
    s = s.replace("\\|", "\x00")
    s = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", lambda m: m.group(2).replace("\x00", "|"), s)
    s = re.sub(r"\[\[([^\]]+)\]\]", lambda m: m.group(1).replace("\x00", "|"), s)
    s = s.replace("\x00", "|")
    s = re.sub(r"\*\*|__|(?<!\w)\*(?!\s)|(?<!\s)\*(?!\w)", "", s)
    return s.strip()


def clean_title(title: str) -> str:
    """Drop emoji and stray marks around the title, normalise typographic dashes."""
    t = title.replace("\u2011", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -—–:")
    return t or title.strip()


def title_key(title: str) -> str:
    """Comparison key: case, punctuation width and emoji do not matter."""
    t = clean_title(title).lower()
    t = re.sub(r"[^0-9a-zа-яё]+", " ", t)
    return " ".join(t.split())


def clean_heading(h: str) -> str:
    """Drop emoji and markdown decoration: "📋 Ингредиенты (точные из видео)" -> "Ингредиенты (точные из видео)"."""
    h = re.sub(r"^[^\w]+", "", h.strip())
    return h.replace("**", "").strip()


def sections(body: str) -> list[tuple[str, str]]:
    """[(heading, content)] for the level-2 sections (the heading is emoji-stripped)."""
    parts = re.split(r"^##\s+(.+)$", body, flags=re.M)
    out: list[tuple[str, str]] = [("", parts[0])]
    for i in range(1, len(parts) - 1, 2):
        out.append((clean_heading(parts[i]), parts[i + 1]))
    return out


def norm_unit(u: str) -> str:
    if not u:
        return ""
    k = u.strip().lower().replace(" ", " ")
    k2 = k.replace(" ", "") if k.startswith(("ст", "ч")) else k
    return UNIT_MAP.get(k) or UNIT_MAP.get(k2) or ""


NUM = r"\d+(?:[.,]\d+)?"
RANGE = rf"{NUM}(?:\s*[-–—/]\s*{NUM})?"
UNIT_RE = (r"(ст\.\s*л\.?|ч\.\s*л\.?|кг|гр|г|мл|л|зубчиков|зубчика|зубчик|шт\.?|щепотк[а-я]*|пуч[а-я]+|"
           r"стакан[а-я]*|ломтик[а-я]*|банк[а-я]+|упаковк[а-я]*|пачк[а-я]*|пакетик[а-я]*|головк[а-я]+|"
           r"веточк[а-я]+|горст[а-я]+|дольк[а-я]+|лист[а-я]*|tbsp|tsp|cloves?|pcs|pinch|bunch|cups?|"
           r"slices?|cans?|pack|g|kg|ml|l)(?![a-zа-я])")


def parse_amount(text: str) -> tuple[str, str]:
    """First quantity + unit found in the text right after the ingredient name."""
    t = text.strip()
    m = re.search(rf"^\s*[—–:-]?\s*({RANGE})\s*(?:{UNIT_RE})?", t, re.I)
    if not m:
        return "", ""
    amount = m.group(1).replace("–", "-").replace("—", "-").replace(" ", "")
    unit_raw = (m.group(2) or "").strip().lower()
    unit = norm_unit(unit_raw.replace(" ", "")) or norm_unit(unit_raw)
    return amount, unit



def split_top(text: str, pattern: str) -> list[str]:
    """Split on a regex only outside (...) and [[...]] (names like 'Картофель (мучнистый, тип C)')."""
    out: list[str] = []
    depth = 0
    buf = ""
    i = 0
    rx = re.compile(pattern)
    while i < len(text):
        ch = text[i]
        if text.startswith("[[", i):
            buf += "[["
            i += 2
            continue
        if text.startswith("]]", i):
            buf += "]]"
            i += 2
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if depth == 0:
            m = rx.match(text, i)
            if m and m.end() > i:
                out.append(buf)
                buf = ""
                i = m.end()
                continue
        buf += ch
        i += 1
    out.append(buf)
    return out

def parse_ingredient_line(line: str, default_optional: bool = False) -> list[list]:
    """One bullet/table row -> [[name, amount, unit, optional], ...]."""
    s = line.strip()
    optional = 1 if default_optional or any(k in s.lower() for k in OPTIONAL_MARKERS) else 0
    # table row: | ingredient | amount |   (escaped pipes inside wikilinks: [[A\\|B]])
    if s.startswith("|"):
        row = s.replace("\\|", "\x00")
        cells = [c.strip().replace("\x00", "|") for c in row.strip("|").split("|")]
        if len(cells) >= 2:
            left, right = cells[0], cells[1]
            amount, unit = parse_amount(right)
            names = [link_name(x) for x in split_top(left, r"\s+или\s+")]
            out = []
            for n in names:
                n = re.sub(r"\s+", " ", n).strip().lower()
                if n:
                    out.append([n, amount, unit, 1 if optional or "по вкусу" in right.lower() else 0])
            return out
        return []
    s = re.sub(r"^[-*+]\s+", "", s)
    # split name part and quantity part on a dash/colon separator
    parts = re.split(r"\s+[—–-]\s+|:\s+", s, maxsplit=1)
    left = parts[0]
    right = parts[1] if len(parts) > 1 else ""
    amount, unit = parse_amount(right) if right else ("", "")
    bold_used = False
    if not amount:
        # Grechka-style bullets: "- Гречка **1 стакан** (200 г) — ядрица, не продел"
        mb = re.search(r"\*\*([^*]+)\*\*", left)
        if mb and re.search(r"\d", mb.group(1)):
            amount, unit = parse_amount(mb.group(1))
            if amount:
                left = re.sub(r"\*\*[^*]+\*\*", " ", left)
                left = re.sub(r"\s*\([^)]*\)\s*$", "", left.strip())
                bold_used = True
    alts = [link_name(x) for x in split_top(left, r"\s+или\s+")]
    out = []
    for i, n in enumerate(alts):
        n = re.sub(r"\s+", " ", n).strip().lower()
        if not n:
            continue
        out.append([n, amount if i == 0 else "", unit if i == 0 else "", optional])
    if not out and left.strip():
        out.append([link_name(left).strip().lower(), amount, unit, optional])
    _ = bold_used
    return out


def parse_ingredients(secs: list[tuple[str, str]], fm: dict) -> list[list]:
    rows: list[list] = []
    head_re = re.compile(r"^(ингредиенты|состав|продукты|ingredients|что нужно)\b", re.I)
    for title, content in secs:
        if not head_re.match(title):
            continue
        default_opt = 1 if re.search(r"подач|украшен|garnish|to serve", title, re.I) else 0
        skip_technical = False
        for line in content.splitlines():
            if not line.strip() or line.strip().startswith("#"):
                continue
            sub = _ING_SUBHEAD_RE.match(line.strip())
            if sub:
                label = sub.group(1)
                if _TECH_GROUP_RE.search(label):
                    skip_technical = True
                elif _GARNISH_GROUP_RE.search(label):
                    skip_technical = False
                    default_opt = 1
                else:
                    skip_technical = False
                    if not _GARNISH_GROUP_RE.search(label):
                        default_opt = 0
                continue
            if skip_technical:
                continue
            if re.match(r"^\s*(?:\*\*)?(для подачи|для украшения|для формы|по желанию)", line, re.I):
                default_opt = 1
                line = re.sub(r"^\s*\*\*.*?\*\*\s*", "", line)
                if not line.strip():
                    continue
            if line.strip().startswith("|") and re.match(r"^\|[\s:|-]+\|$", line.strip()):
                continue
            if line.strip().startswith("|") and re.search(r"что|ингредиент", line.strip().split("|")[1], re.I):
                continue
            if not re.match(r"^\s*(?:[-*+]|\|)", line):
                continue
            rows.extend(parse_ingredient_line(line, default_opt))
    if not rows:
        # no ingredients section: scan the body for "Name — <amount> <unit>" bullets
        for title, content in secs:
            for line in content.splitlines():
                if not re.match(r"^\s*[-*+]\s+", line):
                    continue
                if not re.search(r"\d", line):
                    continue
                if len(line) > 160:
                    continue
                rows.extend(parse_ingredient_line(line, 0))
    if not rows:
        for item in fm.get("ingredients") or []:
            n = link_name(str(item)).lower().strip()
            if n:
                rows.append([n, "", "", 0])
    seen: set[tuple] = set()
    merged: list[list] = []
    for r in rows:
        key = (r[0], r[1])
        if key in seen:
            continue
        seen.add(key)
        merged.append(r)
    return merged


PRIMARY_METHOD_RE = re.compile(
    r"(технолог|приготовл|инструкц|method|steps|preparation)", re.I)

STEP_HEAD_RE = re.compile(
    r"(технологи|приготовлен|шаги|способ приготовления|как готов|метод|методик|"
    r"инструкц|preparation|instructions|steps|directions|method|technique|готовк|"
    r"assembly|сборк|serving|подач)", re.I)

_METHOD_SECTION_RE = re.compile(r"^\s*={2,}\s*(.+?)\s*={2,}\s*$")
_TIMER_ANNOT_RE = re.compile(
    r"~(?:\{([^%}]+)%([^}]+)\}|([^{]+?)\{([^%}]+)%([^}]+)\})",
    re.I,
)
_COOKWARE_ANNOT_RE = re.compile(
    r"#([\wа-яА-ЯёЁ][\wа-яА-ЯёЁ\s]*?)(?:\{\})?(?=[\s,.;:!?)}\]]|$|~|#)",
    re.I,
)


def _duration_annot_sec(num: str, unit: str) -> int:
    n = float(str(num).replace(",", "."))
    u = unit.strip().lower()
    if re.match(r"час|ч\.?|hour", u):
        return int(round(n * 3600))
    if re.match(r"мин|min", u):
        return int(round(n * 60))
    return int(round(n))


def _strip_step_annotations(text: str) -> tuple[str, list[dict], list[str]]:
    """Remove Cooklang-like inline markers; return clean text, timers, cookware names."""
    timers: list[dict] = []

    def _timer_repl(m: re.Match) -> str:
        if m.group(1) is not None:
            name = ""
            num, unit = m.group(1), m.group(2)
        else:
            name = (m.group(3) or "").strip()
            num, unit = m.group(4), m.group(5)
        timers.append({"n": name, "s": _duration_annot_sec(num, unit)})
        return ""

    s = _TIMER_ANNOT_RE.sub(_timer_repl, text)
    cookware: list[str] = []

    def _cw_repl(m: re.Match) -> str:
        name = re.sub(r"\s+", " ", m.group(1)).strip()
        if name:
            cookware.append(name)
        return ""

    s = _COOKWARE_ANNOT_RE.sub(_cw_repl, s)
    s = re.sub(r"\s+(?:на|в)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s, timers, cookware


def _flush_method_step(
    cur: list[str],
    steps: list[str],
    sec: list[str],
    stm: list[list],
    cw: list[list],
    current_sec: str,
) -> None:
    raw = re.sub(r"\s+", " ", " ".join(cur)).strip()
    if not raw:
        return
    text, tms, cws = _strip_step_annotations(raw)
    text = link_name(text).replace("  ", " ").strip()
    if not text or len(text) <= 3:
        return
    steps.append(text)
    sec.append(current_sec)
    stm.append(tms)
    cw.append(cws)


def _numbered_steps_annotated(content: str, current_sec: str) -> tuple[list[str], list[str], list[list], list[list], str]:
    steps: list[str] = []
    sec: list[str] = []
    stm: list[list] = []
    cw: list[list] = []
    cur: list[str] = []
    for raw in content.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith(">"):
            if cur:
                _flush_method_step(cur, steps, sec, stm, cw, current_sec)
                cur = []
            continue
        sm = _METHOD_SECTION_RE.match(line.strip())
        if sm:
            if cur:
                _flush_method_step(cur, steps, sec, stm, cw, current_sec)
                cur = []
            current_sec = sm.group(1).strip()
            continue
        m = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if m:
            if cur:
                _flush_method_step(cur, steps, sec, stm, cw, current_sec)
            cur = [m.group(1).strip()]
        elif cur:
            cur.append(re.sub(r"^\s*[-*+]\s+", "", line).strip())
    if cur:
        _flush_method_step(cur, steps, sec, stm, cw, current_sec)
    return steps, sec, stm, cw, current_sec


def _numbered_steps(content: str) -> list[str]:
    steps, _, _, _, _ = _numbered_steps_annotated(content, "")
    return steps


def _heading_steps_annotated(
    content: str, current_sec: str,
) -> tuple[list[str], list[str], list[list], list[list], str]:
    """### 1. Title / ### 1) Title blocks: title + the prose beneath it (tables/quotes/wiki links skipped).

    A numbered list nested under the heading (``1. ...`` lines) is expanded into separate steps with the
    heading title kept as the step section, so sub-steps are not squashed into one paragraph and no step
    is lost. Prose after an unnumbered ### sub-heading (timings, variations) is not glued to the step.
    """
    parts = re.split(r"^###\s+(?=\d+[.)]\s*)(.+)$", content, flags=re.M)
    if len(parts) < 3:
        return [], [], [], [], current_sec
    steps: list[str] = []
    sec: list[str] = []
    stm: list[list] = []
    cw: list[list] = []

    def add(text: str, secval: str | None = None) -> None:
        t, tms, cws = _strip_step_annotations(text)
        t = link_name(t).replace("  ", " ").strip()
        if t and len(t) > 3:
            steps.append(t)
            sec.append(current_sec if secval is None else secval)
            stm.append(tms)
            cw.append(cws)

    for k in range(1, len(parts) - 1, 2):
        title = re.sub(r"^\d+[.)]\s*", "", parts[k]).strip()
        prose: list[str] = []
        subs: list[list[str]] = []
        for raw in parts[k + 1].splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("###"):
                break  # an unnumbered sub-heading starts a new context, not part of this step
            if line.startswith(("#", ">", "|")):
                continue
            if "[[" in line and "]]" in line:
                continue  # wiki-link cross references are not cooking steps
            m = re.match(r"^\d+[.)]\s+(.*)$", line)
            if m:
                subs.append([m.group(1).strip()])
            else:
                cleaned = re.sub(r"^[-*+]\s+", "", line).strip()
                if not cleaned:
                    continue
                if subs:
                    subs[-1].append(cleaned)
                else:
                    prose.append(cleaned)
        prose_text = re.sub(r"\s+", " ", " ".join(prose)).strip()
        if subs:
            if prose_text:
                add((title + ": " + prose_text) if title else prose_text)
            for sub in subs:
                add(" ".join(sub), title or None)
        else:
            combined = (title + ": " + prose_text) if title and prose_text else (title or prose_text)
            if combined:
                add(combined)
    return steps, sec, stm, cw, current_sec


def _heading_steps(content: str) -> list[str]:
    steps, _, _, _, _ = _heading_steps_annotated(content, "")
    return steps


def _clean_steps_annotated(
    steps: list[str], sec: list[str], stm: list[list], cw: list[list],
) -> tuple[list[str], list[str], list[list], list[list]]:
    out_s: list[str] = []
    out_sec: list[str] = []
    out_stm: list[list] = []
    out_cw: list[list] = []
    seen: set[str] = set()
    for i, x in enumerate(steps):
        if not x or len(x) <= 3 or x in seen:
            continue
        seen.add(x)
        out_s.append(x)
        out_sec.append(sec[i] if i < len(sec) else "")
        out_stm.append(stm[i] if i < len(stm) else [])
        out_cw.append(cw[i] if i < len(cw) else [])
    return out_s, out_sec, out_stm, out_cw


METHOD_TITLE_RE = re.compile(
    r"(технолог|приготовл|инструкц|instruction|method|steps|preparation|directions|"
    r"шаг|пошагов|готовим|готовк|готовить|процесс|этап|assembly|сборк|подготовк|"
    r"варим|варк|намазк|финал|как делать|как готов|как правильно|быстрый порядок|"
    r"соус|sauce|salsa|тесто|dough|маринад|marinade|глазур|glaze)", re.I)

NON_METHOD_TITLE_RE = re.compile(
    r"(правил[аоы]\b|философ|суть метод|наука|совет|вариац|вариант|если |применен|применя|связан|"
    r"подач|подава|сервиров|история|заметк|записк|notes|хранен|что такое|цель|видео|карточк|"
    r"температур|время|результат|\bлог\b|куда использ|секрет|ингредиент|ingredient|состав|"
    r"что нужно|пропорц|заготовк|база|базов|безопасн|ошибк|миф|почему|с чем)", re.I)


def parse_steps(secs: list[tuple[str, str]]) -> tuple[list[str], list[str], list[list], list[list]]:
    def is_ing(title: str) -> bool:
        return title.lower().startswith(("ингредиент", "ingredient", "состав", "что нужно"))

    def take_annotated(content: str, current_sec: str = "") -> tuple[list[str], list[str], list[list], list[list], str]:
        hs, hsec, hstm, hcw, current_sec = _heading_steps_annotated(content, current_sec)
        if hs:
            return hs, hsec, hstm, hcw, current_sec
        return _numbered_steps_annotated(content, current_sec)

    # Two identically named sections usually mean a second recipe pasted into the same note:
    # only the first one belongs to this recipe.
    seen_titles: set[str] = set()
    sections: list[tuple[str, str]] = []
    for title, content in secs:
        nt = re.sub(r"\s+", " ", (title or "").strip().lower()).rstrip(":")
        if nt and nt in seen_titles:
            continue
        if nt:
            seen_titles.add(nt)
        sections.append((title, content))

    # a recipe may split its method across several titled sections (Подготовка + Готовим + Соус + Сборка):
    # collect the steps of every method section in document order instead of taking only the first match
    p_s: list[str] = []
    p_sec: list[str] = []
    p_stm: list[list] = []
    p_cw: list[list] = []
    current_sec = ""
    for title, content in sections:
        if is_ing(title):
            continue
        if NON_METHOD_TITLE_RE.search(title):
            continue
        if not METHOD_TITLE_RE.search(title):
            continue
        s, sc, st, cw, current_sec = take_annotated(content, current_sec)
        if s:
            p_s += s
            p_sec += sc
            p_stm += st
            p_cw += cw
    if p_s:
        return _clean_steps_annotated(p_s, p_sec, p_stm, p_cw)

    secondary_s: list[str] = []
    secondary_sec: list[str] = []
    secondary_stm: list[list] = []
    secondary_cw: list[list] = []
    current_sec = ""
    for title, content in sections:
        if is_ing(title):
            continue
        hs, hsec, hstm, hcw, current_sec = _heading_steps_annotated(content, current_sec)
        if len(hs) >= 2:
            secondary_s += hs
            secondary_sec += hsec
            secondary_stm += hstm
            secondary_cw += hcw
            continue
        ns, nsec, nstm, ncw, current_sec = _numbered_steps_annotated(content, current_sec)
        if len(ns) >= 2:
            secondary_s += ns
            secondary_sec += nsec
            secondary_stm += nstm
            secondary_cw += ncw
    return _clean_steps_annotated(secondary_s, secondary_sec, secondary_stm, secondary_cw)


VARIANT_SECTION_RE = re.compile(r"(вариац|variation|вариант)", re.I)
VARIANT_PREFIX_RE = re.compile(r"^(?:вариант|variation|option)\s*[:.\-]\s*(.+)$", re.I)
VARIANT_SUBHEAD_RE = re.compile(r"^####\s+(.+?)\s*$")
VAR_ING_RE = re.compile(r"^(ингредиент|состав|продукты|ingredients)", re.I)
VAR_STEP_RE = re.compile(r"^(технолог|приготовл|шаги|способ|method|steps|инструкц)", re.I)
VAR_TIME_RE = re.compile(r"^(время|тайминг|time)", re.I)
VAR_TIME_LINE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?\*{0,2}(?:время(?:\s+приготовления)?|тайминг|time)\*{0,2}\s*:\s*\*{0,2}\s*(.+?)\s*$",
    re.I,
)


def _variant_ings(lines: list[str]) -> list[list]:
    rows: list[list] = []
    seen: set[tuple] = set()
    for line in lines:
        t = line.strip()
        if not t or not re.match(r"^(?:[-*+]|\|)", t):
            continue
        if t.startswith("|") and re.match(r"^\|[\s:|-]+\|$", t):
            continue
        for row in parse_ingredient_line(line, 0):
            key = (row[0], row[1])
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    return rows


def parse_variants(secs: list[tuple[str, str]]) -> list[dict]:
    """Recipe variations written under a ## Вариац... section.

    Accepted syntax (see README recipe section):
      ### Вариант: <name>        heading level 3, name after the colon
      ### <name>                 bare level-3 heading only when its block has a numbered step list
    Inside a block: a numbered list ``1. ...`` / ``1) ...`` becomes the variant's ``st``;
    an optional ``#### Ингредиенты`` (or Состав) bullet list becomes its ``i``;
    an optional ``**Время:** 25 мин`` line (or ``#### Время`` block) becomes ``tm.total``.
    Other prose is ignored (it is not a step). Short idea bullets under ## Вариации are not variants.
    """
    out: list[dict] = []
    used_ids: set[str] = set()
    for title, content in secs:
        if not VARIANT_SECTION_RE.search(title or ""):
            continue
        blocks: list[dict] = []
        cur = None
        for raw in content.splitlines():
            line = raw.rstrip()
            mh = re.match(r"^###\s+(.+?)\s*$", line)
            if mh:
                cur = {"head": clean_heading(mh.group(1)), "lines": []}
                blocks.append(cur)
            elif cur is not None:
                cur["lines"].append(line)
        for b in blocks:
            head = b["head"].strip()
            mp = VARIANT_PREFIX_RE.match(head)
            explicit = bool(mp)
            name = link_name((mp.group(1) if mp else head)).strip(" -:\u2014\u2013\t")
            if not name:
                continue
            ing_lines: list[str] = []
            step_lines: list[str] = []
            time_val = ""
            mode = "body"
            for line in b["lines"]:
                sm = VARIANT_SUBHEAD_RE.match(line.strip())
                if sm:
                    stitle = sm.group(1).strip()
                    if VAR_ING_RE.match(stitle):
                        mode = "ing"
                    elif VAR_STEP_RE.match(stitle):
                        mode = "steps"
                    elif VAR_TIME_RE.match(stitle):
                        mode = "time"
                    else:
                        mode = "other"
                    continue
                if mode == "ing":
                    if re.match(r"^\s*\d+[.)]\s+", line):
                        # ingredients end at the first numbered step even without a #### Технология heading
                        mode = "steps"
                        step_lines.append(line)
                    else:
                        ing_lines.append(line)
                    continue
                if mode == "time":
                    if line.strip() and not time_val:
                        time_val = line.strip().strip("*").strip()
                    continue
                if mode == "other":
                    continue
                tmline = VAR_TIME_LINE_RE.match(line)
                if tmline and not re.match(r"^\s*\d+[.)]", line):
                    if not time_val:
                        time_val = tmline.group(1).strip().strip("*").strip()
                    continue
                step_lines.append(line)
            sraw, sec, stm, cw, _ = _numbered_steps_annotated("\n".join(step_lines), "")
            st, sec, stm, cw = _clean_steps_annotated(sraw, sec, stm, cw)
            if not st:
                continue  # an h3 without a numbered method is just a heading, not a cooking variant
            _ = explicit
            vid = slugify(name) or "variant"
            base_id, n = vid, 2
            while vid in used_ids:
                vid = f"{base_id}-{n}"
                n += 1
            used_ids.add(vid)
            v: dict = {"id": vid, "name": name, "st": st}
            ings = _variant_ings(ing_lines)
            if ings:
                v["i"] = ings
            if time_val:
                v["tm"] = {"total": time_val}
            if any(row for row in stm):
                v["stm"] = stm
            if any(row for row in cw):
                v["cw"] = cw
            if any(str(x).strip() for x in sec):
                v["sec"] = sec
            out.append(v)
    return out


def parse_recipe_file(path: pathlib.Path) -> dict | None:
    text = path.read_text(encoding="utf-8", errors="replace")
    fm, body = read_front_matter(text)
    if fm.get("type") and str(fm.get("type")).lower() not in ("recipe", "рецепт"):
        return None
    m = re.search(r"^#\s+(.+)$", body, re.M)
    title = clean_title(link_name(m.group(1)) if m else path.stem)
    secs = sections(body)
    ing = parse_ingredients(secs, fm)
    steps, step_sec, step_stm, step_cw = parse_steps(secs)
    if not ing:
        return None
    servings = str(fm.get("servings") or "").strip()
    if not servings:
        for t, _ in secs:
            mm = re.search(r"на\s+(\d+(?:\s*[-–]\s*\d+)?)\s*порц", t, re.I)
            if mm:
                servings = mm.group(1).replace(" ", "")
                break
    tags = []
    for t in (fm.get("tags") or []):
        t = str(t).split("/")[-1].strip().lower()
        if t and t not in ("recipe", "recipes", "рецепт"):
            tags.append(t)
    tm = {"prep": str(fm.get("prep_time") or ""), "cook": str(fm.get("cook_time") or ""),
          "total": str(fm.get("total_time") or "")}
    out: dict = {"k": slugify(title), "t": title, "s": servings, "tm": tm, "tg": tags,
                 "src": "", "i": ing, "st": steps, "_file": path.name}
    variants = parse_variants(secs)
    if variants:
        out["variants"] = variants
    cu_raw = str(fm.get("cuisine") or "").strip()
    cu = CUISINE_MAP.get(cu_raw.lower())
    if not cu:
        for _tg in tags:
            if _tg in CUISINE_TAG_MAP:
                cu = CUISINE_TAG_MAP[_tg]
                break
    if cu:
        out["cu"] = cu
    # Optional Cooklang-like keys (parallel to st). Recipe prep/cook/total stays in tm{} above.
    if any(t for row in step_stm for t in row):
        out["stm"] = step_stm
    if any(c for row in step_cw for c in row):
        out["cw"] = step_cw
    if any(s.strip() for s in step_sec):
        out["sec"] = step_sec
    return out


def parse_dir(vault_dir: pathlib.Path) -> list[dict]:
    out = []
    for f in sorted(vault_dir.glob("*.md")):
        if f.name.startswith("_") or f.name.lower() in ("readme.md", "index.md"):
            continue
        try:
            r = parse_recipe_file(f)
        except Exception as exc:  # noqa: BLE001
            print(f"skip {f.name}: {exc}", file=sys.stderr)
            continue
        if r:
            out.append(r)
    return out


def merge_keys(recipes: list[dict], existing: list[dict]) -> list[dict]:
    """Keep the keys the kitchen already knows (images and links use them); new titles get a fresh slug."""
    by_title = {str(r.get("t", "")).strip().lower(): r.get("k") for r in existing or []}
    used = set(by_title.values())
    # keep existing order for known recipes, then append the new ones
    known_order = [r.get("k") for r in existing or []]
    index = {}
    for r in recipes:
        t = r["t"].strip().lower()
        k = by_title.get(t)
        if not k:
            k = r["k"]
            n = 2
            while k in used:
                k = f"{r['k']}-{n}"
                n += 1
            by_title[t] = k
            used.add(k)
        r = dict(r)
        r["k"] = k
        r.pop("_file", None)
        index.setdefault(k, r)
    out = [index[k] for k in known_order if k in index]
    for r in recipes:
        k = by_title.get(r["t"].strip().lower())
        if k and all(o["k"] != k for o in out):
            out.append(index[k])
    return out


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    vault = pathlib.Path(argv[0]).expanduser()
    recipes = parse_dir(vault)
    print(f"parsed {len(recipes)} recipes from {vault}", file=sys.stderr)
    if len(argv) > 1:
        out = pathlib.Path(argv[1])
        existing = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
        merged = merge_keys(recipes, existing)
        out.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {len(merged)} recipes to {out}", file=sys.stderr)
    else:
        print(json.dumps(recipes[:2], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
