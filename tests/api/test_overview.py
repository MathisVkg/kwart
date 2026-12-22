"""Task 04: the calculations of spec 5 and what the overview shows. Every name is invented."""

import json
import time
import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from sqlalchemy import insert, select

import samples
import test_entries as base
from kwart import app as api, entries
from kwart.db import open_db
from kwart.figures import Quarter, quarter_figures, share, vat_of_line
from kwart.models import AuditLog, Category, Contact, Entry, EntryLine, User

setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
CASES = json.loads((Path(__file__).parent / "vat-cases.json").read_text("utf-8"))
START = {"in": 0, "out": 0, "vat_due": 0, "vat_deductible": 0, "vat_estimate": 0, "kept": 0}


class OverviewTest(base.EntryTest):
    def look(self, quarter=None):
        answer = self.client.get("/overview", params={"quarter": quarter} if quarter else {})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def figures(self, quarter=None, *names):
        found = self.look(quarter)["figures"]
        return {name: found[name] for name in names or START}

    def income(self, day, net=10000, **changes):
        return self.add(direction="in", category="consulting", invoice_date=day, lines=[(net, 2100, share(net, 2100), 0)], **changes)

    def expense(self, day, net=10000, **changes):
        return self.add(invoice_date=day, lines=[(net, 2100, share(net, 2100), 10000)], **changes)

    def case(self, entry, **changes):
        """An entry of the shared cases, typed as the form sends it: a credit note in positive amounts."""
        return self.add(name=entry["name"], direction=entry["direction"], category=entry.get("category", "other"), type=entry.get("type", "invoice"),
                        invoice_date=entry["date"], vat_treatment=entry["treatment"],
                        lines=[(abs(net), rate, abs(vat), part) for net, rate, vat, part in entry["lines"]], **changes)


