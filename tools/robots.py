"""Можно ли программе читать страницу: sources/rules.json, robots.txt и ответ сайта.

Правило проекта строгое: robots.txt закрыл страницу хотя бы одному имени нашего агента - закрыто.
Агента, который ходит по просьбе человека (первое имя в NAMES), сайт не назвал - для него действует
общий блок «*». Не удалось прочитать robots.txt - страницу не открываем. Закрытый сайт откроет
человек. В sources/rules.json лежит то, чего в robots.txt не видно: сайты, чьи условия запрещают
чтение программами, и адреса, которые сайт сам описал для программ.
"""
import html
import ipaddress
import json
import re
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

RULES = Path(__file__).resolve().parent.parent / "sources" / "rules.json"
UA = "Mozilla/5.0 (compatible; job-search-helper)"
NAMES = {
    "claude": ("claude-user", "claude", "claude-code", "claude-web", "claude-searchbot", "claudebot", "anthropic", "anthropic-ai"),
    "openai": ("chatgpt-user", "chatgpt", "openai", "oai-searchbot", "gptbot"),
}
TIMEOUT = 15
PAUSE = 2.0
HOPS = 5
CUT = "\n[дальше не прочитано]"
ASKS = "просит пройти проверку на человека"
WALL = ("x-amzn-waf-action", "cf-mitigated")  # с таким заголовком вместо страницы пришла проверка, тело бывает пустым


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
            for name in ([] if value[:1] == "*" else re.findall(r"[a-z][\w-]*", value.lower())) or ["*"]:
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
    ours = [NAMES[a] for a in (NAMES if agent == "all" else [agent])]
    bad = [n for names in ours for n in names if n in rules and not allowed(rules[n], path)]
    if bad:
        return "robots.txt закрывает страницу для " + ", ".join(bad)
    if any(names[0] not in rules for names in ours) and not allowed(rules.get("*", []), path):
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


class Stay(urllib.request.HTTPRedirectHandler):
    """Сам по перенаправлению не идёт: у нового адреса свои правила, их спросит Checker."""

    def redirect_request(self, *args):
        return None


def fetch(url, limit=400_000, wait=TIMEOUT):
    """(код ответа, текст). Код 0 - сайт не ответил, вместо текста причина; код 3xx - вместо текста новый
    адрес. Страница длиннее limit байт - начало и в конце CUT. Проверка вместо страницы - 403 и ASKS."""
    try:
        req = urllib.request.Request(ascii_url(url), headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.build_opener(Stay).open(req, timeout=wait) as r:
            if any(map(r.headers.get, WALL)):
                return 403, ASKS
            raw, packed = r.read(limit + 1), r.headers.get("Content-Encoding", "").strip().lower()
            if packed in ("gzip", "x-gzip", "deflate"):
                raw = zlib.decompressobj(47).decompress(raw, limit + 1)
            elif packed not in ("", "identity"):
                return 0, f"ответ сжат незнакомым способом ({packed})"
            return r.status, decode(raw[:limit], r.headers.get("Content-Type", "")) + (CUT if len(raw) > limit else "")
    except urllib.error.HTTPError as e:
        e.close()
        if any(map(e.headers.get, WALL)):
            return 403, ASKS
        if not 300 <= e.code < 400:
            return e.code, ""
        where = e.headers.get("Location", "")
        try:
            where = where.encode("latin-1").decode("utf-8")
        except UnicodeError:
            pass
        return e.code, urljoin(url, where)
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


def gate(text, seen):
    """Вместо страницы проверка «вы не робот»."""
    return len(seen) < 1500 and bool(GATE.search(seen) or GATE_CODE.search(text))


def host_of(url):
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def inside(host):
    """Этот компьютер или домашняя сеть: чужая страница не должна водить туда программу."""
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:  # имя сайта на цифру не кончается: http://2130706433/ и http://127.1/ - тоже этот компьютер
        return host == "localhost" or host.endswith((".localhost", ".local")) or bool(re.search(r"(^|\.)(\d+|0x[\da-f]*)\.?$", host))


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
        if inside(host):
            return 0, "это адрес внутри компьютера или домашней сети, а не сайт"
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
            address = root + "/robots.txt"
            for _ in range(HOPS + 1):
                code, text = self.ask(address, limit=2_000_000)
                if not (300 <= code < 400 and re.match(r"https?://", text)):
                    break
                address = text
            self.cache[root] = code, text
        return self.cache[root]

    def rule(self, url):
        """(open | closed | fail, причина) - можно ли открывать, саму страницу не трогает."""
        try:
            good = re.match(r"https?://[^/\s]+", url) and host_of(url) and ascii_url(url)
        except ValueError:
            good = False
        if not good:
            return "fail", "это не адрес страницы"
        state, why = by_list(url, self.rules)
        if state:
            return state, why
        code, text = self.robots(url)
        if code in (401, 403, 429):
            return "closed", f"robots.txt не дают, сайт отказывает программам ({text or f'ответ {code}'})"
        if code == 0:
            return "fail", f"сайт не ответил: {text}"
        if code < 200 or 300 <= code < 400 or code >= 500 or 200 < code < 300 and not text.strip():
            return "fail", f"robots.txt не прочитан (код {code}), без него страницу не открываем"
        if code < 300:
            page = text[:800].lower()
            if "<html" not in page and "<!doctype" not in page:
                why = by_text(text, url, self.agent)
                if why:
                    return "closed", why
            elif gate(text, visible(text)):
                return "closed", f"сайт {ASKS}"
        return "open", "robots.txt не запрещает"

    def page(self, url, hops=HOPS, **options):
        """(open | empty | closed | fail, причина, текст страницы); адрес, на котором всё кончилось, - в self.at."""
        self.at = url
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
            return "closed", f"сайт отказывает программам ({text or f'ответ {code}'})", ""
        if code == 0:
            return "fail", f"сайт не ответил: {text}", ""
        if code in (404, 410):
            return "fail", f"такой страницы нет (код {code}): сняли или неверный адрес", ""
        if code >= 400:
            return "fail", f"страница не открывается (код {code})", ""
        seen = visible(text)
        size = len(seen)
        if gate(text, seen):
            return "closed", f"сайт {ASKS}", ""
        if size < 400 and "<html" in text[:3000].lower():
            return "empty", f"страница открывается, но текста в ней {size} знаков: содержимое рисует скрипт", text
        if not size:
            return "empty", "сайт вернул пустую страницу, повтори через минуту", text
        return "open", f"страница открывается, текста {size} знаков", text

    def verdict(self, url, visit=False):
        return self.page(url)[:2] if visit else self.rule(url)
