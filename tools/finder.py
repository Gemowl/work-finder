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
  finder.py read <адрес> [--find <слово>] [--links] [--part 2]   спросить разрешение и прочитать
  finder.py links <поиск> [--rank 1]             открываются ли ссылки мест
  finder.py report <поиск>                       собрать один документ: docx, html и md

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
import pages  # noqa: E402
import report  # noqa: E402
import robots  # noqa: E402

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


@contextlib.contextmanager
def alone(search):
    """Темы правит одна команда за раз: агент запускает их пачкой. Замок упавшей команды через десять секунд не в счёт."""
    lock = search / "topics.lock"
    for _ in range(100):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except (FileExistsError, PermissionError):
            time.sleep(0.1)
    try:
        yield
    finally:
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
    save(folder / "topics.json", {"title": a.title, "created": today(), "topics": []})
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
    print(f"Ошибок: {count}" if count else "Записи в порядке.")
    return 1 if count else 0


def cmd_robots(a):
    checker = robots.Checker(a.agent)
    worst = 0
    for url in a.urls:
        state, why = checker.verdict(url, a.visit)
        print(f"{MARK[state]} | {url} | {why}")
        worst = max(worst, 0 if state in ("open", "empty") else 1)
    return worst


def cmd_read(a):
    checker = robots.Checker(a.agent)
    state, why, text = checker.page(a.url, limit=3_000_000, wait=90)
    if state != "open":
        print(f"{MARK[state]} | {a.url} | {why}")
        return 1
    if text.startswith("%PDF") or "\0" in text[:2000]:
        print(f"{MARK[state]} | {a.url} | это файл, а не страница: открой его встроенным чтением страниц")
        return 0
    if text.endswith(robots.CUT):
        text, why = text[:-len(robots.CUT)], why + ", прочитано только начало, 3 МБ: сузь запрос"
    rows = pages.read(text, checker.at, a.links, a.find)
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
        return [(url, checker.verdict(url, True)) for url in dict.fromkeys(urls)]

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
    places = [p for p in report.collect(search)["places"] if (p.get("rank") or 3) <= a.rank]
    result = check_links(places, a.agent)
    save(search / "links.json", {"date": today(), "links": {u: list(v) for u, v in result.items()}})
    dead = [(p, result[p["url"]]) for p in places if result[p["url"]][0] == "fail"]
    hand = [p for p in places if result[p["url"]][0] in ("closed", "empty")]
    moved = [(p, result[p["url"]]) for p in places if result[p["url"]][0] == "open" and elsewhere(p["url"], result[p["url"]][1])]
    print(f"Проверено ссылок: {len(result)}. Не открылись: {len(dead)}. Ведут на другую страницу, вакансию могли снять: "
          f"{len(moved)}. Закрыты для программ, проверить руками: {len(hand)}.")
    for place, (_, why) in dead + moved:
        print(f"№ {place['n']} {place['name']} | {place['url']} | {why}")


def cmd_report(a):
    search = find_search(a.search)
    made = report.build(search, today())
    for line in made["warnings"]:
        print("ВНИМАНИЕ:", line)
    print(made["counts"])
    for name, path in made["files"]:
        print(f"[{name}]({report.link_path(path)})")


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

    add("new", cmd_new, "title")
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
    s.add_argument("--part", type=int, default=1, help="какая часть длинной страницы, с первой")
    s.add_argument("--agent", choices=("claude", "openai", "all"), default="all")
    s = add("links", cmd_links, "search")
    s.add_argument("--rank", type=int, default=3, help="1 - только первоочередные, 3 - все")
    s.add_argument("--agent", choices=("claude", "openai", "all"), default="all")
    add("report", cmd_report, "search")
    a = p.parse_args(argv)
    try:
        return a.func(a) or 0
    except (Oops, report.Broken, OSError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