class Sums(OverviewTest):
    def test_every_treatment_as_in_the_browser(self):
        self.assertGreater(len(CASES["entries"]), 20)
        for case in CASES["entries"]:
            with self.subTest(case["name"]):
                found = [vat_of_line(case["direction"], case["treatment"], *line) for line in case["lines"]]
                self.assertEqual((sum(due for due, _ in found), sum(back for _, back in found)), (case["due"], case["deducted"]))
                self.assertEqual(sum(net + vat for net, _, vat, _ in case["lines"]), case["total"])

    def test_halves_go_away_from_zero(self):
        self.assertEqual((share(2889, 5000), share(-2889, 5000)), (1445, -1445))
        for bp in (0, 1, 600, 1200, 2100, 3333, 5000, 7500, 9999, 10000):
            for cents in range(0, 3001):
                exact = int((Decimal(cents) * bp / 10000).quantize(Decimal(1), ROUND_HALF_UP))
                self.assertEqual((share(cents, bp), share(-cents, bp)), (exact, -exact), f"{cents} x {bp}")

    def test_both_reference_cases(self):
        for case in CASES["quarters"]:
            with self.subTest(case["name"]):
                numbers = [self.case(entry) for entry in case["entries"]]
                self.assertEqual(self.figures("2026-Q4", *case["expected"]), case["expected"])
                for number in numbers:
                    self.delete(number)
                self.assertEqual(self.figures("2026-Q4"), START)

    def test_months_categories_and_unpaid_of_the_reference_case(self):
        for entry in CASES["quarters"][0]["entries"]:
            self.case(entry, paid_date=None if entry["name"] in ("Lumen Projects", "Fictif Cloud") else "2026-12-20")
        found = self.look()["figures"]
        self.assertEqual(found["months"], [
            {"month": "2026-10-01", "in": 1452000, "out": 175450}, {"month": "2026-11-01", "in": 960000, "out": 266200 + 78650 + 68000},
            {"month": "2026-12-01", "in": 640000, "out": 48000 + 108900 + 29040}])
        self.assertEqual([(c["key"], c["total"]) for c in found["categories"]], [
            ("hardware", 266200), ("car_fuel", 175450), ("software", 126650), ("accountant", 108900), ("insurance", 68000), ("phone_internet", 29040)])
        self.assertEqual((found["to_receive"], found["to_pay"], found["unpaid_in"], found["unpaid_out"]), (640000, 48000, 640000, 48000))

    def test_an_invoice_and_its_credit_note_give_exactly_zero(self):
        for case in CASES["entries"]:
            lines = [(abs(net), rate, abs(vat), part) for net, rate, vat, part in case["lines"]]
            for kind in ("invoice", "credit_note"):
                self.add(direction=case["direction"], type=kind, vat_treatment=case["treatment"], lines=lines)
        found = self.look()["figures"]
        self.assertEqual({name: found[name] for name in START}, START)
        self.assertEqual((found["to_pay"], found["to_receive"], [c["total"] for c in found["categories"]]), (0, 0, [0]))
        self.assertTrue(all(month["in"] == month["out"] == 0 for month in found["months"]))

    def test_credit_notes_on_both_sides(self):
        self.income("2026-10-05", 100000)
        self.income("2026-11-05", 20000, type="credit_note")
        self.expense("2026-10-05", 50000)
        self.expense("2026-11-05", 10000, type="credit_note")
        self.assertEqual(self.figures(), {"in": 96800, "out": 48400, "vat_due": 16800, "vat_deductible": 8400, "vat_estimate": 8400, "kept": 40000})
        self.assertEqual(self.look()["figures"]["months"][1], {"month": "2026-11-01", "in": -24200, "out": -12100})

    def test_a_credit_note_that_is_alone_is_money_the_other_way(self):
        self.expense("2026-11-05", 10000, type="credit_note")
        self.assertEqual(self.figures(None, "to_pay", "to_receive", "unpaid_out"), {"to_pay": 0, "to_receive": 12100, "unpaid_out": -12100})
        self.income("2026-11-05", 1000, type="credit_note")
        self.assertEqual(self.figures(None, "to_pay", "to_receive"), {"to_pay": 1210, "to_receive": 12100})

    def test_only_income_only_expenses_nothing(self):
        self.assertEqual(self.figures(), START)
        self.income("2026-10-05")
        self.assertEqual(self.figures(), START | {"in": 12100, "vat_due": 2100, "vat_estimate": 2100, "kept": 10000})
        self.expense("2026-07-05")
        self.assertEqual(self.figures("2026-Q3"), START | {"out": 12100, "vat_deductible": 2100, "vat_estimate": -2100, "kept": -10000})

    def test_very_large_amounts(self):
        for _ in range(3):
            self.income("2026-10-05", 80_000_000_000)
        self.assertEqual(self.figures(None, "in", "vat_estimate", "kept"), {"in": 3 * 96_800_000_000, "vat_estimate": 3 * 16_800_000_000, "kept": 240_000_000_000})


