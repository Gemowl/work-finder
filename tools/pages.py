"""Страница строками, которые удобно читать агенту: текст, ссылки, записи JSON или ленты.

Сама ничего не открывает: текст приходит от robots.Checker, который сначала спрашивает разрешение.
"""
import html
import json
import re
from urllib.parse import urljoin

PART = 12_000
TAG = r"</?[a-zA-Z!?][^>]*>"
BLOCK = r"(?i)</?(?:p|div|li|ul|ol|tr|table|section|article|header|footer|h[1-6]|br|option|dt|dd)\b[^>]*>"


def unescape(text):
    """Только обозначения с точкой с запятой: иначе адрес с &region=77 превратится в ®ion=77."""
    return re.sub(r"&#?\w+;", lambda m: html.unescape(m[0]), text)


def flat(text, size=0):
    """Без разметки и лишних пробелов, одной строкой; длинное обрезано до size."""
    text = re.sub(r"<!\[CDATA\[|\]\]>", " ", text)
    text = re.sub(r"\s+", " ", re.sub(TAG, " ", unescape(re.sub(TAG, " ", text)))).strip()
    return text[:size].rstrip() + "…" if size and len(text) > size else text


def lines(page):
    if not re.search(r"(?i)<(?:!doctype|html|body|div|p|ul|table)\b", page[:5000]):
        return [x for x in map(flat, page.splitlines()) if x]
    page = re.sub(r"(?is)<!--.*?-->|<(script|style|noscript|template)\b.*?</\1>", " ", page)
    out = []
    for line in re.sub(BLOCK, "\n", re.sub(r"[\r\n]+", " ", page)).split("\n"):
        line = flat(line)
        if line and (not out or out[-1] != line):
            out.append(line)
    return out


def links(page, url):
    seen, base = {}, re.search(r"""(?i)<base\b[^>]*?\bhref\s*=\s*["']?([^"'\s>]+)""", page)
    url = urljoin(url, unescape(base[1])) if base else url
    for href, label in re.findall(r"""(?is)<a\b[^>]*?\bhref\s*=\s*["']?([^"'\s>]+)[^>]*>(.*?)</a>""", page):
        address = urljoin(url, unescape(href)).split("#")[0]
        if address.startswith("http"):
            seen[address] = seen.get(address) or flat(label, 150)
    return [f"{label or '-'} | {address}" for address, label in seen.items()]


def short(value, size):
    if isinstance(value, str):
        return flat(value, size)
    if isinstance(value, dict):
        return {k: short(v, size) for k, v in value.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [short(v, size) for v in value[:20]]
    return value


def json_lines(data, word=""):
    """Поля самого ответа одной строкой, потом по строке на запись каждого списка. Записей мало - текст длиннее."""
    head, rows = {}, []

    def walk(value, name):
        if isinstance(value, list) and value and isinstance(value[0], dict):
            rows.extend(value)
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, f"{name}.{k}" if name else str(k))
        elif value not in (None, "", [], {}):
            head[name or "ответ"] = value

    def has(value):
        return word in json.dumps(value, ensure_ascii=False).casefold()

    walk(data, "")
    rows = [r for r in rows if has(r)]
    size = 400 if len(rows) > 5 else 3000
    return ([json.dumps(short(head, 8000), ensure_ascii=False)] if head and has(head) else []) + [
        json.dumps(short(r, size), ensure_ascii=False) for r in rows]


def feed_lines(text, word=""):
    out = []
    for _, item in re.findall(r"(?is)<(item|entry)\b[^>]*>(.*?)</\1>", text):
        def field(names):
            m = re.search(rf"(?is)<({names})\b[^>]*>(.*?)</\1>", item)
            return flat(m[2], 400) if m else ""
        link = field("link") or "".join(re.findall(r"""(?i)<link\b[^>]*href=["']([^"']+)""", item)[:1])
        if word in flat(item).casefold():
            out.append(" | ".join(x for x in (field("title"), field("pubDate|updated|published"), unescape(link),
                                              field("description|summary|content")) if x))
    return out


def read(text, url, only_links=False, find=""):
    """Строки страницы. find оставляет строки с этим словом (в тексте - вместе с соседними)."""
    body, word = text.lstrip("\ufeff \t\r\n"), find.casefold()
    if body[:1] in ("{", "["):
        try:
            return json_lines(json.loads(body), word)
        except ValueError:  # не JSON или прочитано только начало
            text = re.sub(r"\}\s*,\s*\{", "}\n{", text)
    if only_links:
        return [x for x in links(text, url) if word in x.casefold()]
    if re.search(r"<(rss|feed|rdf:RDF)\b", body[:1500]):
        return feed_lines(text, word)
    out = lines(text)
    if word:
        keep = {j for i, line in enumerate(out) if word in line.casefold() for j in range(i - 2, i + 3)}
        out = [line for i, line in enumerate(out) if i in keep]
    return out


def parts(rows, size=PART):
    """Порции по size знаков; строка целиком остаётся в одной порции, если влезает."""
    out, now = [], ""
    for row in rows:
        while len(row) > size:
            out, now, row = out + ([now] if now else []) + [row[:size]], "", row[size:]
        if len(now) + len(row) + 1 > size:
            out, now = out + ([now] if now else []), ""
        now += row + "\n"
    return out + ([now] if now else [])
