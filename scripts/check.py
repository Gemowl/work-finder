#!/usr/bin/env python3
"""Проверка репозитория: личное и ключи, ссылки между файлами, команды в инструкциях, список сайтов, тесты.

  check.py                 всё, кроме сети, несколько секунд
  check.py --deny ФАЙЛ     ещё и свои запретные слова (имена, клиенты), по слову на строку; сам файл в репозиторий не класть
  check.py --sites         вместо этого открыть «Открыто» из sources/*.md и назвать сайты, где ответ изменился; минута-две
"""
import argparse
import concurrent.futures
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import events  # noqa: E402
import robots  # noqa: E402

RULES = {
    "домашняя папка": r"/home/[a-z][\w-]*|/Users/[a-z][\w-]*|C:\\Users\\\w+",
    "ключ": r"sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|\b\d{8,10}:[A-Za-z0-9_-]{35}\b|-----BEGIN [A-Z ]*PRIVATE KEY",
    "идентификатор": r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    "почта": r"\b[\w.+-]+@(?!example\.)[\w-]+\.(?:com|ru|dev|org|net|io|ge)\b",
    "webhook": r"https?://\S*(?:webhook|hooks)/\S+",
}
PUBLIC_IDS = "data.europa.eu/esco/occupation/"
WORDS = {"ru.md": "тестировщик", "ge.md": "tester", "eu.md": "tester", "world.md": "tester"}


def files():
    out = subprocess.run(["git", "-C", str(ROOT), "-c", "core.quotepath=false", "ls-files", "-co", "--exclude-standard"],
                         capture_output=True, text=True, encoding="utf-8")
    names = out.stdout.splitlines() if out.returncode == 0 else [
        p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if not {".git", "searches"} & set(p.parts)]
    return [ROOT / n for n in names if (ROOT / n).is_file()]


def private(name, text, deny):
    bad = []
    for what, rx in RULES.items():
        for m in re.finditer(rx, text):
            if what == "идентификатор" and text[:m.start()].endswith(PUBLIC_IDS):
                continue
            bad.append(f"{name}: {what}: {m[0][:12]}…")
    bad += [f"{name}: телефон: {x[:6]}…" for x in events.phones(text)]
    if re.search(r"(?m)^%% finder %%", text) or re.search(r"(^|/)(\.obsidian/|events\.jsonl$|closed-sites\.md$)", name):
        bad.append(f"{name}: личная карточка или запись поиска попала в репозиторий")
    return bad + [f"{name}: запретное слово номер {n}" for n, word in enumerate(deny, 1)
                  if re.search(rf"(?<!\w){re.escape(word)}", text, re.I)]


def references(path, text, commands):
    """Ссылки на файлы репозитория и команды finder.py, которых нет."""
    bad, name = [], path.relative_to(ROOT).as_posix()
    plain = re.sub(r"(?s)```.*?```", "", text)
    for link in re.findall(r"\]\((?!https?:|#|<)([^)\s]+)\)", re.sub(r"`[^`\n]*`", "", plain)):
        if not (path.parent / link.split("#")[0]).exists():
            bad.append(f"{name}: ссылка в никуда {link}")
    for ref in re.findall(r"`((?:sources|professions|examples|templates|tools|scripts|tests)/[\w./-]*|[A-Z]+\.md)`", plain):
        if not (ROOT / ref).exists():
            bad.append(f"{name}: нет файла {ref}")
    for command in re.findall(r"finder\.py ([a-z]+)\b", text):
        if command not in commands:
            bad.append(f"{name}: у finder.py нет команды {command}")
    return bad


def site_rules():
    data = json.loads((ROOT / "sources" / "rules.json").read_text(encoding="utf-8"))
    return [f"sources/rules.json: {state}, {row.get('site')}: нужны site, why, source, checked"
            for state in ("open", "closed") for row in data[state]
            if not all(row.get(k) for k in ("site", "why", "source", "checked"))] + [
        f"sources/rules.json: limits, {row.get('site')}: нужны site, daily (число), why, source, checked"
        for row in data.get("limits", []) if not all(row.get(k) for k in ("site", "why", "source", "checked"))
        or not isinstance(row.get("daily"), int) or row["daily"] < 1] + [
        f"sources/rules.json: credit, {row.get('site')}: нужны site и name" for row in data.get("credit", [])
        if not (row.get("site") and row.get("name"))]


def open_links():
    """[(файл, адрес)] из разделов sources/*.md, кроме «Закрыто»."""
    out = []
    for name, word in WORDS.items():
        text = re.split(r"(?m)^## Закрыто", (ROOT / "sources" / name).read_text(encoding="utf-8"))[0]
        links = re.findall(r"`(https?://[^`]+)`", text) + re.findall(r"\]\((https?://[^)]+)\)", text)
        out += [(name, u.replace("{слово}", word)) for u in dict.fromkeys(links)
                if not re.search("[<…]", u) and not robots.entry(u, ("limits",))[0]]  # редкие обращения бережём для поиска
    return out


def sites():
    hosts = {}
    for name, url in open_links():
        hosts.setdefault(robots.host_of(url), []).append((name, url))

    def one(rows):
        checker = robots.Checker("all")
        return [(name, url, *checker.page(url, limit=3_000_000, wait=60)[:2]) for name, url in rows]
    bad = total = 0
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for rows in pool.map(one, hosts.values()):
            for name, url, state, why in rows:
                total += 1
                if state != "open":
                    bad += 1
                    print(f"{name} | {state} | {url} | {why}")
    print(f"Проверено адресов: {total}, изменилось: {bad}")
    return bad


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--deny", type=Path)
    p.add_argument("--sites", action="store_true")
    a = p.parse_args()
    if a.sites:
        return 1 if sites() else 0
    deny = [w.strip() for w in a.deny.read_text(encoding="utf-8").splitlines() if w.strip()] if a.deny else []
    commands = set(re.findall(r'add\("([a-z]+)"', (ROOT / "tools" / "finder.py").read_text(encoding="utf-8")))
    bad, names = site_rules(), files()
    for path in names:
        name = path.relative_to(ROOT).as_posix()
        if name.startswith("searches/"):
            bad.append(f"{name}: чей-то поиск попал в репозиторий")
        if path.suffix == ".png":
            continue
        if ".obsidian" in path.parts:
            bad.append(f"{name}: хранилище Obsidian попало в репозиторий")
            continue
        text = path.read_text(encoding="utf-8")
        if name != "scripts/check.py":
            bad += private(name, text, deny)
        if path.suffix == ".md":
            bad += references(path, text, commands)
    tests = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    ran = re.search(r"Ran (\d+) tests", tests.stderr)
    if tests.returncode or not ran:
        bad.append("тесты:\n" + tests.stderr[-1500:])
    print("\n".join(bad) if bad else f"OK: файлов {len(names)}, тестов {ran[1]}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
