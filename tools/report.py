"""Записи одного поиска -> один документ: docx, html и md с одинаковыми разделами."""
import datetime
import html
import json
import os
import re
import time
import zipfile
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit
from xml.sax.saxutils import escape, quoteattr

import events
import pages
import robots

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("job", "employer", "agency", "order", "tender", "platform", "business", "grant", "teach", "study", "community")
FACTS = ("permit", "pay", "market", "study", "move", "risk", "other")
WHY = ("robots", "terms", "login", "captcha", "refused", "script", "paid", "geo", "error")
FIT = ("yes", "maybe", "no")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}$")
NEEDS = {"yes": "yes", "есть": "yes", "part": "part", "partly": "part", "частично": "part", "no": "no", "нет": "no",
         "unknown": "unknown", "неизвестно": "unknown"}
SCAM = re.compile(r"(?i)^\W*(?:похоже на |признак\w* )?(?:обман|мошенни|скам|scam|fraud)|мошенник|мошенничеств")


def keep(key, value):
    """Списки навыков и требования остаются списками; всё прочее - текстом."""
    if key == "skills" and value:
        items = value if isinstance(value, list) else re.split(r"[,;]", str(value))
        return [str(tidy(x)).strip() for x in items if tidy(x) and str(tidy(x)).strip()]
    if key == "needs" and value:
        if isinstance(value, dict):
            return {tidy(k): NEEDS.get(str(v).strip().lower(), tidy(v)) for k, v in value.items()}
        return {str(tidy(value)): "?"}
    if value in (None, "", [], {}) and key in ("skills", "needs"):
        return None
    return tidy(value, key)


ALIEN = re.compile("[\ud800-\udfff]")  # половинки знаков и байты не из UTF-8


class Broken(Exception):
    """Папка поиска испорчена или файл занят: показать словами."""


def replace(path, text):
    """Файл целиком: обрыв посреди записи оставляет прежний. На Windows занятый файл ждём секунду."""
    new = path.with_name(f"{path.name}.{os.getpid()}.new")
    new.write_text(ALIEN.sub("", text), encoding="utf-8")
    for left in range(9, -1, -1):
        try:
            return new.replace(path)
        except PermissionError:
            if not left:
                raise Broken(f"файл занят: {path}")
            time.sleep(0.1)


# ---------- чтение и проверка записей ----------

def lines_of(path):
    """Строки файла; байты не из UTF-8 остаются знаками ALIEN только в своей строке."""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace").replace("\r\n", "\n").split("\n")
    return [line.decode("utf-8-sig", "surrogateescape") for line in data.splitlines()]


def text_of(path):
    text = "\n".join(lines_of(path)) if path.is_file() else ""
    if ALIEN.search(text):
        raise Broken(f"{path.name} записан не в UTF-8, перезапиши его")
    return text


def tidy(value, key=""):
    """Значение текстом, как его ждёт документ; список вариантов ответа остаётся списком."""
    if value is None or key == "options" and isinstance(value, list):
        return value
    if isinstance(value, bool):
        return "да" if value else ""
    if isinstance(value, dict):
        value = [f"{k}: {v}" for k, v in value.items()]
    return ALIEN.sub("", ", ".join(map(str, value)) if isinstance(value, list) else str(value))


def rows(folder, name):
    """([записи], ["где: ошибка"]) из всех порций по порядку: found.jsonl, found-2.jsonl, ..."""
    good, bad = [], []

    def order(path):
        return int((re.findall(r"\d+", path.stem) or ["1"])[-1]), path.name

    for path in sorted(Path(folder).glob(f"{name}*.jsonl"), key=order):
        for n, line in enumerate(lines_of(path), 1):
            where = f"{path.name}, строка {n}"
            if not line.strip():
                continue
            if ALIEN.search(line):
                bad.append(f"{where}: записана не в UTF-8, перезапиши её")
                continue
            try:
                row = json.loads(line)
            except ValueError as e:
                bad.append(f"{where}: это не JSON ({e})")
                continue
            if not isinstance(row, dict):
                bad.append(f"{where}: нужна запись в фигурных скобках")
                continue
            row = {k: keep(k, v) for k, v in row.items() if not k.startswith("_")}
            if row.get("rank") and row["rank"] not in ("1", "2", "3"):
                bad.append(f"{where}: rank - 1, 2 или 3")
            row["rank"] = int(row["rank"]) if row.get("rank") in ("1", "2", "3") else None
            row["_at"] = where
            good.append(row)
    return good, bad


