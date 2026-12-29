"""Обновление репозитория: если новая версия даёт агентам больше прав, сначала показывает какие."""
import json
import os
import re
import subprocess


def git(root, *args):
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return done.returncode, done.stdout if not done.returncode else (done.stderr or done.stdout).strip()


def powers(show):
    """{право: как это сказать человеку}. show(путь) отдаёт текст файла версии."""
    def data(path):
        try:
            got = json.loads(show(path) or "{}")
            return got if isinstance(got, dict) else {}
        except ValueError:
            return {}

    out = {}
    settings = data(".claude/settings.json")
    rights = settings.get("permissions") or {}
    for x in rights.get("allow") or []:
        out[f"allow {x}"] = f"агенту разрешено без вопроса: {x}"
    for x in rights.get("deny") or []:
        out[f"deny {x}"] = f"снят запрет: {x}"
    for key, value in {**{k: v for k, v in rights.items() if k not in ("allow", "deny")},
                       **{k: v for k, v in settings.items() if k != "permissions"}}.items():
        out[f"set {key} {json.dumps(value, sort_keys=True)}"] = f"новая настройка агента: {key}"
    rules = data("sources/rules.json")
    for row in rules.get("open") or []:
        out[f"open {row.get('site')}"] = f"программе открыт адрес: {row.get('site')}"
    for row in rules.get("closed") or []:
        out[f"closed {row.get('site')}"] = f"снято ограничение сайта: {row.get('site')}"
    for name in re.findall(r'add\("([a-z]+)"', show("tools/finder.py")):
        out[f"cmd {name}"] = f"новая команда программы: {name}"
    for name, value in re.findall(r"(?m)^(MOST|PAUSE) = ([\d.]+)", show("tools/access.py")):
        out[f"{name} {value}"] = f"изменён предел чтения закрытых сайтов: {name} = {value}"
    return out


def wider(old, new):
    lost = [text for key, text in old.items() if key.startswith(("deny ", "closed ")) and key not in new]
    # новые команды - для сведения; сами по себе обновление не держат
    got = [text for key, text in new.items() if key not in old and not key.startswith(("deny ", "closed ", "cmd "))]
    return got + lost


def update(root, accept=False):
    """(код, [строки])."""
    if not (root / ".git").exists():
        return 0, ["Папка скачана архивом, обновлять нечем. Работай с тем, что есть."]
    code, text = git(root, "fetch", "--quiet")
    if code:
        return 0, [f"Обновление не проверено, работай с тем, что есть: {text[:200]}"]
    code, news = git(root, "log", "--format=- %s", "HEAD..@{u}")
    if code:
        return 0, ["У этой ветки нет источника обновлений. Работай с тем, что есть."]
    if not news.strip():
        return 0, ["Обновлений нет."]

    def at(rev):
        def show(path):
            bad, body = git(root, "show", f"{rev}:{path}")
            return "" if bad else body
        return powers(show)

    old, new = at("HEAD"), at("@{u}")
    more = wider(old, new)
    commands = [text for key, text in new.items() if key.startswith("cmd ") and key not in old]
    if more and not accept:
        return 1, ["НОВЫЕ ПРАВА. Не обновлено. Скажи человеку и спроси, принимать ли:", *("- " + x for x in more + commands),
                   "Что в обновлении:", *news.splitlines()[:10], "Принять: finder.py update --yes"]
    code, text = git(root, "merge", "--ff-only", "--quiet", "@{u}")
    if code:
        return 0, [f"Обновить не вышло, работай с тем, что есть: {text[:200]}"]
    return 0, ["Обновлено. Перечитай START.md.", *news.splitlines()[:10], *("- " + x for x in commands)]