class Quarters(OverviewTest):
    def test_the_invoice_date_decides(self):
        for day, net in (("2026-09-30", 100), ("2026-10-01", 1000), ("2026-12-31", 10000), ("2027-01-01", 100000)):
            self.add(invoice_date=day, vat_treatment="exempt", lines=[(net, 0, 0, 0)], due_date="2026-01-01", paid_date="2026-05-05")
        self.now = datetime(2027, 1, 15, 12, tzinfo=UTC)
        self.assertEqual([self.figures(key, "out")["out"] for key in ("2026-Q3", "2026-Q4", "2027-Q1")], [100, 11000, 100000])

    def test_quarters(self):
        self.assertEqual([(q.key, q.start.isoformat(), q.end.isoformat(), q.due.isoformat()) for q in (Quarter(2026, n) for n in (1, 2, 3, 4))], [
            ("2026-Q1", "2026-01-01", "2026-03-31", "2026-04-25"), ("2026-Q2", "2026-04-01", "2026-06-30", "2026-07-25"),
            ("2026-Q3", "2026-07-01", "2026-09-30", "2026-10-25"), ("2026-Q4", "2026-10-01", "2026-12-31", "2027-01-25")])
        day = date(2023, 12, 1)
        while (day := day + timedelta(days=1)) < date(2029, 1, 1):
            quarter = Quarter.of(day)
            self.assertTrue(quarter.start <= day <= quarter.end)
            self.assertEqual((Quarter.parse(quarter.key), quarter.beside(5).beside(-5)), (quarter, quarter))

    def test_today_is_the_date_in_brussels(self):
        for moment, day, quarter in (
            ("2026-09-30T21:59:59", "2026-09-30", "2026-Q3"), ("2026-09-30T22:00:00", "2026-10-01", "2026-Q4"),   # summer time: two hours ahead
            ("2026-12-31T22:59:59", "2026-12-31", "2026-Q4"), ("2026-12-31T23:00:00", "2027-01-01", "2027-Q1"),   # winter time: one hour
            ("2026-03-28T22:59:59", "2026-03-28", "2026-Q1"), ("2026-03-28T23:00:00", "2026-03-29", "2026-Q1"),   # the clock goes forward that night
            ("2026-03-29T21:59:59", "2026-03-29", "2026-Q1"), ("2026-03-29T22:00:00", "2026-03-30", "2026-Q1"),
            ("2026-10-24T21:59:59", "2026-10-24", "2026-Q4"), ("2026-10-24T22:00:00", "2026-10-25", "2026-Q4"),   # and back
            ("2026-10-25T22:59:59", "2026-10-25", "2026-Q4"), ("2026-10-25T23:00:00", "2026-10-26", "2026-Q4"),
        ):
            self.now = datetime.fromisoformat(moment).replace(tzinfo=UTC)
            found = self.look()
            self.assertEqual((found["today"], found["quarter"], found["current"]), (day, quarter, True), moment)

    def test_only_the_reminder_has_a_date(self):
        found = self.look("2026-Q4")
        self.assertFalse({"due", "days_left"} & set(found))   # Kwart is not the official return

    def test_days_that_have_passed(self):
        for day, passed in ((datetime(2026, 10, 1), 0), (datetime(2026, 10, 26), 25), (datetime(2026, 12, 22), 82), (datetime(2027, 1, 1), 92), (datetime(2027, 8, 1), 92)):
            self.now = day.replace(hour=12, tzinfo=UTC)
            found = self.look("2026-Q4")
            self.assertEqual((found["days_passed"], found["days"]), (passed, 92))

    def test_only_quarters_that_started(self):
        self.now = datetime(2026, 5, 5, 12, tzinfo=UTC)
        self.assertEqual([q["started"] for q in self.look()["quarters"]], [True, True, False, False])
        self.assertEqual((self.look("2026-Q3")["quarter"], self.look("2030-Q1")["quarter"]), ("2026-Q2", "2026-Q2"))
        for wrong in ("2026-Q5", "2026", "x", "1999-Q1", "2026-Q4 "):
            self.assertEqual(self.client.get("/overview", params={"quarter": wrong}).status_code, 422, wrong)

    def test_other_years(self):
        self.assertEqual(self.look()["years"], {"previous": None, "next": None})
        self.expense("2024-02-01")
        self.expense("2027-02-01")   # typed ahead: that year hasn't started
        self.assertEqual(self.look("2026-Q2")["years"], {"previous": {"year": 2024, "quarter": "2024-Q2"}, "next": None})
        self.now = datetime(2026, 5, 5, 12, tzinfo=UTC)
        self.assertEqual(self.look("2024-Q4")["years"], {"previous": None, "next": {"year": 2026, "quarter": "2026-Q2"}})   # the current year, though it's empty

    def test_empty(self):
        found = self.look()
        self.assertEqual((found["count"], found["empty"], found["latest"], found["vat_return"], found["documents"]), (0, True, None, None, 0))
        self.expense("2027-02-01")
        self.assertEqual((self.look()["count"], self.look()["latest"]), (1, None))
        self.expense("2025-05-01")
        self.assertEqual((self.look()["empty"], self.look()["latest"], self.look("2025-Q2")["empty"]), (True, "2025-Q2", False))


