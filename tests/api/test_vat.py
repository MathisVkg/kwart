"""Task 05: the VAT page. Its rows, totals and result always agree with the overview. Every name is invented."""

import random
import time
import unittest
from datetime import UTC, datetime

from sqlalchemy import insert, select

import test_overview as base
from kwart import app as api
from kwart.db import open_db
from kwart.models import AuditLog, Category, Contact, Entry, EntryLine

setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
SECTIONS = ("charged", "reverse", "deductible")


class VatTest(base.OverviewTest):
    def page(self, quarter=None):
        """The VAT page, after checking that everything on it adds up."""
        answer = self.client.get("/vat", params={"quarter": quarter} if quarter else {})
        self.assertEqual(answer.status_code, 200, answer.text)
        page = answer.json()
        for name in SECTIONS:
            self.assertEqual(sum(row["effect"] for row in page["sections"][name]["rows"]), page["vat"][name], name)
        self.assertEqual(sum(page["vat"][name] for name in SECTIONS), page["vat"]["balance"])
        figures = self.look(quarter)["figures"]
        self.assertEqual((page["vat"], page["vat"]["balance"]), (figures["vat"], -figures["vat_estimate"]))
        return page

    def rows(self, page, section, *names):
        return [tuple(row[name] for name in names) for row in page["sections"][section]["rows"]]

    def hints(self, quarter=None):
        return [(one["entry"], one["hint"]) for one in self.page(quarter)["hints"]]

    def looks_right(self, entry, hint, status=204):
        self.assertEqual(self.client.post("/vat/looks-right", json={"entry": entry, "hint": hint}).status_code, status)