def load_topics(search):
    try:
        return json.loads((Path(search) / "topics.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise Broken(f"не читается topics.json: {e}")


def web(url):
    """Настоящий адрес страницы, а не javascript:, file: или обрывок."""
    try:
        return bool(re.match(r"https?://[^\s/\x00-\x1f]+\.[^\s/\x00-\x1f]+", url) and robots.ascii_url(url))
    except (TypeError, ValueError):
        return False


def is_date(value):
    try:
        return bool(DATE.match(value)) and bool(datetime.date.fromisoformat(value))
    except (TypeError, ValueError):
        return False


def yes(value):
    return str(value or "").strip().lower() in ("да", "true", "yes", "1")


def scam(r):
    """Место отвергнуто из-за признаков обмана."""
    return r.get("fit") == "no" and (yes(r.get("scam")) or bool(SCAM.search(str(r.get("why") or ""))))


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
            if "url" in needed and r.get("url") and not web(r["url"]):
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
        if r.get("checked") and not is_date(r["checked"]):
            yield "checked - дата вида 2027-01-31"
        if r.get("posted") and not is_date(r["posted"]):
            yield "posted - дата вида 2027-01-31 или пусто"
        if r.get("origin") and not web(r["origin"]):
            yield "origin - не адрес страницы"
        if any(v not in ("yes", "part", "no", "unknown") for v in (r.get("needs") or {}).values()):
            yield 'needs - вида {"SQL": "yes", "Python": "part", "Go": "no", "Kafka": "unknown"}'
        if yes(r.get("scam")) and r.get("fit") != "no":
            yield "при scam нужен fit=no и признак обмана в why"

    def fact(r):
        if r.get("section") and r["section"] not in FACTS:
            yield "section бывает: " + ", ".join(FACTS)

    def closed(r):
        if r.get("why") and r["why"] not in WHY:
            yield "why бывает: " + ", ".join(WHY)

    look("found", ("name", "url", "kind", "what", "fit", "checked"), found)
    look("facts", ("section", "text", "url", "checked"), fact)
    look("sources", ("name", "url", "looked", "date"),
         lambda r: ["every - число дней между проверками"] if r.get("every") and not re.fullmatch(r"[1-9]\d{0,2}", r["every"]) else [])
    look("closed", ("name", "url", "why", "look"), closed)
    look("questions", ("id", "q"), lambda r: ())
    ids = [r.get("id") for r in rows(folder, "questions")[0]]
    out += [f"questions: номер {i} повторяется, дай новому вопросу следующий" for i in dict.fromkeys(ids) if i and ids.count(i) > 1]
    return out


HINTS = ("Дословно, с датой.", "Каждый ответ отдельной строкой", "Условия, по которым чаты решают", "От чего человек отказался и почему.",
         "Что проверено и повторять не надо", "Как о человеке говорить и о чём молчать")


def profile(search):
    """{раздел: [строки]} из profile.md без подсказок шаблона. Раздел узнаётся по первым словам."""
    out, now = {}, ""
    for line in text_of(Path(search) / "profile.md").splitlines():
        head = re.match(r"##\s+(.+)", line)
        if head:
            now = head[1].strip().lower()
            out.setdefault(now, [])
        elif now and line.strip() and not line.strip().startswith(HINTS) and not re.fullmatch(r"\s*[-*]\s*[^:]+:\s*", line):
            out[now].append(line.rstrip())
    return out


def said(search, *starts):
    return [line for name, rows_ in profile(search).items() if name.startswith(starts) for line in rows_]


# ---------- сведение тем вместе ----------

def norm(url):
    u = urlsplit(str(url).strip())
    query = urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
                       if not k.lower().startswith("utm_") and k.lower() not in ("fbclid", "gclid")])
    inner = "#" + u.fragment if u.fragment[:1] in ("/", "!") else ""  # на таких сайтах страница стоит после решётки
    return u.netloc.lower().removeprefix("www.") + u.path.rstrip("/") + (f"?{query}" if query else "") + inner


