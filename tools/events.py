"""Журнал событий поиска: events.jsonl, одна строка - одно событие. Строки только дописываются.

Из журнала видно, на каком шаге каждое место, кому пора напомнить и сколько было ответов.
"""
import datetime
import json
import re
from pathlib import Path

FILE = "events.jsonl"
NAMES = {
    "chosen": "выбрано", "declined": "вы отказались", "sent": "отклик отправлен", "reminded": "напомнили о себе",
    "reply": "ответили", "meeting": "собеседование", "offer": "предложение работы", "refused": "отказали",
    "silent": "не ответили", "gone": "вакансию сняли",
}
SENT = ("sent", "reminded", "reply", "meeting", "offer", "refused", "silent")
ANSWERS = ("reply", "meeting", "offer", "refused")
FORMS = ("letter", "message", "form", "call", "visit")
WAIT = {"sent": 5, "reminded": 5, "reply": 5, "meeting": 5}  # рабочих дней до напоминания, если срок не назван


# Телефон: с плюсом и кодом страны либо российский, с восьмёрки и группами цифр 3-3-2-2. Даты, суммы и номера заказов не подходят.
PHONE = re.compile(r"(?<![\w+/=.%])(?:\+\d{1,3}[ .-]?\(?\d{2,4}\)?(?:[ .-]?\d{2,4}){2,4}|\+\d{10,14}"
                   r"|8[ -]?\(?[3-9]\d{2}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}|\([3-9]\d{2}\)[ -]?\d{3}-?\d{2}-?\d{2})(?![\w/])")
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-zA-Z]{2,}")


def phones(text):
    return [m[0] for m in PHONE.finditer(text)
            if 10 <= sum(c.isdigit() for c in m[0]) <= 15 and not re.search(r"\d{4}-\d{2}-\d{2}", m[0])]


def private(text):
    """Что из контактов нашлось в тексте."""
    return (["телефон"] if phones(text) else []) + (["почта"] if MAIL.search(text) else [])


def later(day, days):
    """Через столько рабочих дней, без суббот и воскресений."""
    d = datetime.date.fromisoformat(day)
    while days > 0:
        d += datetime.timedelta(days=1)
        days -= d.weekday() < 5
    return d.isoformat()


def default_next(event, day, form=""):
    if event not in WAIT:
        return ""
    return later(day, 3 if event == "sent" and form == "call" else WAIT[event])


def valid(day):
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(day))) and bool(datetime.date.fromisoformat(day))
    except ValueError:
        return False


def sound(e):
    """Событие читается: известное название, дата, адрес места и срок, если он назван."""
    return (isinstance(e.get("event"), str) and e["event"] in NAMES and valid(e.get("date")) and isinstance(e.get("url"), str)
            and (not e.get("next") or valid(e["next"])))


def load(search):
    """([действующие события по порядку дат], [ошибки])."""
    path = Path(search) / FILE
    if not path.is_file():
        return [], []
    rows, bad, gone = [], [], set()
    for n, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").split("\n"), 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except ValueError:
            e = None
        # проверки обычным условием, не assert: с ключом -O Python выбрасывает assert, и неверная строка прошла бы в журнал
        if not isinstance(e, dict) or not e.get("id"):
            bad.append(f"{FILE}, строка {n}: неверное событие")
        elif e.get("event") == "undo":
            gone.add(str(e.get("undo")))
        elif not sound(e):
            bad.append(f"{FILE}, строка {n}: неверное событие")
        else:
            rows.append({k: ("" if v is None else str(v) if k != "id" else v) for k, v in e.items()})
    rows = [e for e in rows if str(e["id"]) not in gone]
    return sorted(rows, key=lambda e: e["date"]), bad


def next_id(search):
    path = Path(search) / FILE
    ids = re.findall(r'"id": "e(\d+)"', path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else []
    return f"e{max(map(int, ids), default=0) + 1}"


def add(search, event):
    path = Path(search) / FILE
    tail = b"" if not path.is_file() else path.read_bytes()[-1:]
    row = {k: v for k, v in {"id": next_id(search), **event}.items() if v not in (None, "")}
    with path.open("a", encoding="utf-8") as f:
        f.write(("\n" if tail not in (b"", b"\n") else "") + json.dumps(row, ensure_ascii=False) + "\n")
    return row


def applied(history):
    """Отклик ушёл, и человек после этого сам не отказался."""
    state = False
    for e in history:
        if e["event"] in SENT:
            state = True
        elif e["event"] == "declined":
            state = False
    return state


def last(history):
    """Текущий шаг: снятая после отклика вакансия не отменяет ожидание ответа."""
    if applied(history):
        return [e for e in history if e["event"] in SENT][-1]
    return history[-1] if history else None


def due(history, today):
    e = last(history)
    if not e or e["event"] in ("declined", "refused", "silent", "gone"):
        return ""
    return e.get("next", "") if e.get("next") and e["next"] <= today else ""


def count(histories):
    """Сколько мест, куда откликнулись, и где ответили. Отказ после встречи - один ответ."""
    histories = list(histories)
    sent = [h for h in histories if any(e["event"] in SENT for e in h)]
    return {"sent": len(sent), "answered": sum(any(e["event"] in ANSWERS for e in h) for h in sent),
            "meetings": sum(any(e["event"] == "meeting" for e in h) for h in sent)}
