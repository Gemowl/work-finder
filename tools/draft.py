"""Проверка черновика отклика: опоры фраз, числа, контакты, незаполненные места, длина. Смысл проверяет читатель."""
import json
import re
from pathlib import Path

import events
import pages
import report

RULES = Path(__file__).resolve().parent.parent / "templates" / "draft.json"
ABOUT = ("person", "place")


def folder(search, n):
    return Path(search) / "apply" / f"{int(n):02d}"


def phrases(text, known):
    """Какие из записанных оборотов есть в тексте, начиная с начала слова."""
    low = pages.plain(text)
    return [k for k in known if re.search(r"(?<!\w)" + re.escape(pages.plain(k)), low)]


def numbers(text):
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?m)^\s*\d{1,2}[.)]\s", "", text)
    return set(re.findall(r"\d+", text))


def holes(text, slots):
    """([места, которые заполнит человек], [незаполненные заготовки])."""
    clean = re.sub(r"\[[^\]\n]*\]\([^)\s]*\)", " ", text)
    fill, bad = [], []
    for m in re.findall(r"\[([^\]\n]{1,60})\]", clean):
        (fill if m.strip().upper() in slots else bad).append(f"[{m}]")
    bad += re.findall(r"\{\{?[^{}\n]{1,60}\}?\}|<(?=[^<>\n]*[^\W\d_])[^<>\n=]{1,60}>|\b(?:TODO|TBD|XXX+|Lorem ipsum)\b", clean)
    return list(dict.fromkeys(fill)), list(dict.fromkeys(bad))


def rows(path):
    good, bad = [], []
    for n, line in enumerate(report.lines_of(path) if path.is_file() else [], 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            r = None
        if not isinstance(r, dict) or not all(isinstance(r.get(k), str) and r[k].strip() for k in ("phrase", "about", "words")) \
                or r["about"] not in ABOUT:
            bad.append(f"basis.jsonl, строка {n}: нужны phrase, about (person или place) и words")
        else:
            good.append(r)
    return good, bad


def check(search, place, form="letter", fetch=None, final=False):
    """{"errors", "advice", "fill", "loose"}. fetch(адрес) -> текст страницы или None."""
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    where = folder(search, place["n"])
    text = report.text_of(where / "text.md").strip()
    if not text:
        raise report.Broken(f"нет текста отклика: {where / 'text.md'}")
    basis, errors = rows(where / "basis.jsonl")
    advice = []
    if not (where / "basis.jsonl").is_file():
        errors.append("нет basis.jsonl с опорами фраз")
    elif not basis and not errors:
        errors.append("в basis.jsonl нет ни одной опоры")

    person = pages.plain("\n".join(report.said(search, "слова человека", "ответы")))
    for t in report.load_topics(search)["topics"]:
        person += "\n" + "\n".join(pages.plain(a.get("answer") or "") for a in report.rows(Path(search) / "topics" / t["dir"], "answers")[0])
    known = pages.plain(" \n ".join(str(place.get(k) or "") for k in ("quote", "name", "company")))
    body = pages.plain(text)
    cache = {}
    ours = report.addresses(place)

    for r in basis:
        what = f"«{r['phrase'][:60]}»"
        if pages.plain(r["phrase"]).rstrip(".!?") not in body:
            errors.append(f"фразы {what} из basis.jsonl нет в тексте")
        if r["about"] == "person":
            if not pages.words_in(r["words"], person, True):
                errors.append(f"{what}: таких слов нет в разделах «Слова человека» и «Ответы» profile.md")
            continue
        url = r.get("from") or place["url"]
        if not report.web(url) or report.norm(url) not in ours:
            errors.append(f"{what}: from должен быть адресом этого места")
            continue
        if pages.words_in(r["words"], known, True):
            continue
        if not report.is_date(r.get("checked")):
            errors.append(f"{what}: у цитаты не из записи нужна дата checked")
        if url not in cache:
            got = fetch(url) if fetch else None
            cache[url] = None if got is None else pages.plain(pages.whole(got))
        if cache[url] is None:
            advice.append(f"{what}: страницу открыть не удалось, цитату сверь глазами")
        elif not pages.words_in(r["words"], cache[url], True):
            errors.append(f"{what}: такой цитаты нет на странице места")

    backed = numbers(" ".join(r["words"] for r in basis) + " " + known)
    extra = sorted(numbers(re.sub(events.PHONE, " ", text)) - backed, key=int)
    if extra:
        errors.append("чисел нет в опорах: " + ", ".join(extra))
    contact = str(place.get("contact") or "")
    for found in events.phones(text) + events.MAIL.findall(text):
        if found not in contact:
            errors.append("в тексте телефон или почта: замени местом для вставки, например [ПОЧТА]")
            break

    fill, bad = holes(text, {s.upper() for s in rules["slots"]})
    if final:
        bad, fill = bad + fill, []
    if bad:
        errors.append("незаполненные места: " + ", ".join(bad))

    limit = rules["forms"].get(form, {})
    main = re.sub(r"(?im)^\s*(?:тема|subject)\s*:.*$", "", text)
    size = len(re.findall(r"[\w+#]+(?:[-'][\w]+)*", main))
    if limit.get("words") and size > limit["words"]:
        errors.append(f"слов {size}, для формы {form} не больше {limit['words']}")
    asks = len(re.findall(r"\?+", re.sub(r"https?://\S+", "", main)))
    if limit.get("asks") and asks > limit["asks"]:
        errors.append(f"вопросов {asks}, для формы {form} не больше {limit['asks']}")
    if form in ("letter", "message", "form") and re.search(r"(?m)\*\*|^#{1,6}\s", text):
        errors.append("в тексте разметка Markdown")
    advice += [f"шаблонный оборот: «{x}»" for x in phrases(text, rules["empty"])]

    marks = [pages.plain(r["phrase"]) for r in basis]
    loose = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", main) if len(s.split()) >= 5 and not s.strip().endswith("?")
             and not any(m.rstrip(".!?") in pages.plain(s) or pages.plain(s).rstrip(".!?") in m for m in marks)]
    return {"errors": list(dict.fromkeys(errors)), "advice": list(dict.fromkeys(advice)), "fill": fill, "loose": loose}