class StartDateTest(OverviewTest):
    def setUp(self):
        super().setUp()
        with open_db() as db:
            db.add(User(id=1, email="someone@example.test", password_hash="-", totp_secret="-"))
            db.commit()

    def start(self, day, status=204):
        answer = self.client.put("/me/start-date", json={"start_date": day})
        self.assertEqual(answer.status_code, status, answer.text)

    def at(self, *day):
        self.now = datetime(*day, 12, tzinfo=UTC)
        return (self.look()["vat_return"] or {}).get("quarter")


class StartDate(StartDateTest):
    """Spec 5.6."""

    def test_the_reminder(self):
        self.start("2027-01-01")
        for day in (1, 25, 26):
            self.assertIsNone(self.at(2027, 1, day))   # the quarter before Kwart is used
        self.expense("2026-11-05")
        for day in (1, 25, 26):
            self.assertIsNone(self.at(2027, 1, day))   # with entries too
        self.assertIsNone(self.at(2027, 3, 31))
        self.assertEqual(self.at(2027, 4, 1), "2027-Q1")   # a return is due without entries too
        self.assertEqual(self.look()["vat_return"], {"quarter": "2027-Q1", "balance": 0, "due": "2027-04-25"})
        self.income("2027-02-05")
        self.assertEqual((self.at(2027, 4, 1), self.look()["vat_return"]["balance"]), ("2027-Q1", -2100))
        self.assertEqual((self.at(2027, 4, 25), self.at(2027, 4, 26)), ("2027-Q1", None))

    def test_empty_future_today_past(self):
        self.assertIsNone(self.at(2027, 1, 10))   # empty, and nothing entered
        self.expense("2026-11-05")
        self.assertEqual(self.at(2027, 1, 10), "2026-Q4")
        for start, expected in (("2028-01-01", None), ("2027-01-10", None), ("2027-01-01", None), ("2026-12-31", "2026-Q4"), ("2025-01-01", "2026-Q4"), (None, "2026-Q4")):
            self.start(start)
            self.assertEqual(self.at(2027, 1, 10), expected, start)

    def test_the_quarter_in_which_it_starts_counts(self):
        self.start("2027-02-15")
        self.assertEqual((self.at(2027, 1, 10), self.at(2027, 4, 10)), (None, "2027-Q1"))

    def test_only_quarters_with_entries_open_before_it(self):
        self.now = datetime(2027, 4, 10, 12, tzinfo=UTC)
        self.start("2027-01-01")
        self.expense("2026-11-05", net=10000)
        found = self.look("2026-Q4")
        self.assertEqual((found["quarter"], found["figures"]["vat_estimate"]), ("2026-Q4", -2100))   # it counts where it belongs
        self.assertEqual([q["open"] for q in found["quarters"]], [False, False, False, True])
        self.assertEqual([q["open"] for q in self.look()["quarters"]], [True, True, False, False])
        self.assertEqual(self.look("2026-Q2")["quarter"], "2027-Q2")   # empty, and from before
        self.assertEqual(self.client.get("/vat", params={"quarter": "2026-Q4"}).json()["quarter"], "2026-Q4")
        self.assertEqual(self.client.get("/vat", params={"quarter": "2026-Q3"}).json()["quarter"], "2027-Q2")
        self.assertEqual(self.client.get("/vat", params={"quarter": "2026-Q4"}).json()["previous"], None)
        self.start(None)
        self.assertEqual(self.look("2026-Q2")["quarter"], "2026-Q2")

    def test_it_changes_no_entry_and_is_logged_without_its_date(self):
        number = self.expense("2026-11-05")
        before = self.client.get(f"/entries/{number}").json()
        for start in ("2027-01-01", "2027-01-01", None):
            self.start(start)
        self.assertEqual(self.client.get(f"/entries/{number}").json(), before)
        with open_db() as db:
            self.assertEqual([(one.event, one.record_id, one.fields) for one in db.scalars(select(AuditLog).where(AuditLog.event == "start_date_changed"))], [("start_date_changed", None, None)] * 2)
        for wrong in ("tomorrow", "1899-01-01", "2027-02-30"):
            self.start(wrong, 422)


