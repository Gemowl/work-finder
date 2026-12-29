"""Карточки компаний, профессий, навыков и мест в формате Obsidian.

Папка карточек лежит в searches/ и собирает все поиски одного человека. Программа меняет в карточке только свои свойства
и текст между двумя метками. Всё, что дописано снаружи меток и в чужих свойствах, остаётся.
"""
import collections
import json
import re
from pathlib import Path

import events
import pages
import report
import robots

START, END = "%% finder %%", "%% /finder %%"
MINE = "## Мои заметки"
FOLDERS = {"company": "Компании", "role": "Профессии", "skill": "Навыки", "place": "Места"}
TAGS = {"company": "компания", "role": "профессия", "skill": "навык", "place": "место"}
NOTE = ("text", "url", "level", "proof", "alias")
OWN = ("tags", "обновлено", "мест", "шаг", "уровень", "компания", "ссылка", "поиск")
HAVE = {"yes": "есть", "part": "частично", "unknown": "неизвестно", "no": "нет"}
FIT = {"yes": "подходит", "maybe": "при условии", "no": "не подошло"}
STATES = {"planned": "в очереди", "running": "идёт", "done": "закончена", "stopped": "остановлена"}


def vault(search):
    who = report.load_topics(search).get("who")
    return Path(search).parent / (f"cards-{who}" if who else "cards")


def key_of(kind, name):
    return report.firm(name) if kind == "company" else " ".join(re.findall(r"[\w+#.]+", pages.plain(name))).strip(". ") or pages.plain(name)


def safe(name, size=80):
    text = re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f%]+', " ", str(name))
    text = re.sub(r"\s+", " ", text).strip(" .")[:size].strip(" .") or "без названия"
    return text + "_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", text) else text


def flat(text):
    """Чужой текст в одну строку, без меток программы и чужих ссылок Obsidian."""
    return re.sub(r"\s+", " ", str(text or "")).replace("%%", "% %").replace("[[", "[ [").strip()


def web(text, url):
    text = flat(text).replace("[", "(").replace("]", ")")
    return f"[{text}]({url.replace(' ', '%20').replace('(', '%28').replace(')', '%29')})" if report.web(url) else text


def bullets(rows):
    return [r if re.match(r"\s*(?:[-*]|\d+[.)])\s", r) else f"- {r.strip()}" for r in (x.replace(START, "").replace(END, "") for x in rows)]


def step(e):
    return flat(f"{e['date']}: {events.NAMES[e['event']]}" + (f" — {e['text']}" if e.get("text") else "")
                + (f" (дальше {e['next']})" if e.get("next") else ""))


# ---------- запись одной карточки ----------

def split_head(text):
    """([куски шапки как [(ключ, строки)]], остальное) или None."""
    m = re.match(r"---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", text, re.S)
    if not m:
        return None, text
    chunks = []
    for line in m[1].splitlines():
        k = re.match(r"""["']?([^\s:"'#-][^:"']*)["']?\s*:""", line)
        if k or not chunks:
            chunks.append((k[1].strip() if k else "", [line]))
        else:
            chunks[-1][1].append(line)
    return chunks, text[m.end():]


def values(lines):
    """Список значений свойства из шапки."""
    first = lines[0].split(":", 1)[1].strip()
    if first.startswith("["):
        try:
            return [str(x) for x in json.loads(first)]
        except ValueError:
            items = first.strip("[]").split(",")
    else:
        items = [first] if first else [re.sub(r"^\s*-\s*", "", x) for x in lines[1:] if x.strip().startswith("-")]
    return [x.strip().strip("\"'") for x in items if x.strip().strip("\"'")]


def prop(key, value):
    return f"{key}: {value if isinstance(value, int) or report.is_date(value) else json.dumps(value, ensure_ascii=False)}"


