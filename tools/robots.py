"""Можно ли программе читать страницу: sources/rules.json, robots.txt и ответ сайта.

Правило проекта строгое: сайт назвал в robots.txt хотя бы одно имя нашего агента и закрыл ему
страницу - значит закрыто, даже если общий блок «*» её разрешает. Закрытый сайт программой не
открываем, его откроет человек. В sources/rules.json лежит то, чего в robots.txt не видно: сайты,
чьи условия запрещают чтение программами, и адреса, которые сайт сам описал для программ.
"""
import html
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

RULES = Path(__file__).resolve().parent.parent / "sources" / "rules.json"
UA = "Mozilla/5.0 (compatible; job-search-helper)"
NAMES = {
    "claude": ("claude-user", "claude-web", "claude-searchbot", "claudebot", "anthropic-ai"),
    "openai": ("chatgpt-user", "oai-searchbot", "gptbot"),
}
TIMEOUT = 15
PAUSE = 2.0


def groups(text):
    """{имя робота: [(allow | disallow, путь)]}; подряд идущие User-agent делят одни правила."""
    found, names, last = {}, [], None
    for line in text.lstrip("\ufeff").splitlines():
        m = re.match(r"\s*(user-agent|disallow|allow)\s*:\s*(.*)$", line.split("#")[0], re.I)
        if not m:
            continue
        key, value = m[1].lower(), m[2].strip()
        if key == "user-agent":
            if last != "user-agent":
                names = []
            name = value.lower().split("/")[0].strip()
            names.append(name)
            found.setdefault(name, [])
        else:
            for name in names:
                found[name].append((key, value))
        last = key
    return found


def allowed(rules, path):
    """Побеждает самое длинное правило, при равной длине - разрешение."""
    best = (-1, True)
    path = unquote(path)
    for key, value in rules:
        if not value:
            continue
        rule = unquote(value)
        end = rule.endswith("$")
        rule = rule[:-1] if end else rule
        rx = "".join(".*" if c == "*" else re.escape(c) for c in rule) + ("$" if end else "")
        if re.match(rx, path, re.S):
            size = len(value)
            if size > best[0] or (size == best[0] and key == "allow"):
                best = (size, key == "allow")
    return best[1]


def path_of(url):
    u = urlsplit(url)
    return (u.path or "/") + (("?" + u.query) if u.query else "")


def by_text(text, url, agent):
    """Приговор по тексту robots.txt: '' - можно, иначе причина."""
    rules, path = groups(text), path_of(url)
    names = [n for a in (NAMES if agent == "all" else [agent]) for n in NAMES[a]]
    named = [n for n in names if n in rules]
    bad = [n for n in named if not allowed(rules[n], path)]
    if bad:
        return "robots.txt закрывает страницу для " + ", ".join(bad)
    if not named and not allowed(rules.get("*", []), path):
        return "robots.txt закрывает страницу для всех программ"
    if re.search(r"^\s*content-signal\s*:.*ai-input\s*=\s*no", text, re.I | re.M):
        return "robots.txt запрещает брать текст в ответы ИИ (ai-input=no)"
    return ""


def ascii_url(url):
    """Адрес с кириллицей в виде, который понимает urllib."""
    u = urlsplit(url)
    try:
        host = u.netloc.encode("ascii").decode()
    except UnicodeEncodeError:
        name, _, port = u.netloc.partition(":")
        host = name.encode("idna").decode() + (":" + port if port else "")
    path = quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._")
    query = quote(u.query, safe="/%:@!$&'()*+,;=~-._?[]")
    return f"{u.scheme}://{host}{path}" + (f"?{query}" if query else "")