class Sections(VatTest):
    def test_the_first_reference_case(self):
        for entry in base.CASES["quarters"][0]["entries"]:
            self.case(entry)
        page = self.page("2026-Q4")
        self.assertEqual(page["vat"], {"charged": -252000, "reverse": -10080, "deductible": 109095, "balance": -152985})
        self.assertEqual(self.rows(page, "charged", "name", "treatment", "net", "rate", "effect"), [("Meridian Facilities", "belgium", 1200000, 2100, -252000)])
        self.assertEqual(self.rows(page, "reverse", "net", "rate", "effect"), [(48000, 2100, -10080)])
        self.assertEqual(sorted(self.rows(page, "deductible", "category", "vat", "deductible", "effect")), [
            ("accountant", 18900, 10000, 18900), ("car_fuel", 30450, 5000, 15225), ("hardware", 46200, 10000, 46200),
            ("phone_internet", 5040, 10000, 5040), ("software", 10080, 10000, 10080), ("software", 13650, 10000, 13650)])
        self.assertEqual([page["sections"][name]["without"] for name in SECTIONS], [2, 0, 1])
        self.assertEqual(page["hints"], [])

    def test_the_second_reference_case(self):
        for entry in base.CASES["quarters"][1]["entries"]:
            self.case(entry)
        page = self.page("2026-Q4")
        self.assertEqual(page["vat"], {"charged": 0, "reverse": -1239, "deductible": 2264, "balance": 1025})
        self.assertEqual(sorted(self.rows(page, "reverse", "net", "effect")), [(1901, -399), (4000, -840)])
        self.assertEqual(sorted(self.rows(page, "deductible", "vat", "deductible", "effect")), [
            (-420, 5000, -210), (399, 10000, 399), (840, 7500, 630), (2889, 5000, 1445)])

    def test_several_rates_credit_notes_and_zero_percent(self):
        sale = self.add(direction="in", category="consulting", lines=[(10000, 2100, 2100, 0), (5000, 600, 300, 0), (700, 0, 0, 0)])
        self.add(direction="in", category="consulting", type="credit_note", lines=[(1000, 2100, 210, 0)])
        meal = self.add(category="other", lines=[(10000, 1200, 1200, 0), (2000, 2100, 420, 10000)])
        page = self.page()
        self.assertEqual(self.rows(page, "charged", "entry", "net", "rate", "effect"), [
            (sale + 1, -1000, 2100, 210), (sale, 10000, 2100, -2100), (sale, 5000, 600, -300)])
        self.assertEqual(self.rows(page, "deductible", "entry", "vat", "deductible", "effect"), [(meal, 1200, 0, 0), (meal, 420, 10000, 420)])
        self.assertEqual((page["sections"]["charged"]["entries"], page["sections"]["charged"]["without"]), (2, 0))

    def test_whatever_is_entered_it_adds_up(self):
        chance = random.Random(5)
        treatments = ("belgium", "reverse_charge_eu", "outside_eu", "exempt")
        for _ in range(60):
            lines = [(net := chance.randrange(1, 99999), rate := chance.choice((0, 600, 1200, 2100)), base.share(net, rate) * chance.choice((0, 1)), chance.choice((0, 3333, 5000, 10000)))
                     for _ in range(chance.randrange(1, 4))]
            self.add(direction=chance.choice(("in", "out")), type=chance.choice(("invoice", "invoice", "credit_note")), vat_treatment=chance.choice(treatments), lines=lines)
        page = self.page()
        self.assertTrue(all(page["sections"][name]["rows"] for name in SECTIONS))

    def test_entries_without_vat_and_their_link(self):
        sale = self.add(direction="in", category="consulting", vat_treatment="outside_eu", lines=[(10000, 0, 0, 0)])
        self.income("2026-12-02")
        abroad = self.add(name="Fictif Cloud", vat_treatment="reverse_charge_eu", lines=[(5000, 0, 0, 10000)])
        insurance = self.add(vat_treatment="exempt", lines=[(5000, 0, 0, 0)])
        self.expense("2026-12-03")
        self.expense("2026-07-03", vat_treatment="exempt")   # another quarter
        page = self.page()
        self.assertEqual([page["sections"][name]["without"] for name in SECTIONS], [1, 1, 2])
        for name, expected in zip(SECTIONS, ([sale], [abroad], [insurance, abroad])):
            found = self.find(start="2026-10-01", end="2026-12-31", no_vat=name)
            self.assertEqual([one["id"] for one in found["entries"]], expected, name)

    def test_quarters_that_can_be_opened(self):
        self.now = datetime(2026, 8, 5, 12, tzinfo=UTC)
        self.assertEqual({k: self.page()[k] for k in ("quarter", "current", "previous", "next", "empty", "count", "latest")},
                         {"quarter": "2026-Q3", "current": True, "previous": "2026-Q2", "next": None, "empty": True, "count": 0, "latest": None})
        self.income("2024-05-05")
        self.assertEqual([(p := self.page(key))["previous"] and p["previous"] for key in ("2026-Q1", "2024-Q1")], ["2024-Q4", None])
        self.assertEqual([self.page(key)["next"] for key in ("2024-Q4", "2026-Q1", "2026-Q2", "2026-Q3")], ["2026-Q1", "2026-Q2", "2026-Q3", None])
        self.assertEqual(self.page("2027-Q3")["quarter"], "2026-Q3")   # not started: the current one
        self.assertEqual((self.page()["empty"], self.page()["latest"]), (True, "2024-Q2"))
        for wrong in ("2026", "2026-Q5", "x"):
            self.assertEqual(self.client.get("/vat", params={"quarter": wrong}).status_code, 422)

    def test_deleted_entries_count_nowhere(self):
        self.delete(self.expense("2026-12-02"))
        self.assertEqual((self.page()["vat"]["balance"], self.page()["empty"]), (0, True))