class Reminders(OverviewTest):
    def at(self, *day):
        self.now = datetime(*day, 12, tzinfo=UTC)
        return self.look()["vat_return"]

    def test_vat_return(self):
        for entry in CASES["quarters"][0]["entries"]:
            self.case(entry)
        self.assertIsNone(self.at(2026, 12, 31))
        self.assertEqual(self.at(2027, 1, 1), {"quarter": "2026-Q4", "balance": -152985, "due": "2027-01-25"})
        self.assertEqual(self.at(2027, 1, 13)["due"], "2027-01-25")
        self.assertEqual(self.at(2027, 1, 25)["due"], "2027-01-25")
        self.assertIsNone(self.at(2027, 1, 26))
        self.at(2027, 1, 13)
        for _ in range(2):   # twice does no harm
            self.assertEqual(self.client.post("/overview/vat-return", json={"quarter": "2026-Q4"}).status_code, 204)
        self.assertIsNone(self.look()["vat_return"])
        self.assertIsNone(self.look("2026-Q4")["vat_return"])
        self.assertEqual(self.look("2026-Q4")["figures"]["vat_estimate"], 152985)
        self.assertIsNone(self.at(2027, 3, 31))
        self.assertIsNone(self.at(2027, 4, 1))   # nothing in that quarter, and no start date
        with open_db() as db:
            self.assertEqual(len(list(db.scalars(select(AuditLog.id).where(AuditLog.event == "vat_reminder_done")))), 1)

    def test_it_starts_at_midnight_in_brussels(self):
        self.expense("2026-10-05")
        self.now = datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC)
        self.assertIsNone(self.look()["vat_return"])
        self.now += timedelta(seconds=1)
        self.assertEqual(self.look()["vat_return"]["quarter"], "2026-Q4")
        self.now = datetime(2027, 1, 25, 22, 59, 59, tzinfo=UTC)
        self.assertEqual(self.look()["vat_return"]["quarter"], "2026-Q4")
        self.now += timedelta(seconds=1)
        self.assertIsNone(self.look()["vat_return"])

    def test_only_a_quarter_that_ended_can_be_done(self):
        self.assertEqual(self.client.post("/overview/vat-return", json={"quarter": "2026-Q4"}).status_code, 422)
        self.assertEqual(self.client.post("/overview/vat-return", json={"quarter": "anything"}).status_code, 422)

    def test_documents_that_wait(self):
        self.upload(samples.sample_1())
        self.upload(samples.sample_6(), "a.xml")
        self.assertEqual(self.look()["documents"], 2)
        self.now += timedelta(hours=25)
        self.assertEqual(self.look()["documents"], 0)