def over(old, new):
    """Новая запись поверх старой: пустое берётся из старой, кроме причин прежнего решения и прошедшего срока."""
    gone = ("why", "terms", "late", "deadline" if old.get("late") else "late", "scam", "_scam", "_mine")
    return {**{k: v for k, v in old.items() if k not in gone}, **{k: v for k, v in new.items() if v not in (None, "", [])}}


def wins(item, old, better):
    """Какая из записей двух тем главнее: признак обмана, затем решение человека из found-99, затем лучшая."""
    def weight(r):
        if r.get("fit") == "no" and r.get("_scam"):
            return 0
        return 1 if r.get("_mine") and r.get("fit") == "no" else 2
    if weight(item) != weight(old) or weight(item) < 2:
        return weight(item) < weight(old)
    return bool(better and better(item) < better(old))


def merge(items, key, better=None):
    """Повторы в одну запись: в одной теме верна последняя строка, между темами - лучшая. topics помнит, кто нашёл,
    against - почему то же место отвергла другая тема."""
    mine, out = {}, {}
    for item in items:
        k = (item["topics"][0], key(item))
        mine[k] = over(mine[k], item) if k in mine else item
    for (_, k), item in mine.items():
        if k not in out:
            out[k] = item
            continue
        best, other = (item, out[k]) if wins(item, out[k], better) else (out[k], item)
        if other.get("fit") == "no":
            other = {a: b for a, b in other.items() if a != "scam"}
        out[k] = {**over(other, best), "topics": sorted(set(best["topics"] + other["topics"]))}
        if other.get("fit") == "no" and best.get("fit") != "no" and not (other.get("late") and best.get("deadline")):
            out[k]["against"] = other.get("why") or f"срок прошёл {other.get('deadline')}"
    return list(out.values())


def gaps_in(r):
    """Чем меньше нехватающего, тем выше место среди равных."""
    marks = list((r.get("needs") or {}).values())
    return marks.count("no") * 3 + marks.count("part") * 2 + marks.count("unknown")


def rank_of(r):
    fit = r.get("fit")
    return (FIT.index(fit) if fit in FIT else 1, r.get("rank") or 3, gaps_in(r), r.get("deadline") or "9999",
            -int(r["posted"].replace("-", "")) if is_date(r.get("posted")) else 0)


LEGAL = re.compile(r"(?<!\w)(?:ооо|оао|зао|пао|ао|ип|llc|l\.l\.c|inc|ltd|limited|gmbh|corp|corporation|s\.r\.o|d\.o\.o|sp\. z o\.o|jsc|шпс)(?!\w)")


def firm(name):
    """Название компании для сравнения: без регистра, кавычек и формы собственности."""
    text = LEGAL.sub(" ", pages.plain(name or ""))
    return " ".join(re.findall(r"[\w+#]+", text)) or pages.plain(name or "")


def role(r):
    company = firm(r.get("company"))
    text = " ".join(re.findall(r"[\w+#]+", LEGAL.sub(" ", pages.plain(r.get("name", "")))))
    return f" {text} ".replace(f" {company} ", " ").strip() or text


def addresses(r):
    return {norm(u) for u in [r["url"], r.get("origin"), *r.get("_also", [])] if web(u)}


