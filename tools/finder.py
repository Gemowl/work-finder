#!/usr/bin/env python3
"""Папки, проверка и отчёт одного поиска работы. Нужен только Python 3.9+, ставить ничего не надо.

  finder.py new "<тема>"                         завести поиск, напечатать его папку
  finder.py list                                 какие поиски уже есть
  finder.py topic <поиск> "<название>"           завести тему для отдельного чата
  finder.py set <поиск> <номер> state=running thread=<id> note="..."   отметить состояние темы
  finder.py answer <поиск> <номер> <q1> "<ответ>"   записать ответ человека на вопрос чата
  finder.py status <поиск>                       сколько найдено, что с темами, какие вопросы ждут
  finder.py check <поиск> [<номер>]              ошибки в записях
  finder.py robots <адрес> [<адрес> ...] [--visit]   можно ли программе читать страницу
  finder.py read <адрес> [--find <слово>] [--links] [--part 2] [--chosen]   спросить разрешение и прочитать
  finder.py site [<сайт> [skip|self|open] [why=robots]]   выбор человека по закрытым сайтам
  finder.py links <поиск> [--rank 1]             открываются ли ссылки мест
  finder.py report <поиск>                       собрать один документ: docx, html и md

  finder.py event <поиск> [<номер или адрес> [<событие>]] [date=...] [form=letter] [next=...] [text="..."]
                                                 записать, что было с местом; без события - показать журнал
  finder.py event <поиск> undo <e1>              отменить ошибочное событие
  finder.py due <поиск>                          кому пора напомнить и какие сайты пора проверить снова

  finder.py quote <поиск> <номер или адрес>      жива ли цитата: открыть страницу и найти её
  finder.py draft <поиск> <номер> [--form letter] [--final]   проверить черновик отклика
  finder.py note <поиск> company|role|skill "<название>" [level=...] [proof=...] [text=...] [url=...] [alias=...]
                                                 что запомнить в карточке
  finder.py cards <поиск>                        собрать карточки для Obsidian
  finder.py update [--yes]                       обновить репозиторий; новые права - после согласия

<поиск> - имя папки в searches/ или путь к ней; если поиск один, можно писать «.».
"""
import argparse
import collections
import concurrent.futures
import contextlib
import datetime
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import access  # noqa: E402
import cards  # noqa: E402
import draft  # noqa: E402
import events  # noqa: E402
import pages  # noqa: E402
import report  # noqa: E402
import robots  # noqa: E402
import update  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SEARCHES = ROOT / "searches"
STATES = ("planned", "running", "done", "stopped")
STATE_RU = {"planned": "в очереди", "running": "идёт", "done": "закончена", "stopped": "остановлена"}
FILES = ("found.jsonl", "facts.jsonl", "sources.jsonl", "closed.jsonl", "questions.jsonl")
MARK = {"open": "МОЖНО", "empty": "ПУСТО", "closed": "НЕЛЬЗЯ", "fail": "ОШИБКА"}
LETTERS = dict(zip("абвгдежзийклмнопрстуфхцчшщъыьэюяё",
                   "a b v g d e zh z i y k l m n o p r s t u f h c ch sh sch _ y _ e yu ya e".split()))


class Oops(Exception):
    """Ошибка, которую надо показать словами, без следа программы."""


def slug(text, size=40):
    out = "".join(LETTERS.get(c, c) for c in text.lower()).replace("_", "")
    return re.sub(r"[^a-z0-9]+", "-", out).strip("-")[:size].strip("-") or "poisk"


def today():
    return datetime.date.today().isoformat()


def save(path, data):
    report.replace(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def alive(pid):
    """Идёт ли ещё программа с таким номером."""
    if pid <= 0:
        return False
    if os.name == "nt":  # os.kill здесь убил бы процесс
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return kernel.GetLastError() == 5  # есть, но доступа нет
        code = ctypes.c_ulong()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return not ok or code.value == 259
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OverflowError):
        return True
    return True


