"""Можно ли программе читать страницу: sources/rules.json, robots.txt и ответ сайта.

Правило проекта строгое: robots.txt закрыл страницу хотя бы одному имени нашего агента - закрыто.
Агента, который ходит по просьбе человека (первое имя в NAMES), сайт не назвал - для него действует
общий блок «*». Не удалось прочитать robots.txt - страницу не открываем. Что делать с закрытым сайтом,
решает человек: без его записанного выбора он закрыт (выбор хранит access.py). В sources/rules.json лежит то, чего в robots.txt не видно: сайты, чьи условия запрещают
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

import pages

RULES = Path(__file__).resolve().parent.parent / "sources" / "rules.json"
UA = "Mozilla/5.0 (compatible; job-search-helper)"
# только для сайта, который человек сам велел открыть всё равно
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
           "Accept-Language": "ru,en;q=0.8", "Accept-Encoding": "gzip, deflate"}
CHOSEN = "прочитано по решению человека"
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


def fetch(url, limit=400_000, wait=TIMEOUT, browser=False):
    """(код ответа, текст). Код 0 - сайт не ответил, вместо текста причина; код 3xx - вместо текста новый
    адрес. Страница длиннее limit байт - начало и в конце CUT. Проверка вместо страницы - 403 и ASKS."""
    try:
        req = urllib.request.Request(ascii_url(url), headers=BROWSER if browser else {"User-Agent": UA, "Accept": "*/*"})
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


def listed(path=RULES):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def covers(site, url):
    """Относится ли строка списка к адресу. «*.example.org/api/» - этот путь на любом поддомене."""
    site, host, path = site.lower(), host_of(url), path_of(url)
    if site.startswith("*."):
        base, slash, rest = site[2:].partition("/")
        return host.endswith("." + base) and path.startswith(slash + rest)
    address = host.removeprefix("www.") + path
    return address.startswith(site) if "/" in site else host == site or host.endswith("." + site)


def entry(url, states=("open", "closed"), path=RULES):
    data = listed(path)
    for state in states:
        for row in data.get(state, []):
            if covers(row["site"], url):
                return state, row
    return "", {}


def by_list(url, path=RULES):
    """(open | closed | '', причина) из sources/rules.json; исключение сильнее запрета."""
    odd = ".." in unquote(path_of(url).split("?")[0]).replace("\\", "/").split("/")
    state, row = entry(url, ("closed",) if odd else ("open", "closed"), path)
    return (state, f"{row['why']} (проверено {row['checked']}: {row['source']})") if state else ("", "")


# Сайты, которые сами просят проверять одну вакансию через свой API, а не открывать её страницу.
SINGLE = ((r"himalayas\.app(/companies/[\w%.-]+/jobs/[\w%.-]+)/?", r"https://himalayas.app/jobs/api\1"),
          (r"jobicy\.com/jobs/(\d{1,15})(?:-[^?#]*)?/?", r"https://jobicy.com/api/jobs?jobId=\1"),
          (r"jobs\.(eu\.)?lever\.co/([\w-]+/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/?", r"https://api.\1lever.co/v0/postings/\2"))


def instead(url):
    """Адрес той же вакансии в API сайта, если такой описан; иначе прежний адрес."""
    address = host_of(url).removeprefix("www.") + path_of(url).split("?")[0]
    for page, api in SINGLE:
        m = re.fullmatch(page, address)
        if m and ".." not in address:
            return m.expand(api)
    return url


def posted(text, seen):
    """None - текста хватает; True - текста мало, но вакансия лежит в разметке; False - страница пуста."""
    if seen and (len(seen) >= 400 or "<html" not in text[:3000].lower()):
        return None
    return len(" ".join(pages.posting_lines(text, True))) >= 200


class Checker:
    """Проверяет адреса по одному, помнит robots.txt сайта и держит паузу между запросами."""

    def __init__(self, agent="all", get=fetch, sleep=time.sleep, rules=RULES):
        self.agent, self.get, self.sleep, self.rules = agent, get, sleep, rules
        self.cache, self.last = {}, {}
        self.access = None  # access.Access: выбор человека по закрытым сайтам и счёт обращений
        self.chosen = ""

    def fetch_page(self, url, **options):
        """(код, текст) или отказ в виде готового ответа, если исчерпан свой предел сайта."""
        if self.access is None:
            return self.ask(url, **options), None
        row = entry(url, ("limits",), self.rules)[1]
        if not row:
            return self.ask(url, **options), None
        if inside(host_of(url)):
            return self.ask(url, **options), None
        return self.access.limited(url, row, lambda: self.ask(url, **options))

    def by_choice(self, url, why, hops=HOPS, **options):
        """Закрытый сайт, который человек велел открыть всё равно."""
        choice = self.access.choice(url) if self.access else None
        if not choice or choice["pick"] != "open" or choice["via"] != "read" or inside(host_of(url)) \
                or ASKS in why or "ответ 401" in why or "ответ 429" in why:
            return None
        return self.as_browser(url, choice, hops, **options)

    def as_browser(self, url, choice, hops, first=True, **options):
        self.at = url
        (code, text), stop = self.access.chosen(url, choice, lambda: self.ask(url, browser=True, **options), first)
        hand = "человек разрешил, но "
        if stop:
            return "closed", hand + stop, ""
        if 300 <= code < 400:
            if not text or not hops or not re.match(r"https?://", text):
                return "fail", "страница водит по кругу", ""
            if re.search(r"(?i)/(?:log-?in|sign-?in|auth|account/login|checkpoint)(?:[/?#.]|$)", path_of(text)):
                return "closed", hand + "сайт просит войти: читай встроенным браузером", ""
            again = self.access.choice(text)
            if again and again["site"] == choice["site"] and not inside(host_of(text)):
                state, why, page = self.as_browser(text, choice, hops - 1, False, **options)
            else:
                state, why, page = self.page(text, hops - 1, **options)
            return state, f"переехала на {text}; {why}", page
        seen = visible(text) if code < 400 and code else ""
        if code == 401 or re.search(r"""(?i)<input\b[^>]*type=["']?password""", text) and len(seen) < 3000:
            return "closed", hand + "сайт просит войти: читай встроенным браузером", ""
        if code == 429:
            return "closed", hand + "сайт просит обращаться реже (ответ 429): остановись и вернись завтра", ""
        if code == 403 or gate(text, seen):
            what = (text or "ответ 403") if code == 403 else ASKS
            return "closed", hand + f"сайт не пустил программу ({what}): попробуй встроенным браузером", ""
        if code == 0:
            return "fail", f"сайт не ответил: {text}", ""
        if code in (404, 410):
            return "fail", f"такой страницы нет (код {code}): сняли или неверный адрес", ""
        if code >= 400:
            return "fail", f"страница не открывается (код {code})", ""
        if posted(text, seen) is False:
            return "empty", hand + "текста в странице нет: читай встроенным браузером", text
        self.chosen = choice["date"] or "да"
        return "open", f"{CHOSEN} {choice['date']}, текста {len(seen)} знаков", text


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
        if state == "open" and self.access and by_list(url, self.rules)[0] != "open":
            choice = self.access.choice(url)
            if choice and choice["why"] in ("terms", "login", "captcha", "paid"):  # запрет, о котором знает только исследователь
                if choice["pick"] == "open" and choice["via"] == "read":
                    return self.as_browser(url, choice, hops, **options)
                return "closed", f"сайт закрыт ({choice['why']}), выбор человека: {choice['pick']}", ""
        if state != "open":
            other = self.by_choice(url, why, hops, **options) if state == "closed" or "robots.txt не прочитан" in why else None
            return other or (state, why, "")
        answer, stop = self.fetch_page(url, **options)
        if stop:
            return "fail", stop, ""
        code, text = answer
        if 300 <= code < 400:
            if not text or not hops:
                return "fail", "страница водит по кругу", ""
            state, why, page = self.page(text, hops - 1, **options)
            return state, f"переехала на {text}; {why}", page
        if code in (401, 403, 429):
            why = f"сайт отказывает программам ({text or f'ответ {code}'})"
            return self.by_choice(url, why, hops, **options) or ("closed", why, "")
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
        if posted(text, seen):
            return "open", "текста на странице мало, вакансия взята из её разметки", text
        if size < 400 and "<html" in text[:3000].lower():
            return "empty", f"страница открывается, но текста в ней {size} знаков: содержимое рисует скрипт", text
        if not size:
            return "empty", "сайт вернул пустую страницу, повтори через минуту", text
        return "open", f"страница открывается, текста {size} знаков", text

    def verdict(self, url, visit=False):
        return self.page(url)[:2] if visit else self.rule(url)
