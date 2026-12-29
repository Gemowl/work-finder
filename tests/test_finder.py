import argparse
import concurrent.futures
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

PLACE = {"name": "Тестировщик", "url": "https://example.org/1", "kind": "job", "what": "Проверка сайтов", "fit": "yes",
         "checked": "2026-12-28", "quote": "Требуется тестировщик"}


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
        self.run_it("new", "Тестировщик сайтов: Самара")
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
        search = self.start("Вакансии в городе", "Документы")
        self.assertEqual("2026-12-28-testirovschik-saytov-samara", search.name)
        for name in ("profile.md", "log.md"):
            text = (search / name).read_text(encoding="utf-8")
            self.assertIn("Тестировщик сайтов: Самара", text)
            self.assertNotIn("{{", text)
        task = (search / "topics" / "01-vakansii-v-gorode" / "task.md").read_text(encoding="utf-8")
        self.assertIn("Тема 01. Вакансии в городе", task)
        self.assertNotIn("{{", task)
        self.assertIn("тем 2, не закончено 2 | отчёта нет", self.run_it("list")[1])
        self.run_it("new", "Тестировщик сайтов: Самара")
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
        more = json.dumps({**PLACE, "url": "https://example.org/10"}, ensure_ascii=False)
        (folder / "found-3.jsonl").write_bytes("имя\n".encode("cp1251") + more.encode())
        self.assertIn("found-3.jsonl, строка 1: записана не в UTF-8", self.run_it("check", ".")[1])
        self.assertIn("подходит 3", self.run_it("status", ".")[1])

    def test_status_counts_places_not_lines(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", PLACE, {**PLACE, "url": "https://example.org/2"})
        self.put(search, "01", "found-2.jsonl", {**PLACE, "pay": "100 000 ₽"})
        self.put(search, "01", "found-99.jsonl", {**PLACE, "url": "https://example.org/2", "fit": "no", "why": "далеко"})
        self.assertIn("подходит 1, не подошло 1,", self.run_it("status", ".")[1])

    def test_question_waits_until_answered(self):
        search = self.start()
        folder = self.put(search, "01", "questions.jsonl", {"id": "q1", "q": "Есть опыт с API?", "options": ["да", "нет"]})
        self.assertIn("ВОПРОС 01/q1: Есть опыт с API? [да | нет]", self.run_it("status", ".")[1])
        self.assertEqual(2, self.run_it("answer", ".", "01", "q2", "да")[0])
        self.assertEqual(0, self.run_it("answer", ".", "01", "q1", "да, с 2015 года")[0])
        self.assertNotIn("ВОПРОС", self.run_it("status", ".")[1])
        self.assertIn("да, с 2015 года", (folder / "answers.jsonl").read_text(encoding="utf-8"))

    def test_same_question_number_twice(self):
        search = self.start()
        self.put(search, "01", "questions.jsonl", {"id": 1, "q": "Первый?"})
        self.assertEqual(0, self.run_it("answer", ".", "01", "1", "да")[0])
        self.put(search, "01", "questions.jsonl", {"id": 1, "q": "Второй?", "options": "да"})
        self.assertIn("ВОПРОС 01/1: Второй? [да]", self.run_it("status", ".")[1])
        self.assertIn("номер 1 повторяется", self.run_it("check", ".")[1])

    def test_topics_started_together(self):
        search = self.start("Первая")
        names = [f"Тема {i}" for i in range(8)]
        with contextlib.redirect_stdout(io.StringIO()), concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda name: finder.cmd_topic(argparse.Namespace(search=str(search), title=name)), names))
        topics = report.load_topics(search)["topics"]
        self.assertEqual([f"{i:02d}" for i in range(1, 10)], [t["id"] for t in topics])
        self.assertEqual({"Первая", *names}, {t["name"] for t in topics})
        self.assertFalse((search / "topics.lock").exists())

    def test_broken_search_does_not_hide_others(self):
        topics = self.start() / "topics.json"
        topics.write_bytes(b"\xef\xbb\xbf" + topics.read_bytes())
        self.assertIn("Тестировщик", self.run_it("list")[1])
        topics.write_text("", encoding="utf-8")
        self.run_it("new", "Дизайнер \udcff")
        text = self.run_it("list")[1]
        self.assertIn("не читается topics.json", text)
        self.assertIn("Дизайнер", text)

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
                 {**PLACE, "name": "Аналитик <&>", "url": "https://example.org/2?utm_source=x", "rank": 1},
                 {**PLACE, "name": "Поздно", "url": "https://example.org/3", "deadline": "2026-01-01"},
                 {**PLACE, "name": "Не то", "url": "https://example.org/4", "fit": "no", "why": "нужны автотесты"})
        self.put(search, "02", "found.jsonl", {**PLACE, "url": "http://www.example.org/1/", "rank": 1, "fits": "рядом с домом"},
                 {**PLACE, "name": "Студия", "url": "https://base.example.org/", "kind": "employer"})
        self.put(search, "02", "facts.jsonl", {"section": "permit", "text": "Нужен статус самозанятого", "url": "https://gov.example.org/c",
                                               "source": "Госуслуги", "checked": "2026-12-28"})
        self.put(search, "01", "sources.jsonl", {"name": "Доска", "url": "https://board.example.org", "looked": "тестировщик",
                                                 "count": 3, "date": "2026-12-28", "again": "раз в неделю"})
        self.put(search, "01", "closed.jsonl",
                 {"name": "Вторая", "url": "https://b.org", "why": "login", "look": "тестировщик", "rank": 2},
                 {"name": "Первая", "url": "https://a.org/s?q=тестировщик", "why": "robots", "look": "тестировщик API", "rank": 1})
        (search / "summary.md").write_text("Мест **хватает**.\n\n- раз\n- два\n", encoding="utf-8")
        (search / "start.md").write_text("1. Написать в № 1.\n2. Позвонить, № 99.\n", encoding="utf-8")
        return search

    def test_collect_merges_and_drops_expired(self):
        data = report.collect(self.full(), "2026-12-28")
        self.assertEqual(["Тестировщик", "Аналитик <&>", "Студия"], [p["name"] for p in data["places"]])
        self.assertEqual([1, 2, 3], [p["n"] for p in data["places"]])
        first = data["places"][0]
        self.assertEqual((["01", "02"], "рядом с домом", "100 000 ₽ в месяц"), (first["topics"], first["fits"], first["pay"]))
        self.assertEqual({"Поздно", "Не то"}, {r["name"] for r in data["rejected"]})

    def names(self, search, today="2026-12-28"):
        """({место: номер}, [отвергнутые]) одного поиска."""
        data = report.collect(search, today)
        return {p["name"]: p["n"] for p in data["places"]}, [r["name"] for r in data["rejected"]]

    def test_last_row_of_a_topic_wins(self):
        search = self.start()
        folder = self.put(search, "01", "found.jsonl", {**PLACE, "pay": "100 000 ₽"})
        gone = json.dumps({**PLACE, "fit": "no", "why": "вакансию сняли"}, ensure_ascii=False)
        (folder / "found-2.jsonl").write_text(gone, encoding="utf-8")
        self.assertEqual(({}, ["Тестировщик"]), self.names(search))
        (folder / "found-10.jsonl").write_text(json.dumps(PLACE, ensure_ascii=False), encoding="utf-8")
        place = report.collect(search, "2026-12-28")["places"][0]
        self.assertEqual(("100 000 ₽", None), (place["pay"], place.get("why")))

    def test_other_topic_rejects(self):
        search = self.start("Первая", "Вторая")
        self.put(search, "01", "found.jsonl", PLACE)
        self.put(search, "02", "found.jsonl", {**PLACE, "fit": "no", "why": "просят деньги за форму"})
        self.assertEqual({"Тестировщик": 1}, self.names(search)[0])
        self.assertIn("№ 1 Тестировщик: другая тема его отвергла (просят деньги за форму)", self.run_it("report", ".")[1])

    def test_prolonged_place_comes_back(self):
        search = self.start("Первая", "Вторая")
        self.put(search, "01", "found.jsonl", {**PLACE, "deadline": "2026-12-20"})
        self.assertEqual(({}, ["Тестировщик"]), self.names(search))
        self.put(search, "02", "found.jsonl", {**PLACE, "deadline": "2027-02-15"})
        place = report.collect(search, "2026-12-28")["places"][0]
        self.assertEqual(("2027-02-15", None, None), (place["deadline"], place.get("late"), place.get("against")))

    def test_different_addresses_stay_apart(self):
        search = self.start()
        tails = ("#/vacancy/101", "#/vacancy/202", "?ref=A", "?ref=B", "?utm_source=x", "#top")
        self.put(search, "01", "found.jsonl", *({**PLACE, "url": "https://example.org/job" + tail} for tail in tails))
        self.assertEqual(5, len(report.collect(search, "2026-12-28")["places"]))

    def test_number_of_rejected_place_is_not_reused(self):
        search = self.start()
        folder = self.put(search, "01", "found.jsonl", PLACE)
        self.assertEqual({"Тестировщик": 1}, self.names(search)[0])
        self.put(search, "01", "found.jsonl", {**PLACE, "fit": "no", "why": "сняли"}, {**PLACE, "name": "Аналитик"})
        self.assertEqual({"Аналитик": 2}, self.names(search)[0])
        numbers = search / "numbers.json"
        numbers.write_text("[", encoding="utf-8")
        code, text = self.run_it("report", ".")
        self.assertEqual((2, "["), (code, numbers.read_text(encoding="utf-8")))
        self.assertIn("не читается numbers.json", text)
        self.assertTrue(folder.is_dir())

    def test_odd_values_do_not_stop_report(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", {**PLACE, "rank": "1", "pay": 100000, "what": ["сайт", "приложение"], "contact": {"телефон": "на странице"}},
                 {**PLACE, "url": "https://[example.org/1"}, {**PLACE, "url": ["https://example.org/5"], "rank": 7, "kind": ["job"]},
                 '{"name": "Половина \\ud83d", "url": "https://example.org/6", "kind": "job", "what": "x", "fit": "yes", '
                 '"quote": "y", "checked": "2026-12-28", "deadline": 20270101}')
        self.put(search, "01", "closed.jsonl", {"name": "а", "url": "https://a.org", "why": "robots", "look": "x", "rank": "1"},
                 {"name": "б", "url": "https://b.org", "why": "robots", "look": 5, "rank": 2})
        self.put(search, "01", "facts.jsonl", {"section": "permit", "text": "Справка № 1-В/у", "url": "https://example.org/f",
                                               "source": ["Минтруд", "ФНС"], "checked": "2026-12-28"})
        code, text = self.run_it("check", ".")
        for part in ("строка 2: url", "строка 3: rank", "строка 4: deadline"):
            self.assertIn(part, text)
        self.assertEqual(0, self.run_it("report", ".")[0])
        md = next(search.glob("Поиск*.md")).read_text(encoding="utf-8")
        for part in ("сайт, приложение", "100000", "[Минтруд, ФНС](", "Справка № 1-В/у", "Половина", "телефон: на странице"):
            self.assertIn(part, md)

    def test_only_real_links(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", {**PLACE, "contact": "[Анкета](javascript:alert(1)), [форма](/apply?id=5), "
                                               "**[Сайт](https://example.org/apply)**, <img src=x onerror=alert(1)>"})
        self.assertEqual(0, self.run_it("report", ".")[0])
        page = next(search.glob("*.html")).read_text(encoding="utf-8")
        self.assertEqual({"https"}, {x.split(":")[0] for x in re.findall(r'href="([^"#]+)"', page)})
        for text in ("[вики](https://a.org/w_(x))", "см. https://a.org/w_(x).", "(https://a.org/w_(x))"):
            self.assertIn("https://a.org/w_(x)", [where for _, _, where in report.inline(text)])
        self.assertIn('<a href="https://example.org/apply">Сайт</a>', page)
        self.assertNotIn("<img", page)
        self.assertNotIn("](javascript", next(search.glob("Поиск*.md")).read_text(encoding="utf-8"))

    def test_steps_keep_their_numbers(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", PLACE)
        steps = "1. Позвонить в № 1.\n- спросить про часы работы\n2. Взять форму № 003-В/у.\nПояснение без отступа.\n3. Ждать.\n3. Ещё раз.\n"
        (search / "start.md").write_bytes(steps.encode("utf-16"))
        self.assertEqual(0, self.run_it("report", ".")[0])
        page = next(search.glob("*.html")).read_text(encoding="utf-8")
        self.assertEqual(["1", "2", "3", "4"], re.findall(r'<li value="(\d+)">', page))
        self.assertIn("форму № 003-В/у", page)
        md = next(search.glob("Поиск*.md")).read_text(encoding="utf-8")
        self.assertIn("\n4. Ещё раз.", md)
        with zipfile.ZipFile(next(search.glob("*.docx"))) as z:
            self.assertEqual(["1", "2", "3"], re.findall(r'startOverride w:val="(\d+)"', z.read("word/numbering.xml").decode()))
        (search / "start.md").write_bytes("1. Позвонить".encode("cp1251"))
        self.assertIn("start.md записан не в UTF-8", self.run_it("report", ".")[1])

    def test_numbers_survive_new_places_and_renames(self):
        search = self.full()
        report.collect(search, "2026-12-28")
        self.put(search, "01", "found.jsonl", {**PLACE, "name": "Самое срочное", "url": "https://new.example.org/", "rank": 1})
        folder = next((search / "topics").glob("02-*")) / "found.jsonl"
        folder.write_text(folder.read_text(encoding="utf-8").replace("Студия", "Студия № 5"), encoding="utf-8")
        numbers = {p["name"]: p["n"] for p in report.collect(search, "2026-12-28")["places"]}
        self.assertEqual({"Тестировщик": 1, "Аналитик <&>": 2, "Студия № 5": 3, "Самое срочное": 4}, numbers)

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
                          "Документы и оформление", "Где смотреть дальше", "Проверено и не подошло", "Источники",
                          "Сайты, которые агенты не смогли просмотреть"], heads)
        self.assertLess(md.index("[Первая](https://a.org"), md.index("[Вторая]("))
        self.assertIn("срок прошёл 01.01.2026", md)
        page = next(search.glob("*.html")).read_text(encoding="utf-8")
        self.assertEqual(heads, re.findall(r'<h2 id="s\d+">([^<]+)</h2>', page))
        self.assertIn('<a href="#n1">№\u00a01</a>', page)
        self.assertIn('id="n1"', page)
        self.assertIn("Аналитик &lt;&amp;&gt;", page)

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
        self.assertIn("https://a.org/s?q=%D1%82%D0%B5%D1%81", rels)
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

    def test_moved_place_is_named(self):
        self.assertTrue(finder.elsewhere("https://a.org/job/1", "переехала на https://a.org/; страница открывается, текста 900 знаков"))
        self.assertFalse(finder.elsewhere("http://a.org/job/1", "переехала на https://www.a.org/job/1/; страница открывается"))
        self.assertFalse(finder.elsewhere("https://a.org/job/1", "страница открывается, текста 900 знаков"))


if __name__ == "__main__":
    unittest.main()
