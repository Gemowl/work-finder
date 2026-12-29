"""Карточки Obsidian, проверка цитаты и черновика, обновление."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from test_finder import PLACE, Base
import cards  # noqa: E402
import finder  # noqa: E402
import update  # noqa: E402

JOB = {**PLACE, "company": "Acme", "skills": ["SQL", "Postman", "Go"], "needs": {"SQL": "yes", "Go": "no"}, "pay": "100 ₽"}


def told(search, *lines):
    path = search / "profile.md"
    text = path.read_text(encoding="utf-8").replace("## Ответы", "\n".join(f"- {x}" for x in lines) + "\n\n## Ответы")
    path.write_text(text.replace("- Дело:", "- Дело: руководитель отдела"), encoding="utf-8")


class Cards(Base):
    def read(self, rel):
        return (self.home / "cards" / rel).read_text(encoding="utf-8")

    def test_cards_and_links(self):
        search = self.start()
        told(search, "Четыре года тестирую")
        self.put(search, "01", "found.jsonl", JOB, {**JOB, "url": "https://example.org/2", "name": "QA", "company": "ACME LLC",
                                                    "fit": "no", "why": "ночные смены"})
        self.put(search, "01", "facts.jsonl", {"section": "other", "company": "Acme", "text": "Делают кассы", "url": "https://acme.example.org", "checked": "2026-12-28"})
        self.run_it("note", ".", "skill", "SQL", "level=уверенно", "proof=пять лет отчётов")
        self.run_it("event", ".", "1", "sent")
        self.assertEqual(0, self.run_it("cards", ".")[0])
        acme = self.read("Компании/Acme.md")
        self.assertTrue(acme.startswith('---\ntags: ["компания"]\naliases: []\nмест: 2'))
        for part in ("Делают кассы", "отклик отправлен", "[[Навыки/SQL|SQL]]", "ночные смены"):
            self.assertIn(part, acme)
        self.assertIn("[[Компании/Acme|Acme]]", next((self.home / "cards" / "Места").glob("*.md")).read_text(encoding="utf-8"))
        self.assertIn("Просили в местах: 2", self.read("Навыки/SQL.md"))
        role = next((self.home / "cards" / "Профессии").glob("*.md")).read_text(encoding="utf-8")
        self.assertIn("## Чего не хватает\n\n- [[Навыки/Go|Go]]: нет", role)
        self.assertIn("Четыре года тестирую", self.read("Обо мне.md"))
        self.assertNotIn("Дословно, с датой", self.read("Обо мне.md"))
        self.assertIn("ночные смены", self.read("Ход поиска.md"))
        with mock.patch.object(finder, "today", lambda: "2026-12-30"):
            self.assertIn("изменено: 0", self.run_it("cards", ".")[1])

    def test_hand_notes_survive(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", JOB)
        self.run_it("cards", ".")
        path = self.home / "cards" / "Компании" / "Acme.md"
        text = path.read_text(encoding="utf-8") + "Звонил в марте\n"
        text = text.replace("aliases: []", "aliases:\n  - Акме\nмоё: да")
        path.write_text(text, encoding="utf-8")
        self.put(search, "01", "found.jsonl", {**JOB, "url": "https://example.org/3", "name": "Другое", "company": "Акме"})
        self.run_it("cards", ".")
        new = path.read_text(encoding="utf-8")
        for part in ("Звонил в марте", "моё: да", "Акме", "мест: 2"):
            self.assertIn(part, new)
        self.assertEqual(1, len(list(path.parent.iterdir())))
        path.write_text(new.replace(cards.END, ""), encoding="utf-8")
        self.assertIn("не тронута", self.run_it("cards", ".")[1])

    def test_two_people_apart(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", JOB)
        other = Path(self.run_it("new", "Дизайнер", "--who", "sister", "--role", "Дизайнер")[1].strip())
        self.run_it("cards", other.name)
        self.assertTrue((self.home / "cards-sister" / "Профессии" / "Дизайнер.md").is_file())
        self.assertFalse((self.home / "cards-sister" / "Компании").exists())
        self.assertEqual("C Узел", cards.safe("C:/Узел"))
        self.assertEqual(2, self.run_it("note", other.name, "boss", "X", "text=y")[0])


class Fake:
    def __init__(self, text, state="open"):
        self.text, self.state, self.access = text, state, None

    def page(self, url, **o):
        return self.state, "причина", self.text


class Apply(Base):
    def setUp(self):
        super().setUp()
        self.search = self.start()
        told(self.search, "Четыре года тестирую, 40 релизов")
        self.put(self.search, "01", "found.jsonl", PLACE)
        self.box = self.search / "apply" / "01"
        self.box.mkdir(parents=True)

    def draft(self, text, *basis, args=()):
        (self.box / "text.md").write_text(text, encoding="utf-8")
        (self.box / "basis.jsonl").write_text("\n".join(json.dumps(dict(zip(("about", "phrase", "words"), b)), ensure_ascii=False)
                                                         for b in basis), encoding="utf-8")
        return self.run_it("draft", ".", "1", "--offline", *args)

    def test_quote(self):
        for page, state, word in (("<p>Требуется</p><p>тестировщик</p>", "open", "ЦИТАТА НА МЕСТЕ"), ("<p>Архив</p>", "open", "ЦИТАТЫ НЕТ"),
                                  ("", "closed", "НЕ ПРОВЕРЕНО")):
            with mock.patch.object(finder, "reader", lambda *a, **k: Fake(page, state)):
                self.assertIn(word, self.run_it("quote", ".", "1")[1])

    def test_good_draft(self):
        code, out = self.draft("Тема: Тестировщик\n\nЗдравствуйте! За моими плечами 40 релизов. Можете созвониться?\n[ИМЯ]",
                               ("person", "За моими плечами 40 релизов", "40 релизов"), ("place", "Тестировщик", "Требуется тестировщик"))
        self.assertEqual(0, code, out)
        self.assertIn("[ИМЯ]", out)
        self.assertEqual(1, self.run_it("draft", ".", "1", "--final")[0])

    def test_bad_draft(self):
        code, out = self.draft("Я руководил 10 лет в [название компании]. Пишите me@example.org. С интересом ознакомился. Да? Нет?",
                               ("person", "Я руководил", "руководитель отдела"), ("place", "Нет такого", "Требуется"))
        self.assertEqual(1, code)
        for part in ("[название компании]", "почта", "чисел нет в опорах: 10", "вопросов 2", "нет в разделах", "нет в тексте", "шаблонный"):
            self.assertIn(part, out)


@unittest.skipUnless(shutil.which("git"), "нет git")
class Update(Base):
    def test_new_rights_wait(self):
        top = self.home.parent

        def git(where, *a):
            subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *a],
                           check=True, capture_output=True)

        up = top / "up"
        (up / "sources").mkdir(parents=True)
        (up / "sources" / "rules.json").write_text('{"open": []}')
        git(up, "init", "-q", "-b", "main")
        git(up, "add", "-A")
        git(up, "commit", "-qm", "one")
        git(top, "clone", "-q", str(up), "down")
        self.assertEqual((0, ["Обновлений нет."]), update.update(top / "down"))
        (up / "a").write_text("a")
        git(up, "add", "-A")
        git(up, "commit", "-qm", "two")
        self.assertIn("Обновлено", update.update(top / "down")[1][0])
        (up / "sources" / "rules.json").write_text('{"open": [{"site": "x.org"}]}')
        git(up, "commit", "-qam", "three")
        code, lines = update.update(top / "down")
        self.assertEqual(1, code)
        self.assertIn("x.org", " ".join(lines))
        self.assertIn("Обновлено", update.update(top / "down", True)[1][0])
