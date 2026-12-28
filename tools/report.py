"""Записи одного поиска -> один документ: docx, html и md с одинаковыми разделами."""
import datetime
import html
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit
from xml.sax.saxutils import escape, quoteattr

import robots

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("job", "employer", "agency", "order", "tender", "platform", "business", "grant", "teach", "study", "community")
FACTS = ("permit", "pay", "market", "study", "move", "risk", "other")
WHY = ("robots", "terms", "login", "captcha", "refused", "script", "paid", "geo", "error")
FIT = ("yes", "maybe", "no")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}$")


class Broken(Exception):
    """Папка поиска испорчена или файл занят: показать словами."""


# ---------- чтение и проверка записей ----------

def lines_of(path):
    data = path.read_bytes()
    code = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return data.decode(code).replace("\r\n", "\n").split("\n")


def rows(folder, name):
    """([записи], ["где: ошибка"]) из всех порций: found.jsonl, found-2.jsonl, ..."""
    good, bad = [], []
    for path in sorted(Path(folder).glob(f"{name}*.jsonl")):
        try:
            lines = lines_of(path)
        except UnicodeError:
            bad.append(f"{path.name}: файл записан не в UTF-8, перезапиши его")
            continue
        for n, line in enumerate(lines, 1):
            where = f"{path.name}, строка {n}"
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as e:
                bad.append(f"{where}: это не JSON ({e})")
                continue
            if isinstance(row, dict):
                row["_at"] = where
                good.append(row)
            else:
                bad.append(f"{where}: нужна запись в фигурных скобках")
    return good, bad