def twins(found):
    """Одна вакансия с двух сайтов: связаны второй ссылкой либо совпали компания и должность на разных сайтах."""
    out, by_addr, by_role = [], {}, {}
    for r in found:
        mine = addresses(r)
        pair = (firm(r["company"]), role(r), pages.plain(r.get("place") or "")) if r.get("company") and r.get("kind") == "job" else None
        at = next((by_addr[a, strict] for a in mine for strict in (True, False)
                   if (a, strict) in by_addr and (strict or (r.get("origin") and a == norm(r["origin"])))), None)
        if at is not None and r.get("company") and out[at].get("company") and firm(r["company"]) != firm(out[at]["company"]):
            at = None
        if at is None and pair in by_role:
            there = out[by_role[pair]]
            if robots.host_of(there["url"]).removeprefix("www.") != robots.host_of(r["url"]).removeprefix("www.") and not (
                    r.get("pay") and there.get("pay") and pages.plain(r["pay"]) != pages.plain(there["pay"])):
                at = by_role[pair]
        if at is None:
            at = len(out)
            out.append(r)
            if pair:
                by_role[pair] = at
        else:
            old = out[at]
            best, other = (r, old) if wins(r, old, rank_of) else (old, r)
            kept = {k: v for k, v in other.items() if k not in ("url", "name", "source", "origin")}
            both = {**over(kept, best), "topics": sorted(set(r["topics"] + old["topics"]))}
            also = [*old.get("_also", []), *r.get("_also", []), other["url"]]
            if web(other.get("origin")):
                also.append(other["origin"])
            both["_credit"] = [*best.get("_credit", []), *other.get("_credit", [])]
            seen = {norm(both["url"])}
            both["_also"] = [u for u in also if not (norm(u) in seen or seen.add(norm(u)))]
            both["_keys"] = [place_key(old), place_key(r), *old.get("_keys", [])]
            if other.get("fit") == "no" and best.get("fit") != "no" and other.get("why"):
                both["against"] = other["why"]
            out[at] = both
        r = out[at]
        by_addr.setdefault((norm(r["url"]), False), at)
        if web(r.get("origin")):
            by_addr.setdefault((norm(r["origin"]), True), at)
        for u in r.get("_also", []):
            by_addr.setdefault((norm(u), True), at)
    return out


def place_key(r):
    return norm(r["url"]), str(r["name"]).strip().lower()


def places_of(folder, topic):
    """Места одной темы без повторов: исправление - новая строка о том же месте, а не ещё одно место."""
    good = [{**r, "topics": [topic]} for r in rows(folder, "found")[0] if web(r.get("url")) and r.get("name")]
    return merge(good, place_key)


def number(search, places, rejected=()):
    """Постоянные номера: место сохраняет свой при каждой новой сборке, номер отвергнутого никому не переходит."""
    path = search / "numbers.json"
    try:
        book = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else []
    except (OSError, ValueError) as e:
        raise Broken(f"не читается numbers.json, в нём номера мест: {e}. Удалишь его - места получат новые номера")
    exact = {(b["url"], b["name"]): b["n"] for b in book}
    by_url, now, taken = {}, {}, set(map(place_key, rejected))
    for b in book:
        if (b["url"], b["name"]) not in taken:
            by_url.setdefault(b["url"], []).append(b["n"])
    for p in places:
        now[norm(p["url"])] = now.get(norm(p["url"]), 0) + 1
    last, used = max((b["n"] for b in book), default=0), set()
    for p in places:
        url, name = place_key(p)
        n = exact.get((url, name))
        if n is None:
            n = next((exact[k] for k in p.get("_keys", []) if exact.get(k) not in used and k in exact), None)
        if n is None and now[url] == 1 and len(by_url.get(url, [])) == 1:
            n = by_url[url][0]
        if n is None or n in used:
            last += 1
            n = last
        used.add(n)
        p["n"] = n
        if (url, name) not in exact:
            book = [b for b in book if b["n"] != n] + [{"n": n, "url": url, "name": name}]
    replace(path, json.dumps(sorted(book, key=lambda b: b["n"]), ensure_ascii=False, indent=0) + "\n")


