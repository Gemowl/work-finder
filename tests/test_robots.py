import gzip
import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import robots  # noqa: E402

SITE = "https://jobs.example.org"


class Rules(unittest.TestCase):
    def test_longest_rule_wins_and_tie_allows(self):
        rules = [("disallow", "/jobs"), ("allow", "/jobs/search"), ("disallow", "/x"), ("allow", "/x")]
        self.assertFalse(robots.allowed(rules, "/jobs/1"))
        self.assertTrue(robots.allowed(rules, "/jobs/search?q=a"))
        self.assertTrue(robots.allowed(rules, "/x"))
        self.assertTrue(robots.allowed([("disallow", "")], "/anything"))

    def test_wildcard_and_end_mark(self):
        self.assertFalse(robots.allowed([("disallow", "/*?q=")], "/search?q=tester"))
        self.assertTrue(robots.allowed([("disallow", "/*.pdf$")], "/a.pdf?x=1"))
        self.assertFalse(robots.allowed([("disallow", "/*.pdf$")], "/a.pdf"))

    def test_cyrillic_paths(self):
        self.assertFalse(robots.allowed([("disallow", "/%D1%80%D0%B0%D0%B1%D0%BE%D1%82%D0%B0")], "/работа/1"))

    def test_neighbours_share_rules(self):
        text = "User-agent: GPTBot\nUser-agent: ClaudeBot/1.0\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
        self.assertIn("claudebot", robots.by_text(text, SITE + "/a", "claude"))
        self.assertIn("gptbot", robots.by_text(text, SITE + "/a", "openai"))
        self.assertEqual("", robots.by_text(text.replace("Disallow: /", "Disallow: /private"), SITE + "/a", "all"))

    def test_agent_of_the_person_named_or_common_block(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: Claude-User\nAllow: /\n"
        self.assertEqual("", robots.by_text(text, SITE + "/a", "claude"))
        self.assertIn("для всех программ", robots.by_text(text, SITE + "/a", "openai"))
        self.assertIn("для всех программ", robots.by_text(text, SITE + "/a", "all"))

    def test_other_named_robot_does_not_cancel_common_block(self):
        text = "User-agent: *\nDisallow: /search\n\nUser-agent: GPTBot\nUser-agent: ClaudeBot\nDisallow: /private\n"
        for agent in ("claude", "openai", "all"):
            self.assertIn("для всех программ", robots.by_text(text, SITE + "/search?q=a", agent))
            self.assertEqual("", robots.by_text(text, SITE + "/jobs", agent))

    def test_names_with_tails(self):
        for name in ("ClaudeBot (+https://example.org)", "Mozilla/5.0 (compatible; ClaudeBot/1.0)", "GPTBot, ClaudeBot", "Claude"):
            self.assertIn("claude", robots.by_text(f"User-agent: {name}\nDisallow: /\n", SITE + "/a", "claude"))
        self.assertEqual("", robots.by_text("User-agent: Googlebot\nDisallow: /\n", SITE + "/a", "all"))

    def test_ai_input_signal(self):
        text = "User-agent: *\nContent-Signal: search=yes, ai-input=no\nAllow: /\n"
        self.assertIn("ai-input", robots.by_text(text, SITE + "/a", "all"))
        self.assertEqual("", robots.by_text(text.replace("ai-input=no", "ai-train=no"), SITE + "/a", "all"))


class Verdicts(unittest.TestCase):
    def check(self, answers, url=SITE + "/jobs", visit=True, **rules):
        """answers: адрес -> (код, текст)."""
        self.asked = []

        def get(address, limit=0):
            self.asked.append(address)
            return answers.get(address, (404, ""))

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rules.json"
            row = {"why": "условия", "source": "https://example.org/terms", "checked": "2026-12-28"}
            path.write_text(json.dumps({k: [{"site": v, **row}] for k, v in rules.items()}), encoding="utf-8")
            return robots.Checker("all", get=get, sleep=lambda s: None, rules=path).verdict(url, visit)

    def test_open_page(self):
        page = "<html><body>" + "вакансия " * 100 + "</body></html>"
        self.assertEqual("open", self.check({SITE + "/jobs": (200, page)})[0])

    def test_forbidden_page_is_never_opened(self):
        state, _ = self.check({SITE + "/robots.txt": (200, "User-agent: *\nDisallow: /")})
        self.assertEqual("closed", state)
        self.assertEqual([SITE + "/robots.txt"], self.asked)

    def test_refusals(self):
        for code in (401, 403, 429):
            self.assertEqual("closed", self.check({SITE + "/robots.txt": (code, "")})[0])
            self.assertEqual("closed", self.check({SITE + "/jobs": (code, "")})[0])
        for code in (0, 202, 304, 500, 503):
            self.assertEqual("fail", self.check({SITE + "/robots.txt": (code, "")})[0])
            self.assertEqual([SITE + "/robots.txt"], self.asked)
        self.assertIn("такой страницы нет", self.check({SITE + "/jobs": (404, "")})[1])
        for page in ("/jobs", "/robots.txt"):
            state, why = self.check({SITE + page: (403, robots.ASKS)})
            self.assertEqual("closed", state)
            self.assertIn(robots.ASKS, why)

    def test_check_instead_of_robots(self):
        self.assertEqual("closed", self.check({SITE + "/robots.txt": (200, "<html>Вы не бот? Подтвердите</html>")})[0])
        page = {SITE + "/robots.txt": (200, "<html>Страница не найдена</html>"), SITE + "/jobs": (200, "вакансия " * 100)}
        self.assertEqual("open", self.check(page)[0])

    def test_script_page_and_captcha(self):
        self.assertEqual("empty", self.check({SITE + "/jobs": (200, "<html><script>var a=1</script>Загрузка</html>")})[0])
        self.assertEqual("empty", self.check({SITE + "/jobs": (202, "")})[0])
        self.assertEqual("closed", self.check({SITE + "/jobs": (200, "<html>Подтвердите, что вы не робот</html>")})[0])
        long = "<html>" + "вакансия " * 400 + "<script>recaptcha()</script></html>"
        self.assertEqual("open", self.check({SITE + "/jobs": (200, long)})[0])

    def test_move_to_other_site_asks_its_rules(self):
        other = "https://other.example.net"
        answers = {SITE + "/jobs": (302, other + "/x"), other + "/robots.txt": (200, "User-agent: *\nDisallow: /")}
        state, why = self.check(answers)
        self.assertEqual("closed", state)
        self.assertIn(other, why)
        self.assertNotIn(other + "/x", self.asked)

    def test_move_inside_the_site_asks_again(self):
        answers = {SITE + "/robots.txt": (200, "User-agent: *\nDisallow: /private"), SITE + "/jobs": (302, SITE + "/private/1")}
        self.assertEqual("closed", self.check(answers)[0])
        self.assertNotIn(SITE + "/private/1", self.asked)

    def test_robots_moves_too(self):
        there = "https://www.example.org/robots.txt"
        state, _ = self.check({SITE + "/robots.txt": (308, there), there: (200, "User-agent: *\nDisallow: /")})
        self.assertEqual("closed", state)
        self.assertEqual("fail", self.check({SITE + "/robots.txt": (301, SITE + "/robots.txt")})[0])

    def test_never_goes_home(self):
        for url in ("http://127.0.0.1/admin", "http://localhost:8080/", "http://192.168.0.1/", "http://[::1]/",
                    "http://2130706433/", "http://127.1/", "http://0x7f.1/", "http://127.0.0.1./"):
            self.assertEqual("fail", self.check({}, url=url)[0])
            self.assertEqual("fail", self.check({SITE + "/jobs": (302, url)})[0])
            self.assertNotIn(url, self.asked)

    def test_site_from_the_list(self):
        state, why = self.check({}, closed="example.org")
        self.assertEqual("closed", state)
        self.assertIn("https://example.org/terms", why)
        self.assertEqual([], self.asked)
        self.check({}, closed="jobs.example.org/private")
        self.assertEqual([SITE + "/robots.txt", SITE + "/jobs"], self.asked)

    def test_address_opened_by_the_site_itself(self):
        page = {SITE + "/robots.txt": (200, "User-agent: *\nDisallow: /"), SITE + "/jobs": (200, '{"total": 5}')}
        self.assertEqual("open", self.check(page, open="jobs.example.org/jobs", closed="example.org")[0])
        self.assertEqual([SITE + "/jobs"], self.asked)
        self.assertEqual("closed", self.check(page, SITE + "/other", open="jobs.example.org/jobs")[0])

    def test_not_an_address(self):
        for url in ("jobs.example.org", "https://[example.org/1", "https://", "file:///etc/hosts"):
            self.assertEqual("fail", self.check({}, url=url)[0])
            self.assertEqual([], self.asked)


class Net(unittest.TestCase):
    """Свой сайт на этом компьютере: что приходит от fetch."""

    @classmethod
    def setUpClass(cls):
        class Site(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code, head, body = {
                    "/packed": (200, {"Content-Encoding": "gzip"}, gzip.compress("Тестировщик".encode())),
                    "/strange": (200, {"Content-Encoding": "br"}, b"???"),
                    "/long": (200, {}, b"a" * 50),
                    "/moved": (308, {"Location": "/новое".encode().decode("latin-1")}, b""),
                    "/near": (302, {"Location": "/packed"}, b""),
                    "/wall": (202, {"x-amzn-waf-action": "challenge"}, b""),
                    "/wall-2": (405, {"x-amzn-waf-action": "captcha"}, b"<html>"),
                    "/wall-3": (503, {"cf-mitigated": "challenge"}, b"<html>"),
                }.get(self.path, (404, {}, b""))
                self.send_response(code)
                for name, value in {**head, "Content-Length": str(len(body))}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        cls.home = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_answers(self):
        self.assertEqual((200, "Тестировщик"), robots.fetch(self.home + "/packed"))
        self.assertEqual(0, robots.fetch(self.home + "/strange")[0])
        self.assertEqual((200, "a" * 50), robots.fetch(self.home + "/long", limit=50))
        self.assertEqual((200, "a" * 20 + robots.CUT), robots.fetch(self.home + "/long", limit=20))
        self.assertEqual((308, self.home + "/новое"), robots.fetch(self.home + "/moved"))
        self.assertEqual((302, self.home + "/packed"), robots.fetch(self.home + "/near"))
        self.assertEqual((404, ""), robots.fetch(self.home + "/none"))
        for page in ("/wall", "/wall-2", "/wall-3"):
            self.assertEqual((403, robots.ASKS), robots.fetch(self.home + page))


class Addresses(unittest.TestCase):
    def test_page_encoding(self):
        page = '<html><meta http-equiv="Content-Type" content="text/html; charset=windows-1251"><p>Тестировщик</p>'
        self.assertIn("Тестировщик", robots.decode(page.encode("cp1251")))
        self.assertIn("Тестировщик", robots.decode("Тестировщик".encode("cp1251"), "text/html; charset=windows-1251"))
        self.assertIn("Тестировщик", robots.decode("Тестировщик".encode(), "text/html"))
        self.assertIn("Тестировщик", robots.decode("Тестировщик".encode(), "text/html; charset=чушь"))

    def test_cyrillic_address(self):
        self.assertEqual("https://xn--e1afmkfd.xn--p1ai/%D0%B0?q=%D0%B1", robots.ascii_url("https://пример.рф/а?q=б"))
        self.assertEqual("https://a.org/%20x?q=a%20b", robots.ascii_url("https://a.org/%20x?q=a b"))


if __name__ == "__main__":
    unittest.main()
