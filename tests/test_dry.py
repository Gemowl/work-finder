"""Что выяснил пробный прогон: полные ответы API, проверка места через API, неизвестные требования."""
import json

from test_finder import PLACE, Base
import test_more
import cards  # noqa: E402
import pages  # noqa: E402
import report  # noqa: E402
import robots  # noqa: E402

JOB = "https://himalayas.app/companies/acme/jobs/tester-1?utm_source=api"
API = "https://himalayas.app/jobs/api/companies/acme/jobs/tester-1"


def md(search):
    return report.to_md(*report.compose(search, report.collect(search, "2026-12-28"), report.labels(search)))


class Answers(Base):
    def test_one_record_whole_and_every_country(self):
        countries = [f"Country{i}" for i in range(150)]
        jobs = [{"title": f"job-{i}x", "text": "word " * 1500 + "THE END", "locationRestrictions": countries,
                 "timezoneRestrictions": [], "pubDate": 1797007340, "id": 1797007340, "location": "Land, " * 100 + "Oman"} for i in range(8)]
        data = json.dumps({"jobs": jobs})
        many = pages.read(data, API)
        self.assertNotIn("THE END", many[0])
        for part in ("Country149", '"timezoneRestrictions": []', '"pubDate": "2026-12-11"', '"id": 1797007340', "Oman"):
            self.assertIn(part, many[0])
        self.assertIn("THE END", pages.read(data, API, find="job-3x")[0])
        self.assertIn("THE END", pages.read(json.dumps({"job": jobs[0]}), API)[0])
        self.assertIn("…ещё 20", pages.read(json.dumps([{"a": [{"b": i} for i in range(50)]}]), API)[0])

    def test_feed_record_whole(self):
        feed = "<rss>" + "".join(f"<item><title>t{i}</title><description>short</description>"
                                 f"<content:encoded>{'word ' * 1200}END</content:encoded></item>" for i in range(7)) + "</rss>"
        self.assertNotIn("END", pages.read(feed, API)[0])
        self.assertIn("END", pages.read(feed, API, find="t3")[0])

    def test_markup_and_second_label(self):
        job = {"@type": "JobPosting", "title": "QA", "applicantLocationRequirements": [{"name": f"Country{i}"} for i in range(60)],
               "jobLocation": {"address": {"streetAddress": "ул. Ленина, кв. 20", "addressLocality": "Омск"}},
               "baseSalary": {"currency": "RUB", "value": {"maxValue": 9.0, "minValue": 5}}}
        line = pages.posting_lines(f'<script type="application/ld+json">{json.dumps(job)}</script>', False)[0]
        for part in ("Country59", "Где: Омск", "RUB, 5, 9"):
            self.assertIn(part, line)
        self.assertEqual(["100 ₽ · Тестировщик | https://a.org/1"],
                         pages.links('<a href="/1">100 ₽</a><a href="/1">Тестировщик</a><a href="/1">Тестировщик</a>', "https://a.org/"))

    def test_requirements_apart_from_skills(self):
        search = self.start()
        self.put(search, "01", "found.jsonl", {**PLACE, "company": "Acme", "pay": "не указана", "skills": ["SQL"],
                                               "needs": {"Стаж 3 года": "yes", "Kafka": "unknown", "SQL": "part"}},
                 {**PLACE, "url": "https://example.org/2", "name": "QA", "company": "Beta", "fit": "no", "why": "ночью"})
        self.put(search, "01", "sources.jsonl", {"name": "Доска", "url": "https://example.org/s", "looked": "qa", "date": "2026-12-28", "every": 3})
        self.assertEqual(0, self.run_it("check", ".")[0])
        text = md(search)
        for part in ("Оплата: не указана", "неизвестно: Kafka", "(https://example.org/2) — Beta: ночью", "## Где смотреть дальше"):
            self.assertIn(part, text)
        self.assertIn("СКОРО 2026-12-31", self.run_it("due", ".")[1])
        cards.build(search, "2026-12-28")
        base = self.home / "cards"
        self.assertEqual(["SQL.md"], [p.name for p in (base / "Навыки").iterdir()])
        self.assertIn("- есть: Стаж 3 года", next((base / "Места").glob("*.md")).read_text(encoding="utf-8"))
        self.run_it("event", ".", "1", "declined")
        self.assertIn("мест 0", self.run_it("status", ".")[1])
        cards.build(search, "2026-12-28")
        self.assertNotIn("отказались;", (base / "Компании" / "Acme.md").read_text(encoding="utf-8"))


class Through(Base):
    setUp, opened = test_more.Closed.setUp, test_more.Closed.opened

    def test_closed_page_checked_in_api(self):
        search = self.start()
        self.rules.write_text(json.dumps({"closed": [{"site": "himalayas.app", "why": "x", "source": "y", "checked": "z"}],
                                          "open": [{"site": "himalayas.app/jobs/api", "why": "x", "source": "y", "checked": "z"}]}))
        self.answers[API] = (200, json.dumps({"job": {"description": "Требуется тестировщик"}}))
        self.put(search, "01", "found.jsonl", {**PLACE, "url": JOB})
        self.assertIn(API, self.run_it("quote", ".", "1")[1])
        self.assertIn("ЦИТАТА НА МЕСТЕ", self.run_it("quote", ".", "1")[1])
        self.assertEqual([API, API], self.opened())
        self.assertEqual("https://jobicy.com/api/jobs?jobId=123", robots.instead("https://jobicy.com/jobs/123-qa"))
        for other in ("https://himalayas.app/companies/acme", "https://himalayas.app/companies/../jobs/x", "https://example.org/jobs/123-qa"):
            self.assertEqual(other, robots.instead(other))

    def test_quote_says_how_to_reread(self):
        search = self.start()
        self.run_it("site", test_more.A, "open", "why=robots")
        self.put(search, "01", "found.jsonl", {**PLACE, "url": test_more.A + "/jobs", "quote": "Тестировщик в команду поиска"})
        self.assertIn("--chosen", self.run_it("quote", ".", "1")[1])

    def test_page_read_through_api(self):
        self.rules.write_text(json.dumps({"closed": [{"site": "himalayas.app", "why": "x", "source": "y", "checked": "z"}],
                                          "open": [{"site": "himalayas.app/jobs/api", "why": "x", "source": "y", "checked": "z"}]}))
        self.answers[API] = (200, json.dumps({"job": {"description": "Требуется тестировщик"}}))
        code, text = self.run_it("read", JOB)
        self.assertEqual(0, code, text)
        self.assertIn(API, text)
        self.assertEqual([API], self.opened())
        job = "acme/" + "-".join("a" * n for n in (8, 4, 4, 4, 12))
        for eu in ("", "eu."):
            self.assertEqual(f"https://api.{eu}lever.co/v0/postings/{job}", robots.instead(f"https://jobs.{eu}lever.co/{job}"))
        self.assertEqual("https://jobs.lever.co/acme", robots.instead("https://jobs.lever.co/acme"))