def collect(search, today=None):
    """Всё найденное одного поиска: места с номерами, факты, источники, закрытые сайты."""
    search = Path(search)
    today = today or datetime.date.today().isoformat()
    data = load_topics(search)
    got = {"found": [], "facts": [], "sources": [], "closed": []}
    for topic in data["topics"]:
        for name in got:
            for r in rows(search / "topics" / topic["dir"], name)[0]:
                if web(r.get("url")) and r.get("text" if name == "facts" else "name"):
                    r["topics"] = [topic["id"]]
                    got[name].append(r)
    history, _ = events.load(search)
    boards = robots.listed().get("credit", [])
    names = {}
    for r in got["found"]:
        names.setdefault(norm(r["url"]), {}).setdefault(r["topics"][0], set()).add(place_key(r)[1])
    told = {}
    for e in history:
        told.setdefault(norm(e["url"]), []).append(e)

    def about(r):
        """События места. Совпал только адрес, а место на нём одно - это оно же под другим названием."""
        out = []
        for a in addresses(r):
            mine = [e for e in told.get(a, []) if (norm(e["url"]), e.get("name", "").strip().lower()) in (place_key(r), *r.get("_keys", []))]
            if not mine and a in told and all(len(v) == 1 for v in names.get(a, {}).values()) and (
                    a == norm(r["url"]) or len({e.get("name", "").lower() for e in told[a]}) == 1):
                mine = told[a]
            out += mine
        return sorted(out, key=lambda e: e["date"])

    for r in got["found"]:
        r["_scam"] = scam(r)
        r["_mine"] = r.get("_at", "").startswith("found-99.")
        credit = [(b["name"], u) for u in (r["url"], r.get("origin")) if web(u) for b in boards if robots.covers(b["site"], u)]
        if credit:
            r["_credit"] = credit
        if is_date(r.get("deadline")) and r["deadline"] < today and r.get("fit") != "no" and not (told and events.applied(about(r))):
            r["fit"], r["late"] = "no", True
    found = twins(merge(got["found"], place_key, rank_of))
    for r in found:
        r["_events"] = about(r) if told else []
        now = events.last(r["_events"])
        if not now:
            continue
        if now["event"] in ("declined", "gone"):
            r.pop("late", None)
            r["fit"], r["why"] = "no", now.get("text") or events.NAMES[now["event"]]
        elif events.applied(r["_events"]) and r.get("fit") == "no" and not r.get("_scam"):
            r["fit"] = "yes"  # отклик уже ушёл: запоздалый отказ темы этого не отменяет
            r.pop("late", None)
    order = {k: i for i, k in enumerate(KINDS)}
    places = [r for r in found if r.get("fit") != "no"]
    places.sort(key=lambda r: (order.get(r.get("kind"), 99),) + rank_of(r) + (str(r["name"]).lower(),))
    rejected = [r for r in found if r.get("fit") == "no"]
    number(search, places, rejected)
    return {"title": data["title"], "date": today, "topics": data["topics"], "places": places, "rejected": rejected,
            "events": history, "quiet": bool(data.get("quiet")),
            "facts": merge(got["facts"], lambda r: (r.get("section"), str(r.get("text")).strip().lower())),
            "sources": merge(got["sources"], lambda r: norm(r["url"])),
            "closed": sorted(merge(got["closed"], lambda r: norm(r["url"])),
                             key=lambda r: (r.get("rank") or 3, str(r["name"]).lower()))}


# ---------- документ как список блоков ----------
# блок: (вид, строки, якорь карточки или номер пункта); строка: (стиль, кусочки); кусочек: (t|b|a|ref, текст, адрес или номер)

INLINE = re.compile(r"\*\*(?P<b>.+?)\*\*"
                    r"|\[(?P<name>[^\]]+)\]\(<?(?P<url>(?:https?://|mailto:)(?:[^()<>\s]|\([^()<>\s]*\))+)>?\)"
                    r"|№\s?(?P<ref>[1-9]\d*)(?![\w/-])"
                    r"|(?P<raw>https?://(?:[^\s<>«»()]|\([^\s<>«»()]*\))*(?:[^\s<>«».,;:!?()]|\([^\s<>«»()]*\)))"
                    r"|(?P<mail>[\w.+-]+@[\w-]+\.[\w.-]*\w)")


def link(text, url):
    """Ссылка; адрес не страницы и не почты остаётся просто текстом."""
    return ("a", text, url) if web(url) or re.match(r"mailto:[^\s\x00-\x1f]+$", url) else ("t", text, None)


def inline(text, refs=()):
    out, at, text = [], 0, re.sub(r"\s+", " ", str(text)).strip()
    for m in INLINE.finditer(text):
        if m.start() > at:
            out.append(("t", text[at:m.start()], None))
        if m["b"]:
            out += [("b" if k == "t" else k, t, w) for k, t, w in inline(m["b"], refs)]
        elif m["name"]:
            out.append(link(m["name"], m["url"]))
        elif m["ref"]:
            n = int(m["ref"])
            out.append(("ref", f"№\u00a0{n}", n) if n in refs else ("t", m[0], None))
        elif m["raw"]:
            out.append(link(m["raw"], m["raw"]))
        else:
            out.append(("a", m["mail"], "mailto:" + m["mail"]))
        at = m.end()
    if at < len(text):
        out.append(("t", text[at:], None))
    return out