def load_topics(search):
    try:
        return json.loads((Path(search) / "topics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Broken(f"не читается topics.json: {e}")


def is_date(value):
    try:
        return bool(DATE.match(value)) and bool(datetime.date.fromisoformat(value))
    except (TypeError, ValueError):
        return False


def problems(folder):
    """Список ошибок в записях одной темы."""
    out = []

    def look(name, needed, more):
        good, bad = rows(folder, name)
        out.extend(bad)
        for r in good:
            where = r["_at"]
            gone = [k for k in needed if r.get(k) in (None, "", [])]
            if gone:
                out.append(f"{where}: нет поля {', '.join(gone)}")
            if "url" in needed and r.get("url") and not re.match(r"https?://[^\s/]+\.[^\s/]+", str(r["url"])):
                out.append(f"{where}: url - не адрес страницы")
            for text in more(r):
                out.append(f"{where}: {text}")

    def found(r):
        if r.get("kind") and r["kind"] not in KINDS:
            yield "kind бывает: " + ", ".join(KINDS)
        if r.get("fit") and r["fit"] not in FIT:
            yield "fit бывает: " + ", ".join(FIT)
        if r.get("fit") == "no" and not r.get("why"):
            yield "не подошло, а why (почему) пусто"
        if r.get("fit") == "maybe" and not r.get("terms"):
            yield "fit=maybe, а terms (при каком условии) пусто"
        if r.get("fit") in ("yes", "maybe") and not r.get("quote"):
            yield "нет quote - короткой фразы со страницы, по которой видно, что место настоящее и открыто"
        if r.get("deadline") and not is_date(r["deadline"]):
            yield "deadline - дата вида 2027-01-31 или пусто"
        if r.get("rank") not in (None, 1, 2, 3):
            yield "rank - 1, 2 или 3"
        if r.get("checked") and not is_date(r["checked"]):
            yield "checked - дата вида 2027-01-31"

    def fact(r):
        if r.get("section") and r["section"] not in FACTS:
            yield "section бывает: " + ", ".join(FACTS)

    def closed(r):
        if r.get("why") and r["why"] not in WHY:
            yield "why бывает: " + ", ".join(WHY)

    look("found", ("name", "url", "kind", "what", "fit", "checked"), found)
    look("facts", ("section", "text", "url", "checked"), fact)
    look("sources", ("name", "url", "looked", "date"), lambda r: ())
    look("closed", ("name", "url", "why", "look"), closed)
    look("questions", ("id", "q"), lambda r: ())
    return out


# ---------- сведение тем вместе ----------

def norm(url):
    u = urlsplit(str(url).strip())
    query = urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_") and k.lower() not in ("ref", "source", "fbclid", "gclid")])
    return u.netloc.lower().removeprefix("www.") + u.path.rstrip("/") + (f"?{query}" if query else "")


def merge(items, key, better=None):
    """Повторы из разных тем - в одну запись; topics запоминает, кто нашёл."""
    out = {}
    for item in items:
        k = key(item)
        old = out.get(k)
        if old is None:
            out[k] = item
            continue
        topics = sorted(set(old["topics"] + item["topics"]))
        if better and better(item) < better(old):
            item = {**old, **{a: b for a, b in item.items() if b not in (None, "", [])}}
            out[k] = item
        out[k]["topics"] = topics
    return list(out.values())


def rank_of(r):
    fit = r.get("fit")
    return (FIT.index(fit) if fit in FIT else 1, r.get("rank") or 3, r.get("deadline") or "9999")


def number(search, places):
    """Постоянные номера: место сохраняет свой номер при каждой новой сборке."""
    path = search / "numbers.json"
    try:
        book = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        book = []
    exact = {(b["url"], b["name"]): b["n"] for b in book}
    by_url, now = {}, {}
    for b in book:
        by_url.setdefault(b["url"], []).append(b["n"])
    for p in places:
        now[norm(p["url"])] = now.get(norm(p["url"]), 0) + 1
    last, used = max((b["n"] for b in book), default=0), set()
    for p in places:
        url, name = norm(p["url"]), str(p["name"]).strip().lower()
        n = exact.get((url, name))
        if n is None and now[url] == 1 and len(by_url.get(url, [])) == 1:
            n = by_url[url][0]
        if n is None or n in used:
            last += 1
            n = last
        used.add(n)
        p["n"] = n
        if (url, name) not in exact:
            book = [b for b in book if b["n"] != n] + [{"n": n, "url": url, "name": name}]
    path.write_text(json.dumps(sorted(book, key=lambda b: b["n"]), ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def collect(search, today=None):
    """Всё найденное одного поиска: места с номерами, факты, источники, закрытые сайты."""
    search = Path(search)
    today = today or datetime.date.today().isoformat()
    data = load_topics(search)
    got = {"found": [], "facts": [], "sources": [], "closed": []}
    for topic in data["topics"]:
        for name in got:
            for r in rows(search / "topics" / topic["dir"], name)[0]:
                if r.get("url") and (r.get("name") or r.get("text")):
                    r["topics"] = [topic["id"]]
                    got[name].append(r)
    found = merge(got["found"], lambda r: (norm(r["url"]), str(r["name"]).strip().lower()), rank_of)
    for r in found:
        if is_date(r.get("deadline")) and r["deadline"] < today and r.get("fit") != "no":
            r["fit"], r["late"] = "no", True
    order = {k: i for i, k in enumerate(KINDS)}
    places = [r for r in found if r.get("fit") != "no"]
    places.sort(key=lambda r: (order.get(r.get("kind"), 99),) + rank_of(r) + (str(r["name"]).lower(),))
    number(search, places)
    return {"title": data["title"], "date": today, "topics": data["topics"], "places": places,
            "rejected": [r for r in found if r.get("fit") == "no"],
            "facts": merge(got["facts"], lambda r: (r.get("section"), str(r.get("text")).strip().lower())),
            "sources": merge(got["sources"], lambda r: norm(r["url"])),
            "closed": sorted(merge(got["closed"], lambda r: norm(r["url"])),
                             key=lambda r: (r.get("rank") or 3, str(r["name"]).lower()))}


# ---------- документ как список блоков ----------
# блок: (вид, строки, якорь); строка: (стиль, кусочки); кусочек: (t|b|a|ref, текст, адрес или номер)

INLINE = re.compile(r"\*\*(?P<b>.+?)\*\*|\[(?P<name>[^\]]+)\]\(<?(?P<url>[^)>\s]+)>?\)|№\s?(?P<ref>\d+)"
                    r"|(?P<raw>https?://[^\s<>«»]*[^\s<>«».,;:!?)])|(?P<mail>[\w.+-]+@[\w-]+\.[\w.-]*\w)")


def inline(text, refs=()):
    out, at, text = [], 0, re.sub(r"\s+", " ", str(text)).strip()
    for m in INLINE.finditer(text):
        if m.start() > at:
            out.append(("t", text[at:m.start()], None))
        if m["b"]:
            inner = inline(m["b"], refs)
            out += inner if any(k == "ref" for k, _, _ in inner) else [("b", m["b"], None)]
        elif m["name"]:
            out.append(("a", m["name"], m["url"]))
        elif m["ref"]:
            n = int(m["ref"])
            out.append(("ref", f"№\u00a0{n}", n) if n in refs else ("t", m[0], None))
        elif m["raw"]:
            out.append(("a", m["raw"], m["raw"]))
        else:
            out.append(("a", m["mail"], "mailto:" + m["mail"]))
        at = m.end()
    if at < len(text):
        out.append(("t", text[at:], None))
    return out


def from_md(text, refs):
    """Текст координатора (абзацы, списки, жирное, ссылки, «№ 12») в блоки."""
    blocks, buf = [], []

    def flush():
        if buf:
            blocks.append(("p", [("", inline(" ".join(buf), refs))], None))
            buf.clear()

    for line in text.splitlines():
        mark = re.match(r"\s*(?:([-*•])|(\d+)[.)])\s+(.*)", line)
        head = re.match(r"\s*#+\s+(.*)", line)
        if not line.strip() or head or mark:
            flush()
        if head:
            blocks.append(("h3", [("", inline(head[1], refs))], None))
        elif mark:
            blocks.append(("li" if mark[1] else "ol", [("", inline(mark[3], refs))], None))
        elif line.strip():
            if line[:1].isspace() and not buf and blocks and blocks[-1][0] in ("li", "ol"):
                kind, lines, anchor = blocks.pop()
                blocks.append((kind, [(lines[0][0], lines[0][1] + [("t", " ", None)] + inline(line, refs))], anchor))
            else:
                buf.append(line.strip())
    flush()
    return blocks


def labels(search):
    base = json.loads((ROOT / "templates" / "labels.ru.json").read_text(encoding="utf-8"))
    own = Path(search) / "labels.json"
    if own.is_file():
        for key, value in json.loads(own.read_text(encoding="utf-8-sig")).items():
            if isinstance(value, dict) and isinstance(base.get(key), dict):
                base[key].update(value)
            else:
                base[key] = value
    return base


def day(value, L):
    return datetime.date.fromisoformat(value).strftime(L["date"]) if is_date(value) else str(value or "")


def sentence(*parts):
    return " · ".join(str(p).strip().rstrip(".") for p in parts if p not in (None, "", []))


def own_text(search, name, refs):
    path = Path(search) / name
    text = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    return from_md(text, refs) if text.strip() else []


def compose(search, data, L):
    """(заголовок, подзаголовок, [(название раздела, [блоки])])"""
    refs = {p["n"] for p in data["places"]}
    parts = [(L["summary"], own_text(search, "summary.md", refs)), (L["start"], own_text(search, "start.md", refs))]

    soon = sorted((p for p in data["places"] if is_date(p.get("deadline"))), key=lambda p: (p["deadline"], p["n"]))
    parts.append((L["soon"], [("li", [("", [("b", day(p["deadline"], L), None), ("t", " ", None),
                                            ("ref", f"№\u00a0{p['n']}", p["n"]), ("t", f" {p['name']}", None)])], None)
                              for p in soon[:20]]))

    def card(p):
        first = [("b", f"№\u00a0{p['n']}. ", None), ("a", str(p["name"]), p["url"])]
        if p.get("place"):
            first.append(("t", f", {p['place']}", None))
        lines = [("place", first), ("", inline(p.get("what", "")))]
        until = f"{L['until']} {day(p['deadline'], L)}" if p.get("deadline") else ""
        meta = sentence(p.get("pay"), until)
        if meta:
            lines.append(("", inline(meta)))
        if p.get("fits"):
            lines.append(("", [("b", L["fits"] + ": ", None)] + inline(p["fits"])))
        if p.get("terms"):
            lines.append(("", [("b", L["if"] + ": ", None)] + inline(p["terms"])))
        if p.get("contact"):
            lines.append(("", [("b", L["contact"] + ": ", None)] + inline(p["contact"])))
        seen = f"{L['checked']} {day(p.get('checked'), L)}" if p.get("checked") else ""
        lines.append(("small", inline(sentence(f"«{str(p['quote']).strip('«»')}»" if p.get("quote") else "", seen))))
        return ("card", [x for x in lines if x[1]], f"n{p['n']}")

    for kind in KINDS + tuple(sorted({str(p.get("kind")) for p in data["places"]} - set(KINDS))):
        parts.append((L["kinds"].get(kind, kind), [card(p) for p in data["places"] if str(p.get("kind")) == kind]))
    for section in FACTS:
        parts.append((L["facts"][section], [
            ("li", [("", inline(f["text"], refs) + [("t", " (", None), ("a", f.get("source") or robots.host_of(f["url"]), f["url"]),
                                                    ("t", f", {day(f.get('checked'), L)})", None)])], None)
            for f in data["facts"] if f.get("section") == section]))
    parts.append((L["watch"], [
        ("li", [("", [("a", str(s["name"]), s["url"])] + inline(": " + sentence(s["again"], s.get("looked"))))], None)
        for s in data["sources"] if s.get("again")]))
    parts.append((L["rejected"], [
        ("li", [("", [("a", str(r["name"]), r["url"]),
                      ("t", ": " + (f"{L['late']} {day(r['deadline'], L)}" if r.get("late") else str(r.get("why", ""))), None)])], None)
        for r in data["rejected"]]))
    parts.append((L["gaps"], own_text(search, "gaps.md", refs)))
    listed = []
    for topic in data["topics"]:
        mine = [s for s in data["sources"] if s["topics"][0] == topic["id"]]
        if mine:
            listed.append(("h3", [("", [("t", str(topic["name"]), None)])], None))
        for s in mine:
            count = f"{L['count']} {s['count']}" if s.get("count") not in (None, "") else ""
            listed.append(("li", [("", [("a", str(s["name"]), s["url"])]
                                   + inline(": " + sentence(s.get("looked"), count, day(s.get("date"), L))))], None))
    parts.append((L["sources"], listed))
    shut = [("p", [("", inline(L["closed_note"]))], None)] if data["closed"] else [("p", [("", inline(L["closed_none"]))], None)]
    for c in data["closed"]:
        lines = [("", [("a", str(c["name"]), c["url"])]), ("", [("b", L["look"] + ": ", None)] + inline(c.get("look", ""))),
                 ("small", inline(L["reason"] + ": " + sentence(L["why"].get(c.get("why"), c.get("why")), c.get("hint"))))]
        shut.append(("ol", lines, None))
    parts.append((L["closed"], shut))
    made = L["made"].format(date=day(data["date"], L), topics=len(data["topics"]), places=len(data["places"]),
                            closed=len(data["closed"]))
    return L["title"].format(title=data["title"]), made, [(name, blocks) for name, blocks in parts if blocks]


# ---------- md ----------

def md_inline(pieces):
    out = ""
    for kind, text, where in pieces:
        text = text.replace("[", "\\[").replace("]", "\\]") if kind in ("a", "ref") else text
        if kind == "b":
            out += f"**{text.strip()}**" + (" " if text.endswith(" ") else "")
        elif kind == "a":
            url = where.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
            out += f"[{text}]({url})"
        else:
            out += text
    return out


def to_md(title, made, parts):
    out = [f"# {title}", made]
    for name, blocks in parts:
        out.append(f"## {name}")
        n, listing = 0, []
        for kind, lines, _ in blocks + [("end", [], None)]:
            if kind not in ("li", "ol") and listing:
                out.append("\n".join(listing))
                listing = []
            n = n + 1 if kind == "ol" else 0
            body = [md_inline(x) for _, x in lines]
            if kind == "h3":
                out.append("### " + body[0])
            elif kind in ("li", "ol"):
                listing.append(("- " if kind == "li" else f"{n}. ") + "  \n   ".join(body))
            elif kind != "end":
                out.append("  \n".join(body))
    return "\n\n".join(out) + "\n"


# ---------- html ----------

CSS = """
:root{color-scheme:light dark;--fg:#1d2327;--bg:#fcfcfa;--dim:#5c666d;--line:#dcdfdc;--link:#0b5f8a}
@media (prefers-color-scheme:dark){:root{--fg:#e6e8e6;--bg:#16191b;--dim:#9aa5ab;--line:#30363a;--link:#7cc4ea}}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.55 Georgia,"PT Serif","Times New Roman",serif}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.1rem 5rem}
h1,h2,h3,nav{font-family:"Segoe UI","Helvetica Neue",Arial,sans-serif;line-height:1.25}
h1{font-size:1.9rem;margin:0 0 .4rem}h2{font-size:1.35rem;margin:3rem 0 .8rem;padding-top:1rem;border-top:1px solid var(--line)}
h3{font-size:1.05rem;margin:1.6rem 0 .4rem}p{margin:.5rem 0}a{color:var(--link);overflow-wrap:anywhere}
nav ul{columns:2;column-gap:2rem;padding-left:1.1rem;font-size:.95rem}@media (max-width:34rem){nav ul{columns:1}}
.card{margin:1.3rem 0;scroll-margin-top:1rem}.card p{margin:.15rem 0}.place{font-size:1.06rem}
.small,.made{color:var(--dim);font-size:.88rem}li{margin:.4rem 0}li p{margin:.1rem 0}
nav li{margin:0;padding:.2rem 0;break-inside:avoid}
@media print{body{font-size:11pt}h2{break-after:avoid}.card,li{break-inside:avoid}}
"""


def html_inline(pieces):
    out = ""
    for kind, text, where in pieces:
        text = html.escape(text)
        out += {"b": f"<b>{text}</b>", "a": f'<a href="{html.escape(str(where))}">{text}</a>',
                "ref": f'<a href="#n{where}">{text}</a>'}.get(kind, text)
    return out


def to_html(title, made, parts, lang):
    nav = "".join(f'<li><a href="#s{i}">{html.escape(name)}</a></li>' for i, (name, _) in enumerate(parts))
    out = [f'<!DOCTYPE html>\n<html lang="{lang}"><head><meta charset="utf-8">'
           f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>'
           f"<style>{CSS}</style></head><body><main><h1>{html.escape(title)}</h1>"
           f'<p class="made">{html.escape(made)}</p><nav><ul>{nav}</ul></nav>']
    for i, (name, blocks) in enumerate(parts):
        out.append(f'<h2 id="s{i}">{html.escape(name)}</h2>')
        inside = None
        for kind, lines, anchor in blocks + [("end", [], None)]:
            want = {"li": "ul", "ol": "ol"}.get(kind)
            if inside and inside != want:
                out.append(f"</{inside}>")
                inside = None
            if want and not inside:
                out.append(f"<{want}>")
                inside = want
            body = [(style, html_inline(x)) for style, x in lines]
            many = "".join(f'<p class="{s}">{x}</p>' if s else f"<p>{x}</p>" for s, x in body)
            if kind == "h3":
                out.append(f"<h3>{body[0][1]}</h3>")
            elif want:
                out.append(f"<li>{body[0][1] if len(body) == 1 else many}</li>")
            elif kind == "card":
                out.append(f'<div class="card" id="{anchor}">{many}</div>')
            elif kind == "p":
                out.append(many)
    return "\n".join(out) + "\n</main></body></html>\n"


# ---------- docx ----------

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def clean(text):
    return escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text))


def docx_styles(lang):
    def style(sid, name, ppr="", rpr="", based="Normal", kind="paragraph", extra=""):
        base = f'<w:basedOn w:val="{based}"/>' if based else ""
        return (f'<w:style w:type="{kind}" w:styleId="{sid}"{extra}><w:name w:val="{name}"/>{base}<w:qFormat/>'
                + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "") + (f"<w:rPr>{rpr}</w:rPr>" if rpr else "") + "</w:style>")

    def head(size, before, level):
        return (f'<w:keepNext/><w:spacing w:before="{before}" w:after="100"/><w:outlineLvl w:val="{level}"/>',
                f'<w:b/><w:sz w:val="{size}"/>')

    font = '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial" w:eastAsia="Arial"/>'
    return (HEAD + f"<w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr>{font}<w:sz w:val=\"21\"/>"
            f'<w:lang w:val="{lang}"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="271" '
            'w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            + style("Normal", "Normal", based="", extra=' w:default="1"')
            + style("Title", "Title", '<w:spacing w:after="80"/>', '<w:b/><w:sz w:val="40"/>')
            + style("Heading1", "heading 1", *head(30, 420, 0)) + style("Heading2", "heading 2", *head(24, 260, 1))
            + style("Place", "Place", '<w:keepNext/><w:spacing w:before="200" w:after="20"/>', '<w:sz w:val="22"/>')
            + style("Tight", "Tight", '<w:spacing w:after="20"/>')
            + style("Small", "Small", '<w:spacing w:after="60"/>', '<w:color w:val="5C666D"/><w:sz w:val="18"/>')
            + style("Hyperlink", "Hyperlink", rpr='<w:color w:val="0B5F8A"/><w:u w:val="single"/>', based="", kind="character")
            + "</w:styles>")


def docx_numbering(lists):
    def level(fmt, text):
        return (f'<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/>'
                '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="454" w:hanging="340"/></w:pPr></w:lvl>')

    return (HEAD + f'<w:numbering {W}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>'
            + level("bullet", "•") + '</w:abstractNum><w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>'
            + level("decimal", "%1.") + '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
            + "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/>'
                      "</w:lvlOverride></w:num>" for n in range(2, lists + 2)) + "</w:numbering>")


