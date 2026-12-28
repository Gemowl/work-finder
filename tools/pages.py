"""Страница строками, которые удобно читать агенту: текст, ссылки, записи JSON или ленты.

Сама ничего не открывает: текст приходит от robots.Checker, который сначала спрашивает разрешение.
"""
import html
import json
import re
from urllib.parse import urljoin

PART = 12_000
BLOCK = r"(?i)</?(?:p|div|li|ul|ol|tr|table|section|article|header|footer|h[1-6]|br|option|dt|dd)\b[^>]*>"


def flat(text, size=0):
    """Без разметки и лишних пробелов, одной строкой; длинное обрезано до size."""
    text = re.sub(r"<!\[CDATA\[|\]\]>", " ", text)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))).strip()
    return text[:size].rstrip() + "…" if size and len(text) > size else text


def lines(page):
    page = re.sub(r"(?is)<!--.*?-->|<(script|style|noscript|template)\b.*?</\1>", " ", page)
    out = []
    for line in re.sub(BLOCK, "\n", re.sub(r"[\r\n]+", " ", page)).split("\n"):
        line = flat(line)
        if line and (not out or out[-1] != line):
            out.append(line)
    return out


def links(page, url):
    seen = {}
    for href, label in re.findall(r"""(?is)<a\b[^>]*?\bhref\s*=\s*["']?([^"'\s>]+)[^>]*>(.*?)</a>""", page):
        address = urljoin(url, html.unescape(href)).split("#")[0]
        if address.startswith("http"):
            seen[address] = seen.get(address) or flat(label, 150)
    return [f"{label or '-'} | {address}" for address, label in seen.items()]


def short(value):
    if isinstance(value, str):
        return flat(value, 400)
    if isinstance(value, dict):
        return {k: short(v) for k, v in value.items() if v not in (None, "", [], {})}
    if isinstance(value, list):
        return [short(v) for v in value[:20]]
    return value


def records(data):
    """Главный список записей внутри ответа: самый большой по объёму."""
    if isinstance(data, list):
        return data if data and isinstance(data[0], dict) else []
    if isinstance(data, dict):
        return max((records(v) for v in data.values()), key=lambda r: len(json.dumps(r)), default=[])
    return []


def json_lines(data):
    def line(value):
        return json.dumps(short(value), ensure_ascii=False)
    rows = records(data)
    if not rows:
        return [line(data)]
    head = {}
    if isinstance(data, dict):
        head = {k: v for k, v in data.items() if v is not rows and len(json.dumps(v)) < 300}
    return ([line(head)] if head else []) + [line(r) for r in rows]


def feed_lines(text):
    out = []
    for _, item in re.findall(r"(?is)<(item|entry)\b[^>]*>(.*?)</\1>", text):
        def field(names):
            m = re.search(rf"(?is)<({names})\b[^>]*>(.*?)</\1>", item)
            return flat(m[2], 400) if m else ""
        link = field("link") or "".join(re.findall(r"""(?i)<link\b[^>]*href=["']([^"']+)""", item)[:1])
        out.append(" | ".join(x for x in (field("title"), field("pubDate|updated|published"), html.unescape(link),
                                          field("description|summary|content")) if x))
    return out


def read(text, url, only_links=False, find=""):
    """Строки страницы. find оставляет строки с этим словом (в тексте - вместе с соседними)."""
    body, near = text.lstrip("\ufeff \t\r\n"), 0
    data = None
    if body[:1] in ("{", "["):
        try:
            data = json.loads(body)
        except ValueError:
            pass
    if data is not None:
        out = json_lines(data)
    elif only_links:
        out = links(text, url)
    elif re.search(r"<(rss|feed|rdf:RDF)\b", body[:1500]):
        out = feed_lines(text)
    else:
        out, near = lines(text), 2
    if find:
        word = find.casefold()
        keep = {j for i, line in enumerate(out) if word in line.casefold() for j in range(i - near, i + near + 1)}
        out = [line for i, line in enumerate(out) if i in keep]
    return out


def parts(rows, size=PART):
    """Порции по size знаков; строка целиком остаётся в одной порции, если влезает."""
    out, now = [], ""
    for row in rows:
        while len(row) > size:
            out, now, row = out + ([now] if now else []) + [row[:size]], "", row[size:]
        if len(now) + len(row) + 1 > size:
            out, now = out + [now], ""
        now += row + "\n"
    return out + ([now] if now else [])