def defang(text):
    """Текст без единой ссылки, которую можно нажать."""
    text = "".join(t for _, t, _ in inline(text))
    text = re.sub(r"(?i)\bhttps?://|mailto:", "", text)
    return re.sub(r"(?<=\w)\.(?=[a-zа-яё]{2,})", "[.]", text, flags=re.I).replace("@", "[@]")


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
            n = int(mark[2] or 0)
            if n and blocks and blocks[-1][0] == "ol":
                n = blocks[-1][2] + 1
            blocks.append(("ol" if n else "li", [("", inline(mark[3], refs))], n or None))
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
        try:
            mine = dict(json.loads(text_of(own)))
        except (TypeError, ValueError) as e:
            raise Broken(f"не читается labels.json: {e}")
        for key, value in mine.items():
            if isinstance(value, dict) and isinstance(base.get(key), dict):
                base[key].update(value)
            else:
                base[key] = value
    return base


def day(value, L):
    return datetime.date.fromisoformat(value).strftime(L["date"]) if is_date(value) else str(value or "")


def sentence(*parts):
    return " · ".join(str(p).strip().rstrip(".") for p in parts if p not in (None, "", []))


def unpaid(pay, label):
    """«Не указана» сама по себе непонятна: подписываем, что речь об оплате."""
    return f"{label}: {pay}" if pay and not re.search(r"(?i)\d|оплат|зарплат|pay|salar", pay) else pay


def own_text(search, name, refs):
    return from_md(text_of(Path(search) / name), refs)