def put(path, title, props, aliases, body):
    """Записать карточку. True - изменилась; None - метки испорчены, файл не тронут."""
    block = f"{START}\n{body.strip()}\n{END}"
    old = report.text_of(path) if path.is_file() else ""
    head, rest = split_head(old)
    if old:
        if rest.count(START) > 1 or rest.count(END) > 1 or rest.count(START) != rest.count(END) or rest.find(END) < rest.find(START):
            return None
        if START in rest:
            rest = rest[:rest.index(START)] + block + rest[rest.index(END) + len(END):]
        else:
            rest = f"{block}\n\n{rest}"  # карточку человек завёл сам: его текст остаётся ниже
    else:
        rest = f"\n{block}\n\n{MINE}\n\n"
    head = head or []
    have = dict(head)
    mine = {k: v for k, v in props.items() if v not in (None, "", [])}
    mine["tags"] = list(dict.fromkeys([*mine.get("tags", []), *(values(have["tags"]) if "tags" in have else [])]))
    names = [*(values(have["aliases"]) if "aliases" in have else []), *aliases, flat(title)]
    names = [a for a in dict.fromkeys(names) if a and a != path.stem]
    top = [prop("tags", mine.pop("tags", []))]
    top.append(prop("aliases", names))
    top += [prop(k, v) for k, v in mine.items()]
    top += ["\n".join(lines) for k, lines in head if k not in OWN and k != "aliases"]
    new = "---\n" + "\n".join(top) + "\n---\n" + rest
    if new == old:
        return False
    if old:  # поменялась только дата обновления - не трогаем
        strip = lambda t: re.sub(r"(?m)^обновлено: .*\n", "", t, count=1)  # noqa: E731
        if strip(new) == strip(old):
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    report.replace(path, new)
    return True


# ---------- что собрать ----------

class Shelf:
    """Карточки одной сборки. Другое написание из aliases ведёт в ту же карточку."""

    def __init__(self, base):
        self.keys, self.items, self.taken, self.saved = {}, {}, set(), {}
        for kind, folder in FOLDERS.items():
            for path in sorted((base / folder).glob("*.md")):
                self.saved[(kind, path.stem.casefold())] = path.stem
                if kind == "place":
                    continue
                head, _ = split_head(report.text_of(path))
                for k, lines in head or []:
                    if k == "aliases":
                        for a in [path.stem, *values(lines)]:
                            self.keys.setdefault((kind, key_of(kind, a)), path.stem)

    def alias(self, kind, name, other):
        item = self.get(kind, name)
        if key_of(kind, other):
            self.keys[(kind, key_of(kind, other))] = item["stem"]
            self.keys[(kind, key_of(kind, name))] = item["stem"]
            item["alias"].append(flat(other))

    def find(self, kind, name):
        key = key_of(kind, name)
        return self.items.get((kind, self.keys.get((kind, key), key)))

    def get(self, kind, name, ident=None):
        name = flat(name)
        key = ident or key_of(kind, name)
        key = self.keys.get((kind, key), key)
        if (kind, key) in self.items:
            return self.items[(kind, key)]
        guess = self.keys.get((kind, key_of(kind, name)), safe(name)) if not ident else safe(name)
        stem, n = self.saved.get((kind, guess.casefold()), guess), 2
        while (kind, stem.casefold()) in self.taken:
            stem, n = f"{safe(name, 70)} {n}", n + 1
        self.taken.add((kind, stem.casefold()))
        self.items[(kind, key)] = {"kind": kind, "stem": stem, "name": name, "places": [], "notes": [], "alias": [], "facts": []}
        return self.items[(kind, key)]

    def each(self, kind):
        return [i for (k, _), i in self.items.items() if k == kind]


def to(item):
    label = re.sub(r"[\[\]|]", " ", item["name"]).strip() or item["stem"]
    target = f"{FOLDERS[item['kind']]}/{item['stem']}"
    return f"[[{target}|{label}]]"


def row(p):
    r = p["r"]
    fit = FIT.get(r.get("fit"), "")
    now = events.last(p["r"]["_events"])
    if r.get("fit") == "no":
        ended = now and now["event"] in ("declined", "gone")  # причину назовёт само событие
        fit += "" if ended else ": " + flat("срок прошёл" if r.get("late") else r.get("why"))
    head = to(p["card"]) if p["card"] else web(p["r"]["name"], p["r"]["url"])
    if p["scam"]:
        return f"- {flat(report.defang(p['r']['name']))} — {report.defang(fit)} (признаки обмана)"
    firm = f", {to(p['firm'])}" if p["firm"] and not p.get("_inf") else ""
    return "- " + f"{head}{firm} — " + "; ".join(x for x in (flat(report.unpaid(p["r"].get("pay"), "оплата")), fit, step(now) if now else "") if x)


