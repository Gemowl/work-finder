import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.dom import minidom

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import finder  # noqa: E402
import report  # noqa: E402

PLACE = {"name": "Водитель", "url": "https://example.org/1", "kind": "job", "what": "Вывоз отходов", "fit": "yes",
         "checked": "2026-12-28", "quote": "Требуется водитель"}


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "Мои поиски"
        for name, value in (("SEARCHES", self.home), ("today", lambda: "2026-12-28")):
            patch = mock.patch.object(finder, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_it(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = finder.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def start(self, *names):
        """Поиск с темами; возвращает его папку."""
        self.run_it("new", "Водитель мусоровоза: Самара")
        for name in names or ("Вакансии",):
            self.run_it("topic", ".", name)
        return next(self.home.iterdir())

    def put(self, search, number, name, *items):
        folder = next((search / "topics").glob(f"{number}-*"))
        with (folder / name).open("a", encoding="utf-8") as f:
            for item in items:
                f.write((item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)) + "\n")
        return folder


class Commands(Base):
    def test_new_topic_and_list(self):
        search = self.start("Вакансии в городе", "Допуски")
        self.assertEqual("2026-12-28-voditel-musorovoza-samara", search.name)
        for name in ("profile.md", "log.md"):
            text = (search / name).read_text(encoding="utf-8")
            self.assertIn("Водитель мусоровоза: Самара", text)
            self.assertNotIn("{{", text)
        task = (search / "topics" / "01-vakansii-v-gorode" / "task.md").read_text(encoding="utf-8")
        self.assertIn("Тема 01. Вакансии в городе", task)
        self.assertNotIn("{{", task)
        self.assertIn("тем 2, не закончено 2 | отчёта нет", self.run_it("list")[1])
        self.run_it("new", "Водитель мусоровоза: Самара")
        self.assertEqual(2, len(list(self.home.iterdir())))
        self.assertEqual(2, self.run_it("status", ".")[0])

    def test_set_and_wrong_input(self):
        search = self.start()
        self.assertEqual(0, self.run_it("set", ".", "1", "state=running", "thread=abc")[0])
        topic = report.load_topics(search)["topics"][0]
        self.assertEqual(("running", "abc"), (topic["state"], topic["thread"]))
        for args in (("set", ".", "1", "state=ready"), ("set", ".", "9", "state=done"), ("status", "нет такого")):
            code, text = self.run_it(*args)
            self.assertEqual(2, code)
            self.assertIn("Ошибка:", text)

    def test_portions_and_encodings(self):
        search = self.start()
        folder = self.put(search, "01", "found.jsonl", PLACE)
        line = json.dumps({**PLACE, "name": "Из PowerShell\u2028x", "url": "https://example.org/9"}, ensure_ascii=False)
        (folder / "found-2.jsonl").write_bytes((line + "\r\n").encode("utf-16"))
        self.assertIn("подходит 2", self.run_it("status", ".")[1])
        self.assertEqual(0, self.run_it("check", ".")[0])
        (folder / "found-3.jsonl").write_bytes("имя".encode("cp1251"))
        self.assertIn("found-3.jsonl: файл записан не в UTF-8", self.run_it("check", ".")[1])

    def test_question_waits_until_answered(self):
        search = self.start()
        folder = self.put(search, "01", "questions.jsonl", {"id": "q1", "q": "Есть категория С?", "options": ["да", "нет"]})
        self.assertIn("ВОПРОС 01/q1: Есть категория С? [да | нет]", self.run_it("status", ".")[1])
        self.assertEqual(2, self.run_it("answer", ".", "01", "q2", "да")[0])
        self.assertEqual(0, self.run_it("answer", ".", "01", "q1", "да, с 2015 года")[0])
        self.assertNotIn("ВОПРОС", self.run_it("status", ".")[1])
        self.assertIn("да, с 2015 года", (folder / "answers.jsonl").read_text(encoding="utf-8"))

    def test_check_names_every_mistake(self):
        search = self.start()
        self.assertEqual((0, "Записи в порядке.\n"), self.run_it("check", "."))
        self.put(search, "01", "found.jsonl", PLACE, "{сломано", {**PLACE, "url": "example.org"}, {**PLACE, "kind": "работа"},
                 {**PLACE, "fit": "no"}, {**PLACE, "fit": "maybe"}, {**PLACE, "quote": ""}, {**PLACE, "deadline": "31.01.2027"},
                 {"name": "x"})
        self.put(search, "01", "closed.jsonl", {"name": "a", "url": "https://a.org", "why": "лень", "look": "все"})
        code, text = self.run_it("check", ".", "1")
        self.assertEqual(1, code)
        for part in ("строка 2: это не JSON", "строка 3: url", "строка 4: kind", "строка 5: не подошло", "строка 6: fit=maybe",
                     "строка 7: нет quote", "строка 8: deadline", "строка 9: нет поля url, kind", "closed.jsonl, строка 1: why"):
            self.assertIn(part, text)


class Report(Base):
    def full(self):
        search = self.start("Вакансии", "Работодатели")
        self.put(search, "01", "found.jsonl",
                 {**PLACE, "rank": 2, "pay": "100 000 ₽ в месяц", "deadline": "2027-01-15", "contact": "job@example.org"},
                 {**PLACE, "name": "Грузчик <&>", "url": "https://example.org/2?utm_source=x", "rank": 1},
                 {**PLACE, "name": "Поздно", "url": "https://example.org/3", "deadline": "2026-01-01"},
                 {**PLACE, "name": "Не то", "url": "https://example.org/4", "fit": "no", "why": "нужна категория D"})
        self.put(search, "02", "found.jsonl", {**PLACE, "url": "http://www.example.org/1/", "rank": 1, "fits": "рядом с домом"},
                 {**PLACE, "name": "Автобаза", "url": "https://base.example.org/", "kind": "employer"})
        self.put(search, "02", "facts.jsonl", {"section": "permit", "text": "Нужна категория C", "url": "https://gov.example.org/c",
                                               "source": "Госуслуги", "checked": "2026-12-28"})
        self.put(search, "01", "sources.jsonl", {"name": "Доска", "url": "https://board.example.org", "looked": "водитель",
                                                 "count": 3, "date": "2026-12-28", "again": "раз в неделю"})
        self.put(search, "01", "closed.jsonl",
                 {"name": "Вторая", "url": "https://b.org", "why": "login", "look": "водитель", "rank": 2},
                 {"name": "Первая", "url": "https://a.org/s?q=водитель", "why": "robots", "look": "водитель С", "rank": 1})
        (search / "summary.md").write_text("Мест **хватает**.\n\n- раз\n- два\n", encoding="utf-8")
        (search / "start.md").write_text("1. Написать в № 1.\n2. Позвонить, № 99.\n", encoding="utf-8")
        return search

    def test_collect_merges_and_drops_expired(self):
        data = report.collect(self.full(), "2026-12-28")
        self.assertEqual(["Водитель", "Грузчик <&>", "Автобаза"], [p["name"] for p in data["places"]])
        self.assertEqual([1, 2, 3], [p["n"] for p in data["places"]])
        first = data["places"][0]
        self.assertEqual((["01", "02"], "рядом с домом", "100 000 ₽ в месяц"), (first["topics"], first["fits"], first["pay"]))
        self.assertEqual({"Поздно", "Не то"}, {r["name"] for r in data["rejected"]})

    def test_numbers_survive_new_places_and_renames(self):
        search = self.full()
        report.collect(search, "2026-12-28")
        self.put(search, "01", "found.jsonl", {**PLACE, "name": "Самое срочное", "url": "https://new.example.org/", "rank": 1})
        folder = next((search / "topics").glob("02-*")) / "found.jsonl"
        folder.write_text(folder.read_text(encoding="utf-8").replace("Автобаза", "Автобаза № 5"), encoding="utf-8")
        numbers = {p["name"]: p["n"] for p in report.collect(search, "2026-12-28")["places"]}
        self.assertEqual({"Водитель": 1, "Грузчик <&>": 2, "Автобаза № 5": 3, "Самое срочное": 4}, numbers)

    def test_one_page_with_many_places(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", *({**PLACE, "name": f"Место {i}"} for i in range(3)))
        self.assertEqual([1, 2, 3], sorted(p["n"] for p in report.collect(search, "2026-12-28")["places"]))
        self.assertEqual([1, 2, 3], sorted(p["n"] for p in report.collect(search, "2026-12-28")["places"]))

    def test_three_files_same_sections_closed_sites_last(self):
        search = self.full()
        code, text = self.run_it("report", ".")
        self.assertEqual(0, code)
        self.assertIn("start.md ссылается на номера, которых нет: 99", text)
        self.assertIn("не закончены темы: 01, 02", text)
        self.assertIn("%20", re.search(r"\[Word\]\((\S+)\)", text)[1])
        md = next(search.glob("Поиск*.md")).read_text(encoding="utf-8")
        self.assertIn("Мест **хватает**", md)
        heads = re.findall(r"^## (.+)$", md, re.M)
        self.assertEqual(["Коротко", "С чего начать", "Ближайшие сроки", "Вакансии", "Работодатели, которым стоит написать самому",
                          "Допуски и документы", "Где смотреть дальше", "Проверено и не подошло", "Источники",
                          "Сайты, которые агенты не смогли просмотреть"], heads)
        self.assertLess(md.index("[Первая](https://a.org"), md.index("[Вторая]("))
        self.assertIn("срок прошёл 01.01.2026", md)
        page = next(search.glob("*.html")).read_text(encoding="utf-8")
        self.assertEqual(heads, re.findall(r'<h2 id="s\d+">([^<]+)</h2>', page))
        self.assertIn('<a href="#n1">№\u00a01</a>', page)
        self.assertIn('id="n1"', page)
        self.assertIn("Грузчик &lt;&amp;&gt;", page)

    def test_docx_is_well_formed(self):
        search = self.full()
        self.run_it("report", ".")
        with zipfile.ZipFile(next(search.glob("*.docx"))) as z:
            self.assertIsNone(z.testzip())
            parts = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        for name, text in parts.items():
            minidom.parseString(text.encode("utf-8"))
        doc, rels = parts["word/document.xml"], parts["word/_rels/document.xml.rels"]
        self.assertEqual(set(re.findall(r'r:id="(\w+)"', doc)), set(re.findall(r'Id="(rId\d{2,})"', rels)))
        self.assertLessEqual(set(re.findall(r'w:anchor="(\w+)"', doc)), set(re.findall(r'w:name="(\w+)"/>', doc)))
        self.assertIn("https://a.org/s?q=%D0%B2%D0%BE%D0%B4", rels)
        used = set(re.findall(r'<w:numId w:val="(\d+)"', doc))
        self.assertLessEqual(used, set(re.findall(r'<w:num w:numId="(\d+)"', parts["word/numbering.xml"])))
        styles = set(re.findall(r'w:styleId="(\w+)"', parts["word/styles.xml"]))
        self.assertLessEqual(set(re.findall(r'<w:(?:p|r)Style w:val="(\w+)"', doc)), styles)

    def test_other_language(self):
        search = self.full()
        (search / "labels.json").write_text(json.dumps({"title": "Job search: {title}", "lang": "en-GB", "date": "%Y-%m-%d",
                                                        "kinds": {"job": "Openings"}}), encoding="utf-8")
        self.run_it("report", ".")
        md = next(search.glob("Job search*.md")).read_text(encoding="utf-8")
        self.assertIn("## Openings", md)
        self.assertIn("2027-01-15", md)
        self.assertIn("## Работодатели", md)

    def test_empty_search_still_gives_document(self):
        self.start()
        code, text = self.run_it("report", ".")
        self.assertEqual(0, code)
        self.assertIn("нет ни одного места", text)

    def test_links_check_groups_by_site(self):
        search = self.full()
        report.collect(search, "2026-12-28")
        asked = []

        class Fake:
            def __init__(self, agent):
                pass

            def verdict(self, url, visit):
                asked.append(url)
                return ("fail", "код 404") if url.endswith("x") else ("open", "")

        places = report.collect(search, "2026-12-28")["places"]
        result = finder.check_links(places, make=Fake)
        self.assertEqual(len(places), len(result))
        self.assertEqual(1, sum(v[0] == "fail" for v in result.values()))


if __name__ == "__main__":
    unittest.main()