def owner(lock):
    try:
        return lock.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def take_over(lock, held):
    """Снять замок упавшей команды. Снимает одна команда за раз: иначе вторая сняла бы уже новый замок первой."""
    guard = lock.with_name(lock.name + ".break")
    try:
        os.close(os.open(guard, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except OSError:
        with contextlib.suppress(OSError):
            if time.time() - guard.stat().st_mtime > 10:  # та команда сама упала посреди снятия
                guard.unlink()
        return False
    try:
        if owner(lock) != held:
            return False
        lock.unlink()
        return True
    except OSError:
        return False
    finally:
        with contextlib.suppress(OSError):
            guard.unlink()


@contextlib.contextmanager
def alone(search, wait=30.0, watch=15.0):
    """Записи правит одна команда за раз: агент запускает их пачкой. Замок живой команды ждём, упавшей - снимаем."""
    lock = search / "topics.lock"
    me = f"{os.getpid()} {os.urandom(6).hex()}"
    end = time.monotonic() + wait
    seen, since = None, 0.0  # какой замок перед нами и с какого момента он не менялся
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):
            held, now = owner(lock), time.monotonic()
            if held != seen:
                seen, since = held, now
            if held is not None:
                pid = int(held.split()[0]) if held[:1].isdigit() and held.split()[0].isdigit() else 0
                with contextlib.suppress(OSError):
                    age = time.time() - lock.stat().st_mtime
                    # пустой замок: команда прежней версии или обрыв посреди записи
                    dead = (pid and not alive(pid)) or (not pid and age > 10)
                    # Номер процесса со временем достаётся другой программе, поэтому старый замок с живым номером тоже снимаем.
                    # Но сначала наблюдаем за ним: команда, уснувшая вместе с компьютером, за это время допишет и снимет его сама
                    stuck = age > 600 and now - since >= watch
                    if (dead or stuck) and take_over(lock, held):
                        continue
            if now > end:
                raise Oops(f"папку заняла другая команда, повтори через минуту ({lock})")
            time.sleep(0.05)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(me)
        yield
    finally:
        if owner(lock) == me:
            with contextlib.suppress(OSError):
                lock.unlink()


def find_search(name):
    if name == ".":
        every = sorted(p.parent for p in SEARCHES.glob("*/topics.json"))
        if len(every) != 1:
            raise Oops(f"поисков {len(every)}, назови папку: " + ", ".join(p.name for p in every))
        return every[0]
    for path in (SEARCHES / name, Path(name)):
        if (path / "topics.json").is_file():
            return path.resolve()
    raise Oops(f"нет поиска «{name}»; список: finder.py list")


def find_topic(search, number):
    data = report.load_topics(search)
    for topic in data["topics"]:
        if topic["id"] == number.zfill(2):
            return data, topic
    raise Oops(f"нет темы {number}; есть: " + ", ".join(t["id"] for t in data["topics"]))


def template(name, **values):
    text = (ROOT / "templates" / name).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def cmd_new(a):
    base = SEARCHES / f"{today()}-{slug(a.title)}"
    folder, n = base, 2
    while folder.exists():
        folder, n = Path(f"{base}-{n}"), n + 1
    (folder / "topics").mkdir(parents=True)
    data = {"title": a.title, "created": today(), "topics": []}
    if a.quiet:
        data["quiet"] = True
    if a.who:
        data["who"] = slug(a.who)
    if a.role:
        data["role"] = a.role
    save(folder / "topics.json", data)
    for name in ("profile.md", "log.md"):
        report.replace(folder / name, template(name, title=a.title, date=today()))
    print(folder)


def cmd_list(a):
    rows = sorted(SEARCHES.glob("*/topics.json"))
    if not rows:
        print("Поисков ещё нет.")
    for path in rows:
        try:
            data = report.load_topics(path.parent)
        except report.Broken as e:
            print(f"{path.parent.name} | {e}")
            continue
        left = sum(t["state"] in ("planned", "running") for t in data["topics"])
        ready = "отчёт собран" if list(path.parent.glob("*.docx")) else "отчёта нет"
        print(f"{path.parent.name} | {data['title']} | тем {len(data['topics'])}, не закончено {left} | {ready}")


def cmd_topic(a):
    search = find_search(a.search)
    with alone(search):
        data = report.load_topics(search)
        number = f"{len(data['topics']) + 1:02d}"
        folder = search / "topics" / f"{number}-{slug(a.title, 30)}"
        folder.mkdir(parents=True, exist_ok=True)
        for name in FILES:
            (folder / name).touch()
        task = template("task.md", id=number, title=a.title, search=search.as_posix(), folder=folder.as_posix(),
                        root=ROOT.as_posix(), date=today())
        report.replace(folder / "task.md", task)
        data["topics"].append({"id": number, "name": a.title, "dir": folder.name, "state": "planned",
                               "thread": "", "note": ""})
        save(search / "topics.json", data)
    print(f"Тема {number}. Допиши задание: {(folder / 'task.md').as_posix()}")


def cmd_set(a):
    search = find_search(a.search)
    with alone(search):
        data, topic = find_topic(search, a.number)
        for pair in a.pairs:
            key, eq, value = pair.partition("=")
            if not eq or key not in ("state", "thread", "note", "name"):
                raise Oops(f"не понял «{pair}»; можно state=, thread=, note=, name=")
            if key == "state" and value not in STATES:
                raise Oops("state бывает: " + ", ".join(STATES))
            topic[key] = value
        save(search / "topics.json", data)
    print(f"{topic['id']} {topic['name']}: {STATE_RU[topic['state']]}")


def waiting(search):
    """[(тема, вопрос)] - вопросы чатов, на которые человек ещё не ответил."""
    out = []
    for topic in report.load_topics(search)["topics"]:
        folder = search / "topics" / topic["dir"]
        done = collections.Counter(str(r.get("id")) for r in report.rows(folder, "answers")[0])
        for q in report.rows(folder, "questions")[0]:
            if done[str(q.get("id"))]:
                done[str(q.get("id"))] -= 1
            else:
                out.append((topic, q))
    return out


def cmd_answer(a):
    search = find_search(a.search)
    _, topic = find_topic(search, a.number)
    folder = search / "topics" / topic["dir"]
    known = [str(q.get("id")) for q in report.rows(folder, "questions")[0]]
    if a.question not in known:
        raise Oops(f"в теме {topic['id']} нет вопроса {a.question}; есть: {', '.join(map(str, known)) or 'ни одного'}")
    with (folder / "answers.jsonl").open("a", encoding="utf-8") as f:
        row = json.dumps({"id": a.question, "answer": a.text, "date": today()}, ensure_ascii=False)
        f.write(report.ALIEN.sub("", row) + "\n")
    print(f"Записано. Отправь ответ чату темы {topic['id']}" + (f": {topic['thread']}" if topic["thread"] else ""))


def cmd_status(a):
    search = find_search(a.search)
    data = report.load_topics(search)
    print(f"{data['title']} ({search.name})")
    total = [0, 0, 0]
    for topic in data["topics"]:
        folder = search / "topics" / topic["dir"]
        found = report.places_of(folder, topic["id"])
        good = [r for r in found if r.get("fit") != "no"]
        facts = report.rows(folder, "facts")[0]
        closed = report.rows(folder, "closed")[0]
        total = [total[0] + len(good), total[1] + len(facts), total[2] + len(closed)]
        errors = len(report.problems(folder))
        print(f"{topic['id']} {topic['name']} | {STATE_RU[topic['state']]} | подходит {len(good)}, "
              f"не подошло {len(found) - len(good)}, фактов {len(facts)}, закрытых сайтов {len(closed)}"
              + (f" | ОШИБОК В ЗАПИСЯХ {errors}" if errors else "")
              + (f" | {topic['note']}" if topic["note"] else ""))
    print(f"Всего: мест {total[0]}, фактов {total[1]}, закрытых сайтов {total[2]}")
    if (search / events.FILE).is_file():
        got = report.collect(search, today())
        if len(got["places"]) != total[0]:
            print(f"В документе с учётом журнала, повторов и сроков: мест {len(got['places'])}")
        now = [x for x in reminders(got) if x[0] <= today()]
        if now:
            print(f"ПОРА НАПОМНИТЬ: {len(now)}, список: finder.py due {search.name}")
    for topic, q in waiting(search):
        options = q.get("options") or []
        options = " | ".join(map(str, options if isinstance(options, list) else [options]))
        print(f"ВОПРОС {topic['id']}/{q.get('id')}: {q.get('q')}" + (f" [{options}]" if options else ""))


def cmd_check(a):
    search = find_search(a.search)
    topics = report.load_topics(search)["topics"]
    if a.number:
        topics = [find_topic(search, a.number)[1]]
    count = 0
    for topic in topics:
        for line in report.problems(search / "topics" / topic["dir"]):
            print(f"{topic['id']} {line}")
            count += 1
    for line in [] if a.number else events.load(search)[1]:
        print(line)
        count += 1
    print(f"Ошибок: {count}" if count else "Записи в порядке.")
    return 1 if count else 0


def cmd_robots(a):
    checker = robots.Checker(a.agent)
    worst = 0
    for url in a.urls:
        state, why = checker.verdict(url, a.visit)
        choice = access.Access(SEARCHES, today(), alone).known(url) if state == "closed" else None
        if choice:
            why += f"; выбор человека: {access.PICKS[choice['pick']]}"
        print(f"{MARK[state]} | {url} | {why}")
        worst = max(worst, 0 if state in ("open", "empty") else 1)
    return worst


def tell(c):
    how = f" ({access.VIAS[c['via']]})" if c["pick"] == "open" else ""
    return f"{c['site']} | {c['pick']}: {access.PICKS[c['pick']]}{how} | {c['date']}" + (f" | {c['why']}" if c["why"] else "")


def cmd_site(a):
    book, odd = access.load(SEARCHES)
    if not a.site:
        print("\n".join(map(tell, book.values())) or "Выбора по закрытым сайтам ещё нет.")
        for line in odd:
            print("НЕ ПОНЯЛ строку, запиши выбор заново:", line)
        return 0
    site = access.site_of(a.site)
    if not site:
        raise Oops(f"«{a.site}» - не имя сайта; нужно вида jobs.example.org")
    if a.pick is None:
        choice = access.look_up(book, "https://" + site)
        print(tell(choice) if choice else f"{site} | выбора нет")
        return 0
    if a.pick not in access.PICKS:
        raise Oops("выбор бывает: " + ", ".join(f"{k} ({v})" for k, v in access.PICKS.items()))
    why = a.why.removeprefix("why=")
    if why and why not in report.WHY:
        raise Oops("why бывает: " + ", ".join(report.WHY))
    SEARCHES.mkdir(parents=True, exist_ok=True)
    with alone(SEARCHES):
        known = why or book.get(site, {}).get("why", "")
        if a.pick == "open" and known in access.NEVER:
            raise Oops(f"с причиной {known} открыть всё равно нельзя: платный доступ остаётся человеку" if known == "paid"
                       else f"с причиной {known} открыть всё равно нельзя: сайт не отвечает")
        print(tell(access.choose(SEARCHES, site, a.pick, today(), why)))


def reader(agent="all", chosen=True, again=access.FRESH):
    checker = robots.Checker(agent)
    checker.access = access.Access(SEARCHES, today(), alone)
    checker.access.allowed = chosen
    checker.access.again = again
    return checker


def cmd_read(a):
    checker = reader(a.agent, a.chosen)
    api = robots.instead(a.url)
    choice = checker.access.choice(a.url) if a.chosen else None
    if choice and choice["pick"] == "open":
        api = a.url
    state, why, text = checker.page(api, limit=3_000_000, wait=90)
    if api != a.url:
        why = f"ответ из API сайта {api}; {why}"
    if state != "open":
        choice = checker.access.choice(a.url) if state == "closed" else None
        if choice and "человек разрешил" not in why:
            how = {**access.VIAS, "wait": "если сайт поручен тебе, добавь --chosen"}.get(choice["via"])
            why += f"; выбор человека: {access.PICKS[choice['pick']]}" + (f", {how}" if choice["pick"] == "open" else "")
        print(f"{MARK[state]} | {a.url} | {why}")
        return 1
    if text.startswith("%PDF") or "\0" in text[:2000]:
        print(f"{MARK[state]} | {a.url} | это файл, а не страница: открой его встроенным чтением страниц")
        return 0
    if text.endswith(robots.CUT):
        text, why = text[:-len(robots.CUT)], why + ", прочитано только начало, 3 МБ: сузь запрос"
    rows = pages.read(text, checker.at, a.links, a.find)
    if any("…" in r for r in rows) and (text.lstrip()[:1] in ("{", "[") or re.search(r"<(rss|feed|rdf:RDF|workzag-jobs)\b", text[:1500])):
        why += ", длинные описания сокращены: целиком их покажет --find с адресом одной записи"
    portions = pages.parts(rows)
    if not portions:
        print(f"{MARK[state]} | {a.url} | {why} | " + (f"слова «{a.find}» нет" if a.find else "ссылок и текста не нашлось"))
        return 0
    if not 1 <= a.part <= len(portions):
        raise Oops(f"частей {len(portions)}, а не {a.part}")
    print(f"{MARK[state]} | {a.url} | {why} | часть {a.part} из {len(portions)}, строк всего {len(rows)}\n---")
    print(portions[a.part - 1], end="")


def check_links(places, agent="all", make=robots.Checker):
    """{адрес: (состояние, причина)}; сайты параллельно, страницы одного сайта - по очереди с паузой."""
    hosts = {}
    for place in places:
        hosts.setdefault(robots.host_of(place["url"]), []).append(place["url"])

    def one(urls):
        checker = make(agent)
        return [(url, checker.verdict(robots.instead(url), True)) for url in dict.fromkeys(urls)]

    out = {}
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for part in pool.map(one, hosts.values()):
            out.update(part)
    return out


def elsewhere(url, why):
    """Страница переехала не просто на https, www или адрес с чертой на конце."""
    there = re.findall(r"переехала на (\S+);", why)
    return bool(there) and report.norm(there[-1]) != report.norm(url)


def cmd_links(a):
    search = find_search(a.search)
    places = [p for p in report.collect(search, today())["places"] if (p.get("rank") or 3) <= a.rank and not events.applied(p["_events"])]
    result = check_links(places, a.agent)
    save(search / "links.json", {"date": today(), "links": {u: list(v) for u, v in result.items()}})
    dead = [(p, result[p["url"]]) for p in places if result[p["url"]][0] == "fail"]
    hand = [p for p in places if result[p["url"]][0] in ("closed", "empty")]
    moved = [(p, result[p["url"]]) for p in places if result[p["url"]][0] == "open" and elsewhere(p["url"], result[p["url"]][1])]
    print(f"Проверено ссылок: {len(result)}. Не открылись: {len(dead)}. Ведут на другую страницу, вакансию могли снять: "
          f"{len(moved)}. Закрыты для программ, проверить руками: {len(hand)}.")
    for place, (_, why) in dead + moved:
        print(f"№ {place['n']} {place['name']} | {place['url']} | {why}")
    for place in hand:
        print(f"Проверить руками: № {place['n']} {place['name']} | {place['url']}")


def cmd_report(a):
    search = find_search(a.search)
    made = report.build(search, today())
    for line in made["warnings"]:
        print("ВНИМАНИЕ:", line)
    print(made["counts"])
    for name, path in made["files"]:
        print(f"[{name}]({report.link_path(path)})")


def named(p):
    company = f" ({p['company']})" if p.get("company") and report.firm(p["company"]) not in report.firm(p["name"]) else ""
    return (f"№ {p['n']} " if p.get("n") else "") + f"{p['name']}{company}"


def every_place(data):
    return data["places"] + data["rejected"]


def find_place(search, data, what):
    what = what.strip().lstrip("№#").strip()
    if what.isdigit():
        hit = [p for p in data["places"] if p["n"] == int(what)]
        if not hit:
            path = search / "numbers.json"
            book = {(b["url"], b["name"]) for b in json.loads(path.read_text(encoding="utf-8-sig")) if b["n"] == int(what)}
            hit = [p for p in data["rejected"] if book & {report.place_key(p), *p.get("_keys", [])}]
    elif report.web(what):
        hit = [p for p in every_place(data) if report.norm(what) in report.addresses(p)]
        hit = [p for p in hit if p.get("n")] if len(hit) > 1 and sum(bool(p.get("n")) for p in hit) == 1 else hit
    else:
        hit = []
    if len(hit) != 1:
        raise Oops(f"по «{what}» найдено мест: {len(hit)}. Нужен номер места из документа или точный адрес из записи")
    return hit[0]


def line_of(e):
    return " | ".join(x for x in (str(e["id"]), e["date"], f"{e['event']}: {events.NAMES[e['event']]}", e.get("form", ""),
                                  e.get("text", ""), f"дальше {e['next']}" if e.get("next") else "") if x)


def same_firm(data, place):
    """Другие места той же компании, с которыми уже что-то было."""
    company = report.firm(place.get("company"))
    return [p for p in every_place(data) if company and p is not place and p["_events"]
            and report.firm(p.get("company")) == company and any(e["event"] in events.SENT for e in p["_events"])]


def cmd_event(a):
    search = find_search(a.search)
    with alone(search):
        data = report.collect(search, today())
        if not a.place:
            for p in every_place(data):
                if p["_events"]:
                    print(named(p))
                    print("\n".join("  " + line_of(e) for e in p["_events"]))
            total = events.count(p["_events"] for p in every_place(data))
            print(f"Откликов: {total['sent']}, ответили: {total['answered']}, собеседований: {total['meetings']}")
            return 0
        if a.place == "undo":
            if a.what not in {str(e["id"]) for e in data["events"]}:
                raise Oops(f"нет события {a.what}; список: finder.py event {search.name}")
            events.add(search, {"event": "undo", "undo": a.what, "date": today()})
            print(f"Событие {a.what} отменено.")
            return 0
        place = find_place(search, data, a.place)
        if not a.what:
            print(named(place), place["url"], sep=" | ")
            print("\n".join(map(line_of, place["_events"])) or "Событий по этому месту нет.")
            for p in same_firm(data, place):
                print(f"В той же компании: {named(p)} | {line_of(events.last(p['_events']))}")
            return 0
        if a.what not in events.NAMES:
            raise Oops("событие бывает: " + ", ".join(f"{k} ({v})" for k, v in events.NAMES.items()))
        given = {}
        for pair in a.pairs:
            key, eq, value = pair.partition("=")
            if not eq or key not in ("date", "form", "next", "text"):
                raise Oops(f"не понял «{pair}»; можно date=, form=, next=, text=")
            given[key] = report.ALIEN.sub("", value.strip())
        given.setdefault("date", today())
        if given.get("next") == "none":
            given["next"] = ""
        elif "next" not in given and report.is_date(given["date"]):
            given["next"] = events.default_next(a.what, given["date"], given.get("form", ""))
        for key in ("date", "next"):
            if (key == "date" or given.get(key)) and not report.is_date(given[key]):
                raise Oops(f"{key} - дата вида 2027-01-31")
        if given.get("form") and given["form"] not in events.FORMS:
            raise Oops("form бывает: " + ", ".join(events.FORMS))
        if events.private(given.get("text", "")):
            raise Oops(f"в text есть {' и '.join(events.private(given['text']))}: контакты в журнал не записываем")
        before = same_firm(data, place) if a.what in ("chosen", "sent") else []
        e = events.add(search, {"event": a.what, "url": place["url"], "name": place["name"], "company": place.get("company"),
                                "n": place.get("n"), **given})
    print(f"Записано: {named(place)}\n{line_of(e)}")
    for p in before:
        print(f"ВНИМАНИЕ, в эту компанию уже обращались: {named(p)} | {line_of(events.last(p['_events']))}")


NEXT = {"sent": "напомнить о себе", "reminded": "ответа нет и после напоминания: пора записать silent",
        "reply": "узнать, что решили", "meeting": "собеседование или узнать его итог", "chosen": "откликнуться",
        "offer": "ответить на предложение"}


def reminders(data):
    """[(дата, место, что сделать)] у всех мест с назначенным шагом."""
    out = []
    for p in data["places"]:
        e = events.last(p["_events"])
        if e and e.get("next") and e["event"] in NEXT:
            out.append((e["next"], p, NEXT[e["event"]]))
    return sorted(out, key=lambda x: x[0])


def rechecks(data, until=""):
    out = []
    for s in data["sources"]:
        every = str(s.get("every") or "")
        if re.fullmatch(r"[1-9]\d{0,2}", every) and report.is_date(s.get("date")):
            day = (datetime.date.fromisoformat(s["date"]) + datetime.timedelta(days=int(every))).isoformat()
            if day <= (until or data["date"]):
                out.append((day, s))
    return sorted(out, key=lambda x: x[0])


def cmd_due(a):
    data = report.collect(find_search(a.search), today())
    steps = reminders(data)
    soon = (datetime.date.fromisoformat(today()) + datetime.timedelta(days=7)).isoformat()
    rows = [f"ПОРА {d} | {named(p)} | {what} | {p['url']}" for d, p, what in steps if d <= today()]
    rows += [f"ПРОВЕРИТЬ СНОВА с {d} | {s['name']} | {s.get('looked', '')} | {s['url']}" for d, s in rechecks(data)]
    rows += [f"СРОК {p['deadline']} | {named(p)} | {p['url']}" for p in data["places"]
             if report.is_date(p.get("deadline")) and p["deadline"] <= soon and not events.applied(p["_events"])]
    print("\n".join(rows) or "Сегодня никто не ждёт.")
    for d, p, what in steps:
        if today() < d <= soon:
            print(f"СКОРО {d} | {named(p)} | {what}")
    for d, s in rechecks(data, soon):
        if d > today():
            print(f"СКОРО {d} | проверить снова: {s['name']}")


def page_text(checker, url):
    api = robots.instead(url)
    state, why, text = checker.page(api, limit=3_000_000, wait=60)
    if api != url:
        why = f"{why}; API сайта: {api}"
    return state, why, text[:-len(robots.CUT)] if text.endswith(robots.CUT) else text


def cmd_quote(a):
    search = find_search(a.search)
    place = find_place(search, report.collect(search, today()), a.place)
    quote = place.get("quote")
    if not quote:
        raise Oops("у этого места нет цитаты")
    checker = reader(a.agent, again=0)
    state, why, text = page_text(checker, place["url"])
    if state != "open":
        print(f"НЕ ПРОВЕРЕНО | {place['url']} | {MARK[state]}: {why}. Пусть человек откроет страницу сам и поищет: «{quote}»")
        return 1
    moved = f" Страница {why.split(';')[0]}." if elsewhere(place["url"], why) else ""
    api = robots.instead(place["url"])
    if api != place["url"]:
        moved = f" Ответ из API сайта: {api}."
    elif robots.CHOSEN in why:
        moved += " Чтобы перечитать, добавь к read --chosen."
    if pages.alive_quote(quote, text):
        print(f"ЦИТАТА НА МЕСТЕ | {place['url']} | «{quote}».{moved}")
        return 0
    print(f"ЦИТАТЫ НЕТ | {place['url']} | «{quote}».{moved} Прочитай страницу: если текст изменился, обнови запись.")
    return 1


def cmd_draft(a):
    search = find_search(a.search)
    place = find_place(search, report.collect(search, today()), a.place)
    if not place.get("n"):
        raise Oops("это место уже в списке «не подошло»")
    checker = reader(again=300)  # только что открытая для quote страница

    def fetch(url):
        state, _, text = page_text(checker, url)
        return text if state == "open" else None

    got = draft.check(search, place, a.form, None if a.offline else fetch, a.final)
    for label, key in (("ОШИБКА", "errors"), ("СОВЕТ", "advice"), ("БЕЗ ОПОРЫ (это не утверждение?)", "loose")):
        for x in got[key]:
            print(f"{label}: {x}")
    if got["fill"]:
        print("Человек впишет сам: " + ", ".join(got["fill"]))
    print(f"Ошибок: {len(got['errors'])}" if got["errors"] else "Проверка пройдена.")
    return 1 if got["errors"] else 0


def cmd_note(a):
    search = find_search(a.search)
    if a.kind not in ("company", "role", "skill"):
        raise Oops("вид карточки: company, role или skill")
    row = {"kind": a.kind, "name": a.name.strip(), "date": today()}
    for pair in a.pairs:
        key, eq, value = pair.partition("=")
        if not eq or key not in cards.NOTE:
            raise Oops(f"не понял «{pair}»; можно " + ", ".join(k + "=" for k in cards.NOTE))
        row[key] = report.ALIEN.sub("", value.strip())
    if len(row) == 3 or list(row)[3:] == ["url"]:
        raise Oops("что запомнить? Нужно хотя бы одно из: text=, level=, proof=, alias=")
    if row.get("url") and not report.web(row["url"]):
        raise Oops("url - не адрес страницы")
    if events.private(" ".join(v for k, v in row.items() if k != "url")):
        raise Oops("контакты в карточки не записываем")
    with alone(search), (search / "notes.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Записано. Попадёт в карточку после finder.py cards {search.name}")


def cmd_cards(a):
    search = find_search(a.search)
    with alone(search.parent):
        made = cards.build(search, today())
    for rel in made["broken"]:
        print(f"ВНИМАНИЕ: в {rel} испорчены метки {cards.START} … {cards.END}, карточка не тронута")
    print(f"Карточек: {made['total']}, изменено: {len(made['changed'])}. Папка для Obsidian: {made['base'].as_posix()}")


def cmd_update(a):
    code, lines = update.update(ROOT, a.yes)
    print("\n".join(lines))
    return code


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, func, *names):
        s = sub.add_parser(name)
        for n in names:
            s.add_argument(n)
        s.set_defaults(func=func)
        return s

    s = add("new", cmd_new, "title")
    s.add_argument("--quiet", action="store_true", help="тихий режим: нейтральное название документа")
    s.add_argument("--who", default="", help="условное имя, если на этом компьютере ищут несколько человек")
    s.add_argument("--role", default="", help="профессия для карточек")
    add("list", cmd_list)
    add("topic", cmd_topic, "search", "title")
    add("set", cmd_set, "search", "number").add_argument("pairs", nargs="+")
    add("answer", cmd_answer, "search", "number", "question", "text")
    add("status", cmd_status, "search")
    add("check", cmd_check, "search").add_argument("number", nargs="?")
    s = add("robots", cmd_robots)
    s.add_argument("urls", nargs="+")
    s.add_argument("--visit", action="store_true", help="ещё и открыть страницу")
    s.add_argument("--agent", choices=("claude", "openai", "all"), default="all")
    s = add("read", cmd_read, "url")
    s.add_argument("--find", default="", help="только строки с этим словом")
    s.add_argument("--links", action="store_true", help="ссылки со страницы вместо текста")
    s.add_argument("--chosen", action="store_true", help="читать закрытый сайт, который человек разрешил, а координатор поручил тебе")
    s.add_argument("--part", type=int, default=1, help="какая часть длинной страницы, с первой")
    s.add_argument("--agent", choices=("claude", "openai", "all"), default="all")
    s = add("links", cmd_links, "search")
    s.add_argument("--rank", type=int, default=3, help="1 - только первоочередные, 3 - все")
    s.add_argument("--agent", choices=("claude", "openai", "all"), default="all")
    add("report", cmd_report, "search")
    s = add("event", cmd_event, "search")
    s.add_argument("place", nargs="?")
    s.add_argument("what", nargs="?")
    s.add_argument("pairs", nargs="*")
    add("due", cmd_due, "search")
    add("quote", cmd_quote, "search", "place").add_argument("--agent", choices=("claude", "openai", "all"), default="all")
    s = add("draft", cmd_draft, "search", "place")
    s.add_argument("--form", choices=events.FORMS, default="letter")
    s.add_argument("--final", action="store_true", help="все места для вставки уже должны быть заполнены")
    s.add_argument("--offline", action="store_true", help="не открывать страницу ради дополнительных цитат")
    add("note", cmd_note, "search", "kind", "name").add_argument("pairs", nargs="+")
    add("cards", cmd_cards, "search")
    add("update", cmd_update).add_argument("--yes", action="store_true", help="человек согласился на новые права")
    s = add("site", cmd_site)
    s.add_argument("site", nargs="?")
    s.add_argument("pick", nargs="?")
    s.add_argument("why", nargs="?", default="")
    a = p.parse_args(argv)
    try:
        return a.func(a) or 0
    except (Oops, report.Broken, OSError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