class Unpaid(OverviewTest):
    def test_order_and_how_many_more(self):
        self.add(name="Without a date", invoice_date="2026-01-05")
        self.add(name="Later", due_date="2027-01-10")
        self.add(name="Paid", due_date="2026-01-01", paid_date="2026-01-01")
        self.add(name="Soon", direction="in", category="consulting", due_date="2026-12-21")   # today: not overdue yet
        self.add(name="Old", invoice_date="2025-02-01", due_date="2025-03-01")
        self.delete(self.add(name="Deleted", due_date="2025-01-01"))
        found = self.look()["open"]
        self.assertEqual([(e["name"], e["payment"]["status"]) for e in found["entries"]], [("Old", "overdue"), ("Soon", "expected"), ("Later", "due"), ("Without a date", "unpaid")])
        self.assertEqual(found["more"], 0)
        self.add(name="Credit", type="credit_note", due_date="2026-12-01")
        for quarter in (None, "2026-Q1"):   # the same for every quarter
            found = self.look(quarter)["open"]
            self.assertEqual([e["name"] for e in found["entries"]], ["Old", "Credit", "Soon", "Later"])
            self.assertEqual((found["more"], found["entries"][1]["total"]), (1, -49900))
        self.assertEqual(len(self.find(show="unpaid")["entries"]), 5)   # what "and 1 more" opens


class Changes(OverviewTest):
    def test_a_change_shows_at_once(self):
        number = self.expense("2026-11-05")
        before = self.look()
        self.assertEqual(before["figures"]["kept"], -10000)
        self.delete(number)
        gone = self.look()
        self.assertEqual((gone["count"], gone["empty"], gone["latest"], gone["open"], gone["figures"]["categories"], gone["figures"]["to_pay"]), (0, True, None, {"entries": [], "more": 0}, [], 0))
        self.assertEqual({name: gone["figures"][name] for name in START}, START)
        self.client.post(f"/entries/{number}/restore", json={})
        self.assertEqual(self.look(), before)
        self.change(number, invoice_date="2026-08-05", category="hardware", lines=[(20000, 600, 1200, 5000)])
        self.assertEqual(self.figures(), START)
        self.assertEqual(self.figures("2026-Q3"), START | {"out": 21200, "vat_deductible": 600, "vat_estimate": -600, "kept": -20600})
        self.client.put(f"/entries/{number}/paid", json={"paid_date": "2026-12-01"})
        self.assertEqual((self.figures("2026-Q3", "to_pay"), self.look()["open"]["entries"]), ({"to_pay": 0}, []))

    def test_two_thousand_entries(self):
        with open_db() as db:
            category = db.scalar(select(Category.id).where(Category.key == "software"))
            people = [Contact(name=f"Fictif {i}", name_hash=entries.hash_name(f"Fictif {i}")) for i in range(200)]
            db.add_all(people)
            db.flush()
            ids = list(db.scalars(insert(Entry).returning(Entry.id), [{
                "direction": "out" if i % 3 else "in", "type": "invoice", "contact_id": people[i % 200].id, "category_id": category,
                "invoice_date": date(2026, 1, 1) + timedelta(days=i % 365), "vat_treatment": "belgium", "source": "manual"} for i in range(2000)]))
            db.execute(insert(EntryLine), [{"entry_id": n, "net_cents": 10000, "vat_rate_bp": 2100, "vat_cents": 2100, "deductible_bp": 10000} for n in ids for _ in range(2)])
            db.commit()
        found, slowest = 0, 0
        for quarter in ("2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4"):
            started = time.perf_counter()
            figures = self.look(quarter)["figures"]
            slowest = max(slowest, time.perf_counter() - started)
            found += figures["in"] + figures["out"]
        self.assertEqual(found, 2000 * 24200)
        print(f"\n2,000 entries, overview: {slowest * 1000:.0f} ms", end="")
        self.assertLess(slowest, 0.5)


class Private(OverviewTest):
    def test_signed_out(self):
        self.expense("2026-11-05")
        api.app.dependency_overrides.clear()
        for method, path in (("GET", "/overview"), ("GET", "/overview?quarter=2026-Q4"), ("POST", "/overview/vat-return")):
            answer = self.client.request(method, path)
            self.assertEqual((answer.status_code, answer.json()), (401, {"detail": "signed out"}), path)


if __name__ == "__main__":
    unittest.main()