def compose(search, data, L):
    """(заголовок, подзаголовок, [(название раздела, [блоки])])"""
    refs = {p["n"] for p in data["places"]}
    parts = [(L["summary"], own_text(search, "summary.md", refs)), (L["start"], own_text(search, "start.md", refs))]

    import access  # он сам опирается на этот файл
    book = access.load(Path(search).parent)[0] if (Path(search).parent / access.FILE).is_file() else {}

    def marked(r):
        c = access.look_up(book, r["url"]) if book else None
        return yes(r.get("chosen")) or bool(c and c["pick"] == "open")

    soon = sorted((p for p in data["places"] if is_date(p.get("deadline")) and not events.applied(p["_events"])),
                  key=lambda p: (p["deadline"], p["n"]))
    parts.append((L["soon"], [("li", [("", [("b", day(p["deadline"], L), None), ("t", " ", None),
                                            ("ref", f"№\u00a0{p['n']}", p["n"]), ("t", f" {p['name']}", None)])], None)
                              for p in soon[:20]]))

    def card(p):
        first = [("b", f"№\u00a0{p['n']}. ", None), ("a", str(p["name"]), p["url"])]
        if p.get("company") and firm(p["company"]) not in firm(p["name"]):
            first.append(("t", f" — {p['company']}", None))
        if p.get("place"):
            first.append(("t", f", {p['place']}", None))
        lines = [("place", first), ("", inline(p.get("what", "")))]
        until = f"{L['until']} {day(p['deadline'], L)}" if p.get("deadline") else ""
        meta = sentence(unpaid(p.get("pay"), L["pay"]), until)
        if meta:
            lines.append(("", inline(meta)))
        if p.get("fits"):
            lines.append(("", [("b", L["fits"] + ": ", None)] + inline(p["fits"])))
        needs = p.get("needs") or {}
        if needs:
            groups = [f"{L['needs'][k]}: " + ", ".join(n for n, v in needs.items() if v == k)
                      for k in ("yes", "part", "unknown", "no") if k in needs.values()]
            lines.append(("", [("b", L["match"] + ": ", None)] + inline("; ".join(groups))))
        if p.get("terms"):
            lines.append(("", [("b", L["if"] + ": ", None)] + inline(p["terms"])))
        if p.get("contact"):
            lines.append(("", [("b", L["contact"] + ": ", None)] + inline(p["contact"])))
        now = events.last(p["_events"])
        if now:
            step = f"{L['events'].get(now['event'], now['event'])} {day(now['date'], L)}"
            after = f"{L['next']} {day(now['next'], L)}" if now.get("next") else ""
            lines.append(("", [("b", L["step"] + ": ", None)] + inline(sentence(step, now.get("text"), after))))
        seen = f"{L['checked']} {day(p.get('checked'), L)}" if p.get("checked") else ""
        posted = f"{L['posted']} {day(p['posted'], L)}" if is_date(p.get("posted")) else ""
        credit = dict((norm(u), (n, u)) for n, u in reversed(p.get("_credit", [])))
        origin = "" if credit or not p.get("source") else f"{L['source']}: {p['source']}"
        tail = inline(sentence(f"«{str(p['quote']).strip('«»')}»" if p.get("quote") else "", posted, seen, origin, L["chosen"] if marked(p) else ""))

        def more(label, urls):
            for u, text in urls:
                tail.extend(([("t", " · ", None)] if tail else []) + [("t", label + ": ", None), link(text, u)])

        more(L["source"], [(u, n) for n, u in credit.values()])
        others, known = [], {norm(p["url"]), *credit}
        for u in [p.get("origin"), *p.get("_also", [])]:
            if web(u) and norm(u) not in known:
                known.add(norm(u))
                others.append((u, robots.host_of(u).removeprefix("www.")))
        more(L["also"], others)
        lines.append(("small", tail))
        return ("card", [x for x in lines if x[1]], f"n{p['n']}")

    going = [p for p in data["places"] if events.applied(p["_events"])]
    parts.append((L["going"], [card(p) for p in sorted(going, key=lambda p: (events.last(p["_events"]).get("next") or "9999", p["n"]))]))
    fresh = [p for p in data["places"] if not events.applied(p["_events"])]
    for kind in KINDS + tuple(sorted({str(p.get("kind")) for p in data["places"]} - set(KINDS))):
        parts.append((L["kinds"].get(kind, kind), [card(p) for p in fresh if str(p.get("kind")) == kind]))
    cheated = [r for r in data["rejected"] if scam(r)]
    bad = set().union(*(addresses(r) for r in cheated))

    def fact_link(f):
        text = f.get("source") or robots.host_of(f["url"])
        return ("t", defang(text), None) if f.get("section") == "risk" and norm(f["url"]) in bad else ("a", text, f["url"])
    for section in FACTS:
        parts.append((L["facts"][section], [
            ("li", [("", (inline(defang(f["text"])) if norm(f["url"]) in bad else inline(f["text"])) + [("t", " (", None), fact_link(f),
                                              ("t", f", {day(f.get('checked'), L)})", None)])], None)
            for f in data["facts"] if f.get("section") == section]))
    watch = [(s, s.get("again") or (L["every"].format(days=s["every"]) if re.fullmatch(r"[1-9]\d{0,2}", str(s.get("every") or "")) else ""))
             for s in data["sources"]]
    parts.append((L["watch"], [("li", [("", [("a", str(s["name"]), s["url"])] + inline(": " + sentence(often, s.get("looked"))))], None)
                               for s, often in watch if often]))

    def refused(r):
        if scam(r):
            return [("t", defang(r["name"]) + ": " + defang(r.get("why") or "") + f" ({L['scam']})", None)]
        who = f" — {r['company']}" if r.get("company") and firm(r["company"]) not in firm(r["name"]) else ""
        return [("a", str(r["name"]), r["url"]),
                ("t", who + ": " + (f"{L['late']} {day(r['deadline'], L)}" if r.get("late") else str(r.get("why", ""))), None)]

    parts.append((L["rejected"], [("li", [("", refused(r))], None) for r in data["rejected"]]))
    parts.append((L["gaps"], own_text(search, "gaps.md", refs)))
    listed = []
    for topic in data["topics"]:
        mine = [s for s in data["sources"] if s["topics"][0] == topic["id"]]
        if mine:
            listed.append(("h3", [("", [("t", str(topic["name"]), None)])], None))
        for s in mine:
            count = f"{L['count']} {s['count']}" if s.get("count") not in (None, "") else ""
            listed.append(("li", [("", [("a", str(s["name"]), s["url"])]
                                   + inline(": " + sentence(s.get("looked"), count, day(s.get("date"), L), L["chosen"] if marked(s) else "")))], None))
    parts.append((L["sources"], listed))
    def pick(c):
        return (access.look_up(book, c["url"]) or {}).get("pick") if book and c.get("why") != "paid" else None

    read = {access.site_of(s["url"]) for s in data["sources"] if marked(s)}
    left = [c for c in data["closed"] if pick(c) != "skip" and not (pick(c) == "open" and access.site_of(c["url"]) in read)]
    shut = [("p", [("", inline(L["closed_note"]))], None)] if left else [("p", [("", inline(L["closed_settled" if data["closed"] else "closed_none"]))], None)]
    for c in left:
        lines = [("", [("a", str(c["name"]), c["url"])]), ("", [("b", L["look"] + ": ", None)] + inline(c.get("look", ""))),
                 ("small", inline(L["reason"] + ": " + sentence(L["why"].get(c.get("why"), c.get("why")), c.get("hint"))))]
        shut.append(("ol", lines, len(shut)))
    parts.append((L["closed"], shut))
    made = L["made"].format(date=day(data["date"], L), topics=len(data["topics"]), places=len(data["places"]),
                            closed=len(left))
    title = (L["quiet_title"] if data["quiet"] else L["title"]).format(title=data["title"])
    return title, made, [(name, blocks) for name, blocks in parts if blocks]