def decode(raw, content_type=""):
    """Текст ответа: кодировка из заголовка или из самой страницы, иначе UTF-8."""
    m = (re.search(r"charset=[\"']?([\w-]+)", content_type, re.I)
         or re.search(r"<(?:meta|\?xml)[^>]*?(?:charset|encoding)=[\"']?([\w-]+)", raw[:3000].decode("ascii", "ignore"), re.I))
    try:
        return raw.decode(m[1] if m else "utf-8", "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


class SameHost(urllib.request.HTTPRedirectHandler):
    """Не уходит на чужой сайт сам: у того свой robots.txt, его надо спросить."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if host_of(newurl).removeprefix("www.") != host_of(req.full_url).removeprefix("www."):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit=400_000, any_host=False, wait=TIMEOUT):
    """(код ответа, текст). Код 0 - сайт не ответил, вместо текста причина; переезд на другой
    сайт - код 3xx и новый адрес."""
    req = urllib.request.Request(ascii_url(url), headers={"User-Agent": UA, "Accept": "*/*"})
    opener = urllib.request.build_opener() if any_host else urllib.request.build_opener(SameHost)
    try:
        with opener.open(req, timeout=wait) as r:
            return r.status, decode(r.read(limit), r.headers.get("Content-Type", ""))
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return e.code, urljoin(url, e.headers.get("Location", ""))
        return e.code, ""
    except Exception as e:
        text = f"{type(e).__name__}: {e}"
        if "CERTIFICATE_VERIFY_FAILED" in text:
            text = "Python не находит сертификаты (macOS: запусти Install Certificates.command из папки Python)"
        return 0, text


def visible(page):
    """Текст страницы без разметки и скриптов."""
    page = re.sub(r"(?is)<!--.*?-->|<(script|style|noscript|template)\b.*?</\1>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))).strip()


GATE = re.compile(
    r"captcha|are you a robot|not a robot|не робот|вы не бот|проверка браузера|verify you are|"
    r"user verification|killbot|radware|access denied|unusual traffic|just a moment|enable javascript and cookies", re.I)
GATE_CODE = re.compile(r"cf_chl_opt|ddos-guard|px-captcha|captcha-delivery\.com", re.I)


def host_of(url):
    return urlsplit(url).netloc.lower().split(":")[0]


def by_list(url, path=RULES):
    """(open | closed | '', причина) из sources/rules.json; исключение сильнее запрета."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", ""
    host = host_of(url)
    address = host.removeprefix("www.") + path_of(url)
    for state in ("open", "closed"):
        for row in data.get(state, []):
            site = row["site"].lower()
            if address.startswith(site) if "/" in site else host == site or host.endswith("." + site):
                return state, f"{row['why']} (проверено {row['checked']}: {row['source']})"
    return "", ""


class Checker:
    """Проверяет адреса по одному, помнит robots.txt сайта и держит паузу между запросами."""

    def __init__(self, agent="all", get=fetch, sleep=time.sleep, rules=RULES):
        self.agent, self.get, self.sleep, self.rules = agent, get, sleep, rules
        self.cache, self.last = {}, {}

    def ask(self, url, **options):
        host = host_of(url)
        if host in self.last:
            wait = PAUSE - (time.monotonic() - self.last[host])
            if wait > 0:
                self.sleep(wait)
        answer = self.get(url, **options)
        self.last[host] = time.monotonic()
        return answer

    def robots(self, url):
        u = urlsplit(url)
        root = f"{u.scheme}://{u.netloc}"
        if root not in self.cache:
            self.cache[root] = self.ask(root + "/robots.txt", any_host=True)
        return self.cache[root]

    def rule(self, url):
        """(open | closed | fail, причина) - можно ли открывать, саму страницу не трогает."""
        if not re.match(r"https?://[^/\s]+", url):
            return "fail", "это не адрес страницы"
        state, why = by_list(url, self.rules)
        if state:
            return state, why
        code, text = self.robots(url)
        if code in (401, 403, 429):
            return "closed", f"сайт отказывает программам (ответ {code} на robots.txt)"
        if code == 0 or code >= 500:
            return "fail", "сайт не ответил" + (f": {text}" if text else f" (код {code})")
        page = text[:800].lower()
        if code == 200 and "<html" not in page and "<!doctype" not in page:
            why = by_text(text, url, self.agent)
            if why:
                return "closed", why
        return "open", "robots.txt не запрещает"

    def page(self, url, hops=3, **options):
        """(open | empty | closed | fail, причина, текст страницы)."""
        state, why = self.rule(url)
        if state != "open":
            return state, why, ""
        code, text = self.ask(url, **options)
        if 300 <= code < 400:
            if not text or not hops:
                return "fail", "страница водит по кругу", ""
            state, why, page = self.page(text, hops - 1, **options)
            return state, f"переехала на {text}; {why}", page
        if code in (401, 403, 429):
            return "closed", f"сайт отказывает программам (ответ {code})", ""
        if code == 0:
            return "fail", f"сайт не ответил: {text}", ""
        if code >= 400:
            return "fail", f"страница не открывается (код {code})", ""
        seen = visible(text)
        size = len(seen)
        if size < 1500 and (GATE.search(seen) or GATE_CODE.search(text)):
            return "closed", "сайт просит пройти проверку на человека", ""
        if not size:
            return "empty", "сайт вернул пустую страницу", text
        if size < 400 and "<html" in text[:3000].lower():
            return "empty", f"страница открывается, но текста в ней {size} знаков: содержимое рисует скрипт", text
        return "open", f"страница открывается, текста {size} знаков", text

    def verdict(self, url, visit=False):
        return self.page(url)[:2] if visit else self.rule(url)
