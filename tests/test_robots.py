import json
import sys
import tempfile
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
        self.assertFalse(robots.allowed([("disallow", "/*?q=")], "/search?q=driver"))
        self.assertTrue(robots.allowed([("disallow", "/*.pdf$")], "/a.pdf?x=1"))
        self.assertFalse(robots.allowed([("disallow", "/*.pdf$")], "/a.pdf"))

    def test_cyrillic_paths(self):
        self.assertFalse(robots.allowed([("disallow", "/%D1%80%D0%B0%D0%B1%D0%BE%D1%82%D0%B0")], "/работа/1"))

    def test_neighbours_share_rules(self):
        text = "User-agent: GPTBot\nUser-agent: ClaudeBot/1.0\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
        self.assertIn("claudebot", robots.by_text(text, SITE + "/a", "claude"))
        self.assertIn("gptbot", robots.by_text(text, SITE + "/a", "openai"))
        self.assertEqual("", robots.by_text(text.replace("Disallow: /", "Disallow: /private"), SITE + "/a", "all"))

    def test_named_group_replaces_common_one(self):
        text = "User-agent: *\nDisallow: /\n\nUser-agent: Claude-User\nAllow: /\n"
        self.assertEqual("", robots.by_text(text, SITE + "/a", "claude"))
        self.assertIn("для всех программ", robots.by_text(text, SITE + "/a", "openai"))

    def test_ai_input_signal(self):
        text = "User-agent: *\nContent-Signal: search=yes, ai-input=no\nAllow: /\n"
        self.assertIn("ai-input", robots.by_text(text, SITE + "/a", "all"))
        self.assertEqual("", robots.by_text(text.replace("ai-input=no", "ai-train=no"), SITE + "/a", "all"))


class Verdicts(unittest.TestCase):
    def check(self, answers, url=SITE + "/jobs", visit=True, **rules):
        """answers: адрес -> (код, текст)."""
        self.asked = []

        def get(address, any_host=False):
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
        self.assertEqual("fail", self.check({SITE + "/robots.txt": (0, "timeout")})[0])
        self.assertEqual("fail", self.check({SITE + "/jobs": (404, "")})[0])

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
        self.assertEqual("fail", self.check({}, url="jobs.example.org")[0])


class Addresses(unittest.TestCase):
    def test_page_encoding(self):
        page = '<html><meta http-equiv="Content-Type" content="text/html; charset=windows-1251"><p>Водитель</p>'
        self.assertIn("Водитель", robots.decode(page.encode("cp1251")))
        self.assertIn("Водитель", robots.decode("Водитель".encode("cp1251"), "text/html; charset=windows-1251"))
        self.assertIn("Водитель", robots.decode("Водитель".encode(), "text/html"))
        self.assertIn("Водитель", robots.decode("Водитель".encode(), "text/html; charset=чушь"))

    def test_cyrillic_address(self):
        self.assertEqual("https://xn--e1afmkfd.xn--p1ai/%D0%B0?q=%D0%B1", robots.ascii_url("https://пример.рф/а?q=б"))
        self.assertEqual("https://a.org/%20x?q=a%20b", robots.ascii_url("https://a.org/%20x?q=a b"))


if __name__ == "__main__":
    unittest.main()