def firm_row(p):
    return row({**p, "_inf": True})


def notes(item):
    return [f"- {n.get('date', '')}: {flat(n['text'])}" + (f" ({web(robots.host_of(n['url']), n['url'])})" if report.web(n.get("url")) else "")
            for n in item["notes"] if n.get("text")]


def latest(item, key):
    return next((n[key] for n in reversed(item["notes"]) if n.get(key)), "")


def section(title, rows, empty=""):
    rows = list(rows)
    return [f"## {title}", "", *(rows or [empty]), ""] if rows or empty else []


def gather(search, today):
    who = report.load_topics(search).get("who")
    out = []
    for path in sorted(Path(search).parent.glob("*/topics.json"), key=lambda p: p.parent.name):
        try:
            meta = report.load_topics(path.parent)
            if meta.get("who") == who:
                out.append((path.parent, meta, report.collect(path.parent, today)))
        except (report.Broken, KeyError, TypeError):
            if path.parent == Path(search):
                raise
    return out


def counted(things):
    """[(карточка, сколько раз)] по убыванию."""
    box = {}
    for t in things:
        if t:
            box.setdefault(id(t), [t, 0])[1] += 1
    return sorted(map(tuple, box.values()), key=lambda x: (-x[1], x[0]["stem"].casefold()))


def have_of(skill, places):
    marks = [p["marks"][id(skill)] for p in places if p["marks"].get(id(skill), "unknown") != "unknown"]
    return collections.Counter(marks).most_common(1)[0][0] if marks else ""


