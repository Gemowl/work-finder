"""Что человек решил про закрытые сайты и сколько раз программа сегодня ходила на сайты со своим пределом.

Всё лежит в личной папке searches/. Нет записи о сайте - сайт закрыт, как и раньше.
"""
import hashlib
import json
import re
import time
from pathlib import Path

import report
import robots

FILE = "closed-sites.md"
PICKS = {"skip": "пропустить", "self": "человек посмотрит сам", "open": "открыть всё равно"}
VIAS = {"read": "программой", "browser": "только встроенным браузером"}
BROWSER_ONLY = ("login", "captcha", "script")
NEVER = ("paid", "geo", "error")
PAUSE = 5.0
MOST = 20
FRESH = 3600  # ту же страницу (--part 2, --links) в течение часа берём из памяти
HEAD = ("# Закрытые сайты: выбор человека\n\nВедёт команда finder.py site. Строка: сайт | выбор | дата | почему закрыт | чем читать.\n"
        "skip - пропустить, self - посмотрю сам, open - открыть всё равно.\n\n")
SHARED = ("co.uk", "com.tr", "com.ru", "co.il", "com.au", "github.io", "vercel.app", "netlify.app", "herokuapp.com")


def site_of(text):
    """Имя сайта без www и пути; пусто, если это не имя сайта."""
    text = text.strip().strip("`*").lower()
    host = robots.host_of(text if "://" in text else "https://" + text).removeprefix("www.").rstrip(".")
    if not re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", host) or robots.inside(host) or host in SHARED:
        return ""
    return host


def cells_of(line):
    return [c.strip() for c in line.strip().lstrip("-* ").strip("|").split("|")]


def load(home):
    """({сайт: выбор}, [строки, которые программа не поняла])."""
    book, odd = {}, []
    for line in report.text_of(Path(home) / FILE).splitlines():
        if "|" not in line:
            if line.strip() and line not in HEAD and not line.startswith(("# ", "Не разобрано программой")):
                odd.append(line)
            continue
        cells = cells_of(line)
        site = site_of(cells[0])
        # незнакомая причина или способ чтения - опечатка: по ней не решить, кому читать сайт, поэтому строка не принята
        clear = len(cells) == 5 and cells[3] in ("", "-", *report.WHY) and cells[4] in VIAS
        if clear and site and cells[1] in PICKS and report.is_date(cells[2]):
            why = cells[3].strip("-")
            via = "browser" if cells[4] == "browser" or why in BROWSER_ONLY else "read"
            if why in NEVER and cells[1] == "open":
                cells[1] = "self"
            book[site] = {"site": site, "pick": cells[1], "date": cells[2], "why": why, "via": via}
        elif not line.startswith("Ведёт команда"):
            odd.append(line)
    return book, odd


def look_up(book, url):
    """Выбор для адреса: только для этого же имени сайта."""
    return book.get(robots.host_of(url).removeprefix("www.").rstrip("."))


def choose(home, site, pick, today, why=""):
    book, odd = load(home)
    odd = [line for line in odd if site_of(cells_of(line)[0]) != site]  # выбор записан заново: непонятая строка о нём не нужна
    why = why or book.get(site, {}).get("why", "")
    via = "browser" if why in BROWSER_ONLY else "read"
    book[site] = {"site": site, "pick": pick, "date": today, "why": why, "via": via}
    text = HEAD + "".join(f"- {c['site']} | {c['pick']} | {c['date']} | {c['why'] or '-'} | {c['via']}\n" for c in book.values())
    if odd:
        text += "\nНе разобрано программой, запиши заново:\n" + "\n".join(odd) + "\n"
    Path(home).mkdir(parents=True, exist_ok=True)
    report.replace(Path(home) / FILE, text)
    return book[site]


class Access:
    """Выбор человека и счёт обращений за сутки. lock - замок на папку, общий для всех чатов."""

    def __init__(self, home, today, lock, sleep=time.sleep, clock=time.time):
        self.home, self.today, self.lock, self.sleep, self.clock = Path(home), today, lock, sleep, clock
        self.store = self.home / ".visits"

    again = FRESH  # 0 - проверка «жива ли цитата»: только свежая страница

    allowed = True  # False - этот запуск выбор знает, но сам закрытое не открывает: сайт читает один назначенный чат

    def known(self, url):
        return look_up(load(self.home)[0], url) if (self.home / FILE).is_file() else None

    def choice(self, url):
        c = self.known(url)
        return {**c, "via": "wait"} if c and c["pick"] == "open" and c["via"] == "read" and not self.allowed else c

    def book(self):
        try:
            return json.loads((self.store / "book.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def keep(self, book):
        report.replace(self.store / "book.json", json.dumps(book, ensure_ascii=False))

    def path(self, url):
        return self.store / (hashlib.sha1(url.encode("utf-8", "replace")).hexdigest()[:20] + ".json")

    def take(self, key, url, most, pause, fresh, first=True):
        """Занять одно обращение. ((код, текст) из памяти или None, причина отказа или ''.)"""
        self.store.mkdir(parents=True, exist_ok=True)
        with self.lock(self.store):
            now, book, saved = self.clock(), self.book(), self.path(url)
            for old in self.store.glob("*.json"):
                if old.name != "book.json" and now - old.stat().st_mtime > 86400:
                    old.unlink()
            try:
                if now - json.loads(saved.read_text(encoding="utf-8"))["at"] < fresh:
                    return tuple(json.loads(saved.read_text(encoding="utf-8"))["answer"]), ""
            except (OSError, ValueError, KeyError):
                pass
            row = book.get(key, {})
            if row.get("day") != self.today:
                row = {"day": self.today, "count": 0, "last": row.get("last", 0)}
            if first and row["count"] >= most:
                return None, f"на сегодня предел исчерпан: {most} обращений к {key} в сутки"
            row["count"] += 1 if first else 0
            start = max(now, row["last"] + pause)  # место в очереди занято сразу, ждём без замка
            row["last"] = start
            book[key] = row
            self.keep(book)
        if start > now:
            self.sleep(start - now)
        return None, ""

    def remember(self, url, answer):
        if answer[0] == 200:
            report.replace(self.path(url), json.dumps({"at": self.clock(), "answer": list(answer)}, ensure_ascii=False))

    def limited(self, url, row, get):
        saved, stop = self.take(row["site"], url, int(row.get("daily", 4)), float(row.get("pause", robots.PAUSE)), 86400)
        if stop:
            return (0, ""), f"{stop}. Так просит сайт: {row['why']} ({row['source']})"
        if saved:
            return saved, ""
        answer = get()
        self.remember(url, answer)
        return answer, ""

    def chosen(self, url, choice, get, first=True):
        row = robots.entry(url, ("limits",))[1]
        saved, stop = self.take(choice["site"], url, min(MOST, int(row.get("daily", MOST))),
                                max(PAUSE, float(row.get("pause", 0))), self.again, first)
        if stop:
            return (0, ""), stop
        if saved:
            return saved, ""
        answer = get()
        self.remember(url, answer)
        return answer, ""