class Hints(VatTest):
    def test_each_appears_is_hidden_and_comes_back(self):
        lines = {"no_vat": [(10000, 0, 0, 10000)], "nothing_deducted": [(10000, 2100, 2100, 0)], "charged_abroad": [(10000, 2100, 2100, 0)]}
        for hint, wrong in lines.items():
            with self.subTest(hint):
                about = {"direction": "in", "category": "consulting", "vat_treatment": "reverse_charge_eu"} if hint == "charged_abroad" else {"category": "hardware"}
                number = self.add(name=hint, lines=wrong, **about)
                before = self.page()
                self.assertEqual([(one["entry"], one["hint"], one["name"]) for one in before["hints"]], [(number, hint, hint)])
                self.looks_right(number, hint)
                self.looks_right(number, hint)   # twice changes nothing
                self.assertEqual((self.hints(), self.page()["vat"]), ([], before["vat"]))
                self.change(number, name=hint, lines=wrong, **about)   # saved without a change
                self.client.put(f"/entries/{number}/paid", json={"paid_date": "2026-12-02"})
                self.assertEqual(self.hints(), [])
                self.change(number, name=hint, lines=wrong, note="x", paid_date="2026-12-02", **about)
                self.assertEqual(self.hints(), [(number, hint)])
                self.delete(number)
                self.assertEqual(self.hints(), [])
                self.looks_right(number, hint, 404)

    def test_not_shown_when_nothing_is_odd(self):
        self.expense("2026-12-01")
        self.income("2026-12-01")
        self.add(category="insurance", lines=[(10000, 2100, 2100, 0)])   # 0% is the default there
        self.add(vat_treatment="exempt", lines=[(10000, 0, 0, 0)])
        self.add(vat_treatment="outside_eu", lines=[(10000, 2100, 0, 10000)])
        self.add(direction="in", category="consulting", vat_treatment="outside_eu", lines=[(10000, 0, 0, 0)])
        self.assertEqual(self.hints(), [])

    def test_after_correcting_the_category(self):
        """What happened in the first trial: a wrong category, and nothing deducted."""
        number = self.add(category="hardware", lines=[(10000, 2100, 2100, 0)])
        self.assertEqual(self.hints(), [(number, "nothing_deducted")])
        self.change(number, category="hardware", lines=[(10000, 2100, 2100, 10000)])
        self.assertEqual((self.hints(), self.page()["vat"]["balance"]), ([], 2100))

    def test_hiding_is_logged_without_details(self):
        number = self.add(lines=[(10000, 0, 0, 10000)])
        self.looks_right(number, "no_vat")
        self.assertEqual(self.log()[-1], ("vat_hint_seen", None))
        self.looks_right(number, "something", 422)


class Limits(VatTest):
    def test_signed_in_only(self):
        api.app.dependency_overrides.clear()
        for method, path in (("GET", "/vat"), ("GET", "/vat?quarter=2026-Q4"), ("POST", "/vat/looks-right")):
            self.assertEqual(self.client.request(method, path).status_code, 401, path)

    def test_two_thousand_entries(self):
        with open_db() as db:
            category = db.scalar(select(Category.id).where(Category.key == "hardware"))
            contacts = [db.scalar(insert(Contact).values(name=f"Fictif {i}", name_hash=bytes([i]) * 32).returning(Contact.id)) for i in range(100)]
            ids = db.scalars(insert(Entry).returning(Entry.id), [
                {"direction": ("in", "out", "out")[i % 3], "type": "invoice", "contact_id": contacts[i % 100], "category_id": category, "source": "manual",
                 "invoice_date": datetime(2026, 1 + i % 12, 1 + i % 28).date(), "vat_treatment": ("belgium", "outside_eu")[i % 6 == 1]} for i in range(2000)]).all()
            db.execute(insert(EntryLine), [{"entry_id": one, "net_cents": 10000 + one, "vat_rate_bp": 2100, "vat_cents": 2100, "deductible_bp": 5000} for one in ids])
            db.commit()
        self.client.get("/vat")
        taken = []
        for quarter in ("2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4") * 3:
            started = time.perf_counter()
            self.assertGreater(len(self.client.get("/vat", params={"quarter": quarter}).json()["sections"]["deductible"]["rows"]), 200)
            taken.append(time.perf_counter() - started)
        print(f"\nVAT page with 2,000 entries: {max(taken) * 1000:.0f} ms at most")
        self.assertLess(max(taken), 0.5)


if __name__ == "__main__":
    unittest.main()
