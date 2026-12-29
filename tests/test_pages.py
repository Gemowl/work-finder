import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import finder  # noqa: E402
import pages  # noqa: E402

URL = "https://example.org/jobs?q=a"
PAGE = """<html><head><title>Работа</title><style>p{}</style></head><body><script>var x = '<p>нет</p>';</script>
<!-- <p>черновик</p> -->
<ul><li><a href="/job/1#top">Тестировщик <b>сайтов</b></a></li><li>Самара</li><li>100&nbsp;000 &#8381;</li>
<li><a href='https://other.example.net/2'>Аналитик</a></li><li><a href="mailto:a@example.org">Почта</a></li></ul></body></html>"""


class Reading(unittest.TestCase):
    def test_text_keeps_lines_and_drops_scripts(self):
        self.assertEqual(["Работа", "Тестировщик сайтов", "Самара", "100 000 ₽", "Аналитик", "Почта"],
                         pages.read(PAGE, URL))

    def test_find_shows_neighbours(self):
        self.assertEqual(["Работа", "Тестировщик сайтов", "Самара", "100 000 ₽"], pages.read(PAGE, URL, find="САЙТОВ"))
        self.assertEqual([], pages.read(PAGE, URL, find="дизайнер"))

    def test_links_are_full(self):
        self.assertEqual(["Тестировщик сайтов | https://example.org/job/1", "Аналитик | https://other.example.net/2"],
                         pages.read(PAGE, URL, only_links=True))
        page = '<html><base href="/careers/"><a href="s?text=a&region=77&amp;section=3">Поиск</a></html>'
        self.assertEqual(["Поиск | https://example.org/careers/s?text=a&region=77&section=3"], pages.read(page, URL, only_links=True))

    def test_less_and_more_are_not_tags(self):
        self.assertEqual(["Возраст < 45 лет, стаж > 3 лет"], pages.read("<p>Возраст &lt; 45 лет, стаж &gt; 3 лет</p>", URL))

    def test_plain_table_keeps_rows(self):
        text = "город;вакансия\nСамара;тестировщик\nКазань;аналитик\nУфа;дизайнер\nПермь;верстальщик\nОмск;админ\n"
        self.assertEqual(6, len(pages.read(text, URL)))
        self.assertEqual(["Уфа;дизайнер", "Пермь;верстальщик", "Омск;админ"], pages.read(text, URL, find="админ"))

    def test_json_one_record_a_line(self):
        data = {"total": {"value": 2}, "facets": [{"n": n} for n in range(5)],
                "hits": [{"name": "Тестировщик", "text": "<p>Проверка&nbsp;" + "а" * 900 + "</p>", "empty": None},
                         {"name": "Дизайнер", "places": [{"city": "Рига"}, {"city": "Лиепая"}]}]}
        rows = pages.read(json.dumps(data), URL)
        self.assertEqual(8, len(rows))
        self.assertIn('"total.value": 2', rows[0])
        self.assertNotIn("<p>", rows[6])
        self.assertLess(len(rows[6]), 500)
        self.assertIn("Лиепая", rows[7])
        self.assertEqual([rows[7]], pages.read(json.dumps(data), URL, find="дизайнер"))
        self.assertEqual(['{"status": "ok"}'], pages.read('{"status": "ok"}', URL))

    def test_json_hides_nothing(self):
        text = "Условия. " * 100 + "Нужен опыт от года."
        job = {"title": "Тестировщик", "content": f"<p>{text}</p>", "offices": [{"name": "Самара"}], "teams": [{"name": "Качество"}]}
        rows = pages.read(json.dumps(job), URL)
        self.assertIn("Нужен опыт от года.", rows[0])
        self.assertEqual(3, len(rows))
        many = {"jobs": [{"name": f"Место {i}", "text": text + f" Код {i}."} for i in range(9)]}
        self.assertIn("…", pages.read(json.dumps(many), URL)[0])
        self.assertIn("Код 7.", pages.read(json.dumps(many), URL, find="код 7.")[0])
        cut = json.dumps(many, ensure_ascii=False)[:-40]
        self.assertEqual(1, sum("Место 3" in row for row in pages.read(cut, URL, find="место 3")))

    def test_feed(self):
        feed = """<?xml version="1.0"?><rss><channel><title>Лента</title><item><title><![CDATA[Тестировщик & Ко]]></title>
        <link>https://example.org/1?a=1&amp;b=2</link><description>&lt;p&gt;Проверка&lt;/p&gt;</description></item></channel></rss>"""
        self.assertEqual(["Тестировщик & Ко | https://example.org/1?a=1&b=2 | Проверка"], pages.read(feed, URL))

    def test_parts_lose_nothing(self):
        rows = ["а" * 30, "б" * 250, "в" * 40, "г" * 60]
        portions = pages.parts(rows, 100)
        self.assertTrue(all(len(p) <= 101 for p in portions))
        self.assertEqual("".join(rows), "".join(portions).replace("\n", ""))


class Command(unittest.TestCase):
    def run_it(self, answers, *args):
        out = io.StringIO()

        def get(url, limit=0, wait=0):
            return answers.get(url, (404, ""))
        make = finder.robots.Checker
        with mock.patch.object(finder.robots, "Checker", lambda agent: make(agent, get=get, sleep=lambda s: None)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = finder.main(["read", URL, *args])
        return code, out.getvalue()

    def test_open_closed_and_parts(self):
        page = "<html>" + "".join(f"<p>Вакансия номер {i}, город и условия</p>" for i in range(900)) + "</html>"
        code, text = self.run_it({URL: (200, page)})
        self.assertEqual(0, code)
        self.assertIn("часть 1 из 3, строк всего 900", text.splitlines()[0])
        self.assertTrue(self.run_it({URL: (200, page)}, "--part", "3")[1].endswith("Вакансия номер 899, город и условия\n"))
        self.assertEqual(2, self.run_it({URL: (200, page)}, "--part", "9")[0])
        self.assertIn("слова «дизайнер» нет", self.run_it({URL: (200, page)}, "--find", "дизайнер")[1])
        code, text = self.run_it({"https://example.org/robots.txt": (200, "User-agent: *\nDisallow: /"), URL: (200, page)})
        self.assertEqual(1, code)
        self.assertTrue(text.startswith("НЕЛЬЗЯ"))
        self.assertNotIn("Вакансия номер", text)

    def test_file_is_not_printed(self):
        for body in ("%PDF-1.7\n" + "\ufffd" * 500, "PK\x03\x04\x14\0" + "\ufffd" * 500):
            code, text = self.run_it({URL: (200, body)})
            self.assertEqual((0, 1), (code, len(text.splitlines())))
            self.assertIn("это файл", text)

    def test_moved_and_unfinished(self):
        there, page = "https://other.example.net/careers/", '<html><a href="job/1">Тестировщик</a>' + "<p>текст</p>" * 200 + "</html>"
        _, text = self.run_it({URL: (301, there), there: (200, page + finder.robots.CUT)}, "--links")
        self.assertIn("Тестировщик | https://other.example.net/careers/job/1", text)
        self.assertIn("прочитано только начало", text.splitlines()[0])
        self.assertNotIn(finder.robots.CUT.strip(), text)


if __name__ == "__main__":
    unittest.main()
