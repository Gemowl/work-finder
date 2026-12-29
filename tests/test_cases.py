"""Случаи для обмена из tests/cases: здесь они переводятся на язык нашей программы."""
import json
import unittest

from test_finder import PLACE, ROOT, Base
import draft
import events
import pages
import report
import robots


def one_answer(t, i):
    return events.count([[{"event": e} for e in i["events"]]])


def sent_after_deadline(t, i):
    search = t.start()
    t.put(search, "01", "found.jsonl", {**PLACE, "deadline": i["deadline"]})
    before = bool(report.collect(search, i["today"])["places"])
    for e in i["events"]:
        t.run_it("event", ".", PLACE["url"], e)
    return {"active": bool(report.collect(search, i["today"])["places"]), "active_without_events": before}


def markup_only(t, i):
    checker = robots.Checker(get=lambda url, **o: (200, i["html"]) if url == i["url"] else (404, ""), sleep=lambda s: None)
    t.text = "\n".join(pages.read(i["html"], i["url"]))
    words = [w for w in t.expect["contains"] if w in t.text]
    return {"readable": checker.page(i["url"])[0] == "open", "contains": words}


def word_start(t, i):
    return {k: len(draft.phrases(i[k], i["phrases"])) for k in ("clean", "dirty")}


def same_board(t, i):
    checker = robots.Checker(get=lambda url, **o: (404, ""), sleep=lambda s: None)
    return {"restricted": all(checker.rule(u)[0] == "closed" for u in i["urls"])}


class Cases(Base):
    def test_every_case(self):
        files = sorted((ROOT / "tests" / "cases").glob("*.json"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path.name):
                case = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual({"title", "why", "input", "expect"}, set(case))
                run = globals().get(path.stem.split("-", 1)[1].replace("-", "_"))
                self.assertTrue(run, f"для случая {path.name} нет проверки")
                self.expect = case["expect"]
                self.assertEqual(case["expect"], run(self, case["input"]))