def to_docx(path, title, made, parts, lang):
    links, body, lists, marks = {}, [], 0, 0

    def run(text, bold=False, link=False):
        style = ('<w:rStyle w:val="Hyperlink"/>' if link else "") + ("<w:b/>" if bold else "")
        return f'<w:r>{f"<w:rPr>{style}</w:rPr>" if style else ""}<w:t xml:space="preserve">{clean(text)}</w:t></w:r>'

    def pieces(items, bold=False):
        out = ""
        for kind, text, where in items:
            if kind == "a":
                url = where if where.startswith("mailto:") else robots.ascii_url(where)
                rid = links.setdefault(url, f"rId{len(links) + 10}")
                out += f'<w:hyperlink r:id="{rid}" w:history="1">{run(text, bold, True)}</w:hyperlink>'
            elif kind == "ref":
                out += f'<w:hyperlink w:anchor="n{where}" w:history="1">{run(text, bold, True)}</w:hyperlink>'
            else:
                out += run(text, bold or kind == "b")
        return out

    def para(style, inner, more="", anchor=None):
        nonlocal marks
        if anchor:
            marks += 1
            inner = f'<w:bookmarkStart w:id="{marks}" w:name="{anchor}"/>{inner}<w:bookmarkEnd w:id="{marks}"/>'
        ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + more
        body.append(f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{inner}</w:p>")

    def item(num):
        return f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr>'

    para("Title", run(title))
    para("Small", run(made))
    for i, (name, _) in enumerate(parts):
        para("Tight", f'<w:hyperlink w:anchor="s{i}" w:history="1">{run(name, link=True)}</w:hyperlink>', item(1))
    for i, (name, blocks) in enumerate(parts):
        para("Heading1", run(name), anchor=f"s{i}")
        before = None
        for kind, lines, anchor in blocks:
            if kind == "ol" and before != "ol":
                lists += 1
            before = kind
            if kind == "h3":
                para("Heading2", pieces(lines[0][1]))
            elif kind in ("li", "ol"):
                num = item(1 if kind == "li" else lists + 1)
                for j, (style, x) in enumerate(lines):
                    para("Small" if style == "small" else ("Tight" if len(lines) > 1 else ""), pieces(x),
                         num if j == 0 else '<w:ind w:left="454"/>')
            else:
                for j, (style, x) in enumerate(lines):
                    name_ = {"place": "Place", "small": "Small"}.get(style, "Tight" if kind == "card" else "")
                    para(name_, pieces(x, style == "place"), anchor=anchor if j == 0 else None)
    document = (HEAD + f'<w:document {W} {R}><w:body>{"".join(body)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/>'
                "</w:sectPr></w:body></w:document>")
    rels = "".join(f'<Relationship Id="{rid}" Type="{REL}/hyperlink" Target={quoteattr(url)} TargetMode="External"/>'
                   for url, rid in links.items())
    main = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    pack = "http://schemas.openxmlformats.org/package/2006"
    files = {
        "[Content_Types].xml": HEAD + f'<Types xmlns="{pack}/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{main}.document.main+xml"/>'
        f'<Override PartName="/word/styles.xml" ContentType="{main}.styles+xml"/>'
        f'<Override PartName="/word/numbering.xml" ContentType="{main}.numbering+xml"/></Types>',
        "_rels/.rels": HEAD + f'<Relationships xmlns="{pack}/relationships"><Relationship Id="rId1" '
        f'Type="{REL}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/document.xml": document,
        "word/_rels/document.xml.rels": HEAD + f'<Relationships xmlns="{pack}/relationships">'
        f'<Relationship Id="rId1" Type="{REL}/styles" Target="styles.xml"/>'
        f'<Relationship Id="rId2" Type="{REL}/numbering" Target="numbering.xml"/>{rels}</Relationships>',
        "word/styles.xml": docx_styles(lang), "word/numbering.xml": docx_numbering(lists),
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name, text)


# ---------- сборка ----------

def link_path(path):
    return Path(path).as_posix().replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def build(search, today=None):
    search = Path(search)
    data, L = collect(search, today), labels(search)
    title, made, parts = compose(search, data, L)
    warnings = []
    for name, what in (("summary.md", L["summary"]), ("start.md", L["start"])):
        path = search / name
        text = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
        if not text.strip():
            warnings.append(f"нет раздела «{what}»: напиши {name}")
        known = {p["n"] for p in data["places"]}
        gone = [n for n in map(int, re.findall(r"№\s?(\d+)", text)) if n not in known]
        if gone:
            warnings.append(f"{name} ссылается на номера, которых нет: {', '.join(map(str, gone))}")
    left = [t["id"] for t in data["topics"] if t["state"] in ("planned", "running")]
    if left:
        warnings.append("не закончены темы: " + ", ".join(left))
    errors = sum(len(problems(search / "topics" / t["dir"])) for t in data["topics"])
    if errors:
        warnings.append(f"ошибок в записях: {errors}, список: finder.py check")
    if not data["places"]:
        warnings.append("в документе нет ни одного места")
    stem = re.sub(r'[\\/:*?"<>|\s]+', " ", title.replace(":", " -")).strip(" .")[:90].strip(" .")
    files = [("Word", search / f"{stem}.docx"), ("Веб-страница", search / f"{stem}.html"), ("Текст", search / f"{stem}.md")]
    try:
        to_docx(files[0][1], title, made, parts, L["lang"])
        files[1][1].write_text(to_html(title, made, parts, L["lang"].split("-")[0]), encoding="utf-8")
        files[2][1].write_text(to_md(title, made, parts), encoding="utf-8")
    except PermissionError as e:
        raise Broken(f"файл занят, закрой документ и повтори: {e.filename}")
    return {"files": files, "warnings": warnings, "counts": made, "data": data}