# ---------- md ----------

def md_inline(pieces):
    out = ""
    for kind, text, where in pieces:
        text = re.sub(r"<(?=[a-zA-Z/!?])", r"\\<", text)
        text = text.replace("[", "\\[").replace("]", "\\]") if kind in ("a", "ref") else text.replace("](", "]\\(")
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
        listing = []
        for kind, lines, anchor in blocks + [("end", [], None)]:
            if kind not in ("li", "ol") and listing:
                out.append("\n".join(listing))
                listing = []
            body = [md_inline(x) for _, x in lines]
            if kind == "h3":
                out.append("### " + body[0])
            elif kind in ("li", "ol"):
                listing.append(("- " if kind == "li" else f"{anchor}. ") + "  \n   ".join(body))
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
                out.append(("<li>" if kind == "li" else f'<li value="{anchor}">') + (body[0][1] if len(body) == 1 else many) + "</li>")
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


def docx_numbering(starts):
    """starts - с какого номера начинается каждый нумерованный список."""
    def level(fmt, text):
        return (f'<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/>'
                '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="454" w:hanging="340"/></w:pPr></w:lvl>')

    return (HEAD + f'<w:numbering {W}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>'
            + level("bullet", "•") + '</w:abstractNum><w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>'
            + level("decimal", "%1.") + '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
            + "".join(f'<w:num w:numId="{n}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="{start}"/>'
                      "</w:lvlOverride></w:num>" for n, start in enumerate(starts, 2)) + "</w:numbering>")


def to_docx(path, title, made, parts, lang):
    links, body, starts, marks = {}, [], [], 0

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
                starts.append(anchor)
            before = kind
            if kind == "h3":
                para("Heading2", pieces(lines[0][1]))
            elif kind in ("li", "ol"):
                num = item(1 if kind == "li" else len(starts) + 1)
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
        "word/styles.xml": docx_styles(lang), "word/numbering.xml": docx_numbering(starts),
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
        text = text_of(search / name)
        if not text.strip():
            warnings.append(f"нет раздела «{what}»: напиши {name}")
        known = {p["n"] for p in data["places"]}
        gone = [n for n in map(int, re.findall(r"№\s?([1-9]\d*)(?![\w/-])", text)) if n not in known]
        if gone:
            warnings.append(f"{name} ссылается на номера, которых нет: {', '.join(map(str, gone))}")
    warnings += [f"№ {p['n']} {p['name']}: другая тема его отвергла ({p['against']}). Проверь и поправь запись"
                 for p in data["places"] if p.get("against")]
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
