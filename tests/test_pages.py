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
<ul><li><a href="/job/1#top">Водитель <b>мусоровоза</b></a></li><li>Самара</li><li>100&nbsp;000 &#8381;</li>
<li><a href='https://other.example.net/2'>Слесарь</a></li><li><a href="mailto:a@example.org">Почта</a></li></ul></body></html>"""


class Reading(unittest.TestCase):
    def test_text_keeps_lines_and_drops_scripts(self):
        self.assertEqual(["Работа", "Водитель мусоровоза", "Самара", "100 000 ₽", "Слесарь", "Почта"],
                         pages.read(PAGE, URL))

    def test_find_shows_neighbours(self):
        self.assertEqual(["Работа", "Водитель мусоровоза", "Самара", "100 000 ₽"], pages.read(PAGE, URL, find="МУСОРОВОЗ"))
        self.assertEqual([], pages.read(PAGE, URL, find="хирург"))

    def test_links_are_full(self):
        self.assertEqual(["Водитель мусоровоза | https://example.org/job/1", "Слесарь | https://other.example.net/2"],
                         pages.read(PAGE, URL, only_links=True))

    def test_json_one_record_a_line(self):
        data = {"total": {"value": 2}, "facets": [{"n": 1}, {"n": 2}, {"n": 3}],
                "hits": [{"name": "Водитель", "text": "<p>Вывоз&nbsp;" + "а" * 900 + "</p>", "empty": None},
                         {"name": "Хирург", "places": [{"city": "Рига"}, {"city": "Лиепая"}]}]}
        rows = pages.read(json.dumps(data), URL)
        self.assertEqual(3, len(rows))
        self.assertIn('"total": {"value": 2}', rows[0])
        self.assertNotIn("<p>", rows[1])
        self.assertLess(len(rows[1]), 500)
        self.assertIn("Лиепая", rows[2])
        self.assertEqual([rows[2]], pages.read(json.dumps(data), URL, find="хирург"))
        self.assertEqual(['{"status": "ok"}'], pages.read('{"status": "ok"}', URL))

    def test_feed(self):
        feed = """<?xml version="1.0"?><rss><channel><title>Лента</title><item><title><![CDATA[Водитель & Ко]]></title>
        <link>https://example.org/1?a=1&amp;b=2</link><description>&lt;p&gt;Вывоз&lt;/p&gt;</description></item></channel></rss>"""
        self.assertEqual(["Водитель & Ко | https://example.org/1?a=1&b=2 | Вывоз"], pages.read(feed, URL))

    def test_parts_lose_nothing(self):
        rows = ["а" * 30, "б" * 250, "в" * 40, "г" * 60]
        portions = pages.parts(rows, 100)
        self.assertTrue(all(len(p) <= 101 for p in portions))
        self.assertEqual("".join(rows), "".join(portions).replace("\n", ""))


class Command(unittest.TestCase):
    def run_it(self, answers, *args):
        out = io.StringIO()

        def get(url, limit=0, any_host=False, wait=0):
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
        self.assertIn("слова «хирург» нет", self.run_it({URL: (200, page)}, "--find", "хирург")[1])
        code, text = self.run_it({"https://example.org/robots.txt": (200, "User-agent: *\nDisallow: /"), URL: (200, page)})
        self.assertEqual(1, code)
        self.assertTrue(text.startswith("НЕЛЬЗЯ"))
        self.assertNotIn("Вакансия номер", text)


if __name__ == "__main__":
    unittest.main()