def build(search, today):
    search = Path(search)
    base = vault(search)
    shelf = Shelf(base)
    every = gather(search, today)

    told = []
    for folder, _, _ in every:
        told += [n for n in report.rows(folder, "notes")[0] if n.get("kind") in ("company", "role", "skill") and n.get("name")]
    told.sort(key=lambda n: n.get("date") or "")
    for n in told:
        if n.get("alias"):
            shelf.alias(n["kind"], n["name"], n["alias"])
    for n in told:
        shelf.get(n["kind"], n["name"])["notes"].append(n)

    # Карточка навыка появляется из skills. Требование вроде «Стаж 3 года» остаётся строкой в карточке места,
    # кроме случаев, когда такой навык уже назван или у места списка skills нет.
    listed = {key_of("skill", s) for _, _, data in every for r in data["places"] + data["rejected"] if not report.scam(r)
              for s in r.get("skills") or []}
    noted = set()  # не shelf.find целиком: иначе итог зависел бы от порядка мест
    for n in told:
        if n["kind"] == "skill":
            noted.add(id(shelf.get("skill", n["name"])))

    def is_skill(r, need):
        return not r.get("skills") or key_of("skill", need) in listed or id(shelf.find("skill", need)) in noted

    runs = []
    for folder, meta, data in every:
        main = shelf.get("role", meta.get("role") or meta["title"])
        here = []
        for r in data["places"] + data["rejected"]:
            bad = report.scam(r)
            company = r.get("company") or (r["name"] if r.get("kind") == "employer" else "")
            p = {"r": r, "scam": bad, "card": None, "firm": None, "marks": {}, "skills": [], "needs": {}, "role": None, "run": folder.name}
            here.append(p)
            if company and not bad:
                p["firm"] = shelf.get("company", company)
            if not bad:
                p["role"] = shelf.get("role", r["role"]) if r.get("role") else main
            if r.get("n"):
                p["card"] = shelf.get("place", f"{folder.name[:10]} {r['n']} {safe(r['name'], 60)}", ident=f"{folder.name}#{r['n']}")
                p["card"]["name"] = f"№ {r['n']}. {flat(r['name'])}"
                p["card"]["p"] = p
            if not bad:
                needs = r.get("needs") or {}
                p["needs"] = {n: v for n, v in needs.items() if v in HAVE and not is_skill(r, n)}
                for s in [*(r.get("skills") or []), *(n for n in needs if n not in p["needs"])]:
                    item = shelf.get("skill", s)
                    if not any(item is x for x in p["skills"]):
                        p["skills"].append(item)
                        item["places"].append(p)
                    if s in needs and needs[s] in HAVE:
                        p["marks"][id(item)] = needs[s]
                p["role"]["places"].append(p)
            if p["firm"]:
                p["firm"]["places"].append(p)
        for f in data["facts"]:
            item = shelf.get("company", f["company"]) if f.get("company") else None
            if item:
                item["facts"].append(f"- {flat(f['text'])} ({web(f.get('source') or robots.host_of(f['url']), f['url'])}, {f.get('checked', '')})")
        runs.append((folder, meta, data, main, here))

    changed, broken, total = [], [], 0

    def write(rel, title, props, aliases, lines):
        nonlocal total
        path = base / rel
        done = put(path, title, {**props, "обновлено": today}, aliases, "\n".join(lines))
        total += 1
        if done is None:
            broken.append(rel)
        elif done:
            changed.append(rel)

    def card(item, props, lines):
        write(f"{FOLDERS[item['kind']]}/{item['stem']}.md", item["name"], {"tags": [TAGS[item["kind"]]], **props}, item["alias"], lines)

    for item in shelf.each("place"):
        p, r = item["p"], item["p"]["r"]
        now = events.last(r["_events"])
        links = [f"Компания: {to(p['firm'])}" if p["firm"] else "", f"Профессия: {to(p['role'])}" if p["role"] else "",
                 f"Поиск: [[{p['run']}]]"]
        needs = [f"- {HAVE[p['marks'][id(s)]] if id(s) in p['marks'] else 'просят'}: {to(s)}" for s in p["skills"]]
        about = [f"- {label}: {flat(r[k])}" for k, label in (("place", "Где"), ("pay", "Оплата"), ("deadline", "Срок"), ("fits", "Почему подходит"),
                                                              ("terms", "При условии"), ("contact", "Как откликнуться")) if r.get(k)]
        card(item, {"компания": to(p["firm"]) if p["firm"] else "", "ссылка": r["url"], "шаг": events.NAMES[now["event"]] if now else FIT.get(r.get("fit"), ""),
                    "поиск": f"[[{p['run']}]]"},
             [web(r["name"], r["url"]), "", " · ".join(x for x in links if x), "", flat(r.get("what")), "",
              *about, f"- Цитата: «{flat(r.get('quote'))}», проверено {r.get('checked', '')}", "",
              *section("Требования", [f"- {HAVE[v]}: {flat(n)}" for n, v in p["needs"].items()]), *section("Навыки", needs), *section("Что было", ["- " + step(e) for e in r["_events"]])])

    for item in shelf.each("company"):
        ps = item["places"]
        past = [f"- {step(e)} — {to(p['card']) if p['card'] else flat(p['r']['name'])}" for p in ps for e in p["r"]["_events"]]
        card(item, {"мест": len(ps)},
             [*section("Что известно", item["facts"] + notes(item)), *section("Места", map(firm_row, ps)),
              *section("Что было", sorted(past)),
              *section("Какие навыки просит", [f"- {to(s)}" for s, _ in counted(s for p in ps for s in p["skills"])]),
              *section("Профессии", [f"- {to(s)}" for s, _ in counted(p["role"] for p in ps)])] or ["Пока пусто."])

    for item in shelf.each("role"):
        ps = item["places"]
        skills = counted(s for p in ps for s in p["skills"])
        names = list(dict.fromkeys(flat(p["r"]["name"]) for p in ps if p["r"].get("kind") == "job"))[:12]
        lack = [f"- {to(s)}: {HAVE[have_of(s, ps)]} (в {n})" for s, n in skills if have_of(s, ps) in ("no", "part")]
        other = collections.Counter((flat(n), v) for p in ps for n, v in p["needs"].items() if v in ("no", "part"))
        lack += [f"- {n}: {HAVE[v]} (в {count})" for (n, v), count in other.most_common(15)]
        card(item, {"мест": len(ps)},
             [*section("Как называют в объявлениях", [f"- {n}" for n in names]), *section("Что известно", notes(item)),
              *section("Что просят", [f"- {to(s)} — мест: {n}" for s, n in skills[:30]]), *section("Чего не хватает", lack),
              *section("Компании", [f"- {to(c)}" for c, _ in counted(p["firm"] for p in ps)]),
              *section("Места", [row(p) for p in ps if p["card"]])] or ["Пока пусто."])

    for item in shelf.each("skill"):
        ps = item["places"]
        level, proof = latest(item, "level"), latest(item, "proof")
        mark = have_of(item, ps)
        mine = [f"- Уровень со слов человека: {flat(level)}" if level else "", f"- Чем подтверждён: {flat(proof)}" if proof else "",
                f"- По оценке мест: {HAVE[mark]}" if mark else "", f"- Просили в местах: {len(ps)}"]
        card(item, {"мест": len(ps), "уровень": flat(level) or HAVE.get(mark, "")},
             [x for x in mine if x] + ["", *section("Заметки", notes(item)), *section("Где просили", map(row, ps))])

    about, course, refused = [], [], []
    for folder, meta, data, main, here in runs:
        words = bullets(report.said(folder, "слова человека", "ответы"))
        wish = bullets(report.said(folder, "что ищем"))
        stop = bullets(report.said(folder, "не предлагать"))
        style = bullets(report.said(folder, "как обо мне"))
        for t in data["topics"]:
            d = folder / "topics" / t["dir"]
            asked = {q.get("id"): q.get("q") for q in report.rows(d, "questions")[0]}
            words += [f"- {a.get('date', '')}. {flat(asked.get(a.get('id'), ''))} — {flat(a.get('answer'))}" for a in report.rows(d, "answers")[0]]
        about += [f"## {flat(meta['title'])} ({meta.get('created', '')})", "", *words, *(["", "### Что ищем", "", *wish] if wish else []),
                  *(["", "### Не предлагать", "", *stop] if stop else []), *(["", "### Как обо мне писать", "", *style] if style else []), ""]
        total_ = events.count(r["_events"] for r in data["places"] + data["rejected"])
        no = [row(p) for p in here if p["r"].get("fit") == "no"]
        refused += no
        timeline = sorted(f"- {step(e)} — {to(p['card']) if p['card'] else flat(p['r']['name'])}" for p in here for e in p["r"]["_events"])
        sums = f"Мест: {len(data['places'])}, не подошло: {len(data['rejected'])}, откликов: {total_['sent']}, ответов: {total_['answered']}."
        course.append(f"- [[{folder.name}|{safe(meta['title'])}]] ({to(main)}). {sums}")
        write(f"Поиски/{folder.name}.md", folder.name, {"tags": ["поиск"], "мест": len(data["places"])}, [],
              [f"# {flat(meta['title'])}", "", f"{to(main)}. {sums}", "",
               *section("Темы", [f"- {t['id']}. {flat(t['name'])} — {STATES.get(t['state'], t['state'])}" for t in data["topics"]]),
               *section("Найдено", [row(p) for p in here if p["card"]]), *section("Ход откликов", timeline),
               *section("Не подошло и почему", no), *section("Выводы", report.text_of(folder / "summary.md").replace("%%", "% %").splitlines())])
    mine = [f"- {to(s)}: {flat(latest(s, 'level'))}" for s in shelf.each("skill") if latest(s, "level")]
    write("Обо мне.md", "Обо мне", {"tags": ["о-человеке"]}, [], [*section("Навыки", mine), *about])
    write("Ход поиска.md", "Ход поиска", {"tags": ["ход-поиска"]}, [],
          ["[[Обо мне]]", "", *section("Поиски", course), *section("Профессии", [f"- {to(i)}" for i in shelf.each("role")]),
           *section("Что не подошло и почему", refused)])
    return {"base": base, "total": total, "changed": changed, "broken": broken}
