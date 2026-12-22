"""Task 03: entries by hand, corrections, the list and its search, deleting and restoring. Every name is invented."""

import contextlib
import io
import sys
import time
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(Path(__file__).parent)]

from sqlalchemy import insert, select, text, update  # noqa: E402

import samples  # noqa: E402
import test_documents as base  # noqa: E402
from kwart import app as api, entries, jobs  # noqa: E402
from kwart.db import engine, open_db  # noqa: E402
from kwart.extraction.readers import read  # noqa: E402
from kwart.extraction.rules import paid_on_the_spot, says_paid_at_once  # noqa: E402
from kwart.models import AuditLog, Category, Contact, Entry, EntryLine, ExtractionStat  # noqa: E402

setUpModule, tearDownModule = base.setUpModule, base.tearDownModule
HALDEN = "BE" + samples.S1


class EntryTest(base.DocumentTest):
    def new(self, **changes):
        """The example of the task: 499,00 at 21%, half of it deductible."""
        lines = changes.pop("lines", [(41240, 2100, 8660, 5000)])
        return {
            "direction": "out", "type": "invoice", "name": "Motorent Éclair", "vat_number": None, "country": None, "invoice_number": None,
            "invoice_date": "2026-12-01", "due_date": None, "paid_date": None, "category": "car_fuel", "vat_treatment": "belgium",
            "currency": "EUR", "note": None, "total": sum(n + v for n, _, v, _ in lines),
            "lines": [dict(zip(("net", "rate", "vat", "deductible"), line)) for line in lines],
        } | changes

    def add(self, **changes):
        answer = self.client.post("/entries", json=self.new(**changes))
        self.assertEqual(answer.status_code, 201, answer.text)
        return answer.json()["id"]

    def change(self, number, status=204, **changes):
        answer = self.client.put(f"/entries/{number}", json=self.new(**changes))
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json() if status != 204 else None

    def shown(self, number):
        return self.client.get(f"/entries/{number}").json()

    def find(self, **wanted):
        answer = self.client.post("/entries/find", json=wanted)
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def names(self, **wanted):
        return [e["name"] for e in self.find(**wanted)["entries"]]

    def delete(self, number):
        self.assertEqual(self.client.delete(f"/entries/{number}").status_code, 204)

    def log(self):
        with open_db() as db:
            return [(a.event, a.fields) for a in db.scalars(select(AuditLog).where(AuditLog.record_table == "entries").order_by(AuditLog.id))]


class Saving(EntryTest):
    def test_add_edit_delete_undo(self):
        number = self.add(vat_number=HALDEN, country="BE", invoice_number="MR-12-2204", paid_date="2026-12-03", due_date="2026-12-31", note="Lease\nthird year")
        shown = self.shown(number)
        self.assertEqual({k: shown[k] for k in ("name", "vat_number", "country", "invoice_number", "invoice_date", "due_date", "paid_date", "category", "note", "source", "total", "changed", "created", "others")}, {
            "name": "Motorent Éclair", "vat_number": HALDEN, "country": "BE", "invoice_number": "MR-12-2204", "invoice_date": "2026-12-01", "due_date": "2026-12-31",
            "paid_date": "2026-12-03", "category": "car_fuel", "note": "Lease\nthird year", "source": "manual", "total": 49900, "changed": None, "created": "2026-12-21", "others": 0})
        self.assertEqual(shown["lines"], [{"net": 41240, "rate": 2100, "vat": 8660, "deductible": 5000}])
        self.assertEqual(shown["payment"], {"status": "paid", "date": "2026-12-03"})

        self.now += timedelta(days=1)
        self.change(number, vat_number=HALDEN, country="BE", invoice_number="MR-12-2204", paid_date="2026-12-03", due_date="2026-12-31", note="Lease",
                    lines=[(10000, 600, 600, 10000), (20001, 2100, 4200, 5000), (5, 0, 0, 0)])
        shown = self.shown(number)
        self.assertEqual([tuple(x.values()) for x in shown["lines"]], [(10000, 600, 600, 10000), (20001, 2100, 4200, 5000), (5, 0, 0, 0)])
        self.assertEqual((shown["total"], shown["changed"], shown["note"]), (34806, "2026-12-22", "Lease"))

        self.now += timedelta(days=1)
        self.delete(number)
        self.assertEqual(self.client.get(f"/entries/{number}").status_code, 404)
        for method, path in (("PUT", ""), ("PUT", "/paid"), ("DELETE", "")):
            body = {"paid_date": None} if path else self.new()
            self.assertEqual(self.client.request(method, f"/entries/{number}{path}", json=body).status_code, 404, method + path)
        self.assertEqual(self.client.post(f"/entries/{number}/restore", json={}).status_code, 204)
        self.assertEqual(self.shown(number), shown)   # "changed on" too
        self.assertEqual(self.log(), [("entry_created", None), ("entry_changed", ["note", "vat_lines"]), ("entry_deleted", None), ("entry_restored", None)])

    def test_saving_without_a_change_is_not_a_change(self):
        number = self.add(vat_number=HALDEN, invoice_number="A 1", note="x")
        self.now += timedelta(days=1)
        self.change(number, vat_number=HALDEN, invoice_number="A 1", note="x")
        self.assertEqual((self.shown(number)["changed"], len(self.log())), (None, 1))

    def test_what_is_required(self):
        for problem, changes in (
            ("category", {"category": "nothing"}), ("sum", {"total": 49903}), ("currency", {"currency": "USD"}), ("paid_future", {"paid_date": "2026-12-22"}),
        ):
            self.assertEqual(self.client.post("/entries", json=self.new(**changes)).json(), {"problem": problem})
            number = self.add()
            self.assertEqual(self.change(number, 422, **changes), {"problem": problem})
        for changes in ({"name": " "}, {"invoice_date": None}, {"lines": []}, {"direction": "sideways"}, {"total": -1}, {"note": "x" * 2001}, {"lines": [(1.5, 0, 0, 0)]}):
            self.assertEqual(self.client.post("/entries", json=self.new(**{"total": 0} | changes)).status_code, 422, changes)
        self.add(paid_date="2026-12-21")   # today is fine

    def test_paid_today_is_today_in_brussels(self):
        self.now = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)   # half past midnight, 1 January
        number = self.add(paid_date="2027-01-01")
        self.assertEqual(self.client.put(f"/entries/{number}/paid", json={"paid_date": "2027-01-02"}).json(), {"problem": "paid_future"})

    def test_credit_note_is_stored_negative_and_lowers_its_side(self):
        self.add()
        number = self.add(type="credit_note", lines=[(10000, 2100, 2100, 5000)])
        with open_db() as db:
            line = db.scalar(select(EntryLine).where(EntryLine.entry_id == number))
            self.assertEqual((line.net_cents, line.vat_cents), (-10000, -2100))
        found = self.find()
        self.assertEqual((found["in"], found["out"]), (0, 49900 - 12100))
        self.add(direction="in", category="consulting", lines=[(100000, 2100, 21000, 0)])
        self.add(direction="in", category="consulting", type="credit_note", lines=[(1000, 2100, 210, 0)])
        found = self.find()
        self.assertEqual((found["in"], found["out"]), (121000 - 1210, 49900 - 12100))
        self.change(number, type="invoice", lines=[(10000, 2100, 2100, 5000)])   # and back to positive
        self.assertEqual(self.find()["out"], 49900 + 12100)

    def test_same_supplier_and_number(self):
        first = self.add(vat_number=HALDEN, invoice_number="MR 1")
        again = self.new(vat_number=HALDEN, invoice_number="mr1", name="Another spelling")
        answer = self.client.post("/entries", json=again)
        self.assertEqual((answer.status_code, answer.json()["problem"]), (409, "duplicate"))
        self.assertEqual(answer.json()["duplicate"], {"kind": "entry", "id": first, "reason": "number", "date": "2026-12-01", "total": 49900})
        second = self.client.post("/entries", json=again | {"duplicate_ok": True}).json()["id"]
        self.change(second, vat_number=HALDEN, invoice_number="mr1", category="other")   # already answered
        third = self.add(vat_number=HALDEN, invoice_number="MR 3")
        self.assertEqual(self.change(third, 409, vat_number=HALDEN, invoice_number="MR 1")["duplicate"]["reason"], "number")
        self.change(third, vat_number=HALDEN, invoice_number="MR 1", duplicate_ok=True)

    def test_deleted_entries_are_no_duplicates_until_restored(self):
        first = self.add(vat_number=HALDEN, invoice_number="MR 1")
        self.delete(first)
        second = self.add(vat_number=HALDEN, invoice_number="MR 1")
        answer = self.client.post(f"/entries/{first}/restore", json={})
        self.assertEqual((answer.status_code, answer.json()["duplicate"]["id"]), (409, second))
        self.assertEqual(self.client.get(f"/entries/{first}").status_code, 404)
        self.assertEqual(self.client.post(f"/entries/{first}/restore", json={"duplicate_ok": True}).status_code, 204)
        self.assertEqual(self.find()["count"], 2)

    def test_restoring_the_entry_of_a_file_that_was_added_again(self):
        self.save(self.read(samples.sample_1()))
        first = self.find()["entries"][0]["id"]
        self.delete(first)
        again = self.read(samples.sample_1())
        self.assertIsNone(again["duplicate"])
        self.assertEqual(self.save(again, invoice_number="Another").status_code, 201)
        answer = self.client.post(f"/entries/{first}/restore", json={})
        self.assertEqual((answer.status_code, answer.json()["duplicate"]["reason"]), (409, "file"))

    def test_mark_as_paid_and_undo(self):
        number = self.add(due_date="2026-12-20")
        self.assertEqual(self.shown(number)["payment"], {"status": "overdue", "date": "2026-12-20"})
        for paid, status in (("2026-12-21", "paid"), ("2026-12-21", "paid"), (None, "overdue")):
            self.assertEqual(self.client.put(f"/entries/{number}/paid", json={"paid_date": paid}).status_code, 204)
            self.assertEqual(self.shown(number)["payment"]["status"], status)
        self.assertEqual(self.log()[1:], [("entry_changed", ["paid_date"])] * 2)
        self.assertEqual(self.client.put(f"/entries/{number}/paid", json={}).status_code, 422)

    def test_statistics_stay_as_they_were(self):
        self.save(self.read(samples.sample_2()))
        number = self.find()["entries"][0]["id"]
        stats = select(ExtractionStat.field, ExtractionStat.status, ExtractionStat.changed).order_by(ExtractionStat.id)
        with open_db() as db:
            before = db.execute(stats).all()
        self.change(number, name="Something else", invoice_number="other")
        with open_db() as db:
            self.assertEqual(db.execute(stats).all(), before)
        self.assertEqual(self.shown(number)["source"], "pdf")
        self.assertEqual(self.client.get("/quality").json()[0]["documents"], 1)
        self.delete(number)
        self.assertEqual(self.client.get("/quality").json(), [])   # deleted: counts nowhere


class Contacts(EntryTest):
    def contacts(self):
        return self.client.get("/entries/choices").json()["contacts"]

    def test_suggested_with_what_was_used_last(self):
        self.add(name="Zeta Fictif", category="other")
        self.add(vat_number=HALDEN, country="BE")
        zeta, motorent = self.contacts()[::-1]
        self.assertEqual(motorent, {"id": motorent["id"], "name": "Motorent Éclair", "vat_number": HALDEN, "country": "BE", "category": "car_fuel",
                                    "vat_treatment": "belgium", "deductible": 5000})
        self.assertEqual((zeta["name"], zeta["vat_number"]), ("Zeta Fictif", None))

    def test_a_typing_error_is_corrected_in_place(self):
        number = self.add(name="Motorant")
        self.change(number, name="Motorent", vat_number=HALDEN, country="BE")
        self.assertEqual([(c["name"], c["vat_number"], c["country"]) for c in self.contacts()], [("Motorent", HALDEN, "BE")])
        self.change(number, name="Motorent", vat_number="BE" + samples.S2)
        self.assertEqual([(c["name"], c["vat_number"], c["country"]) for c in self.contacts()], [("Motorent", "BE" + samples.S2, None)])
        self.change(number, name="Motorent")
        self.assertIsNone(self.shown(number)["vat_number"])
        self.assertEqual(self.log()[1], ("entry_changed", ["party_name", "vat_number", "country"]))

    def test_a_contact_with_other_entries(self):
        one, two = self.add(vat_number=HALDEN), self.add(vat_number=HALDEN)
        self.assertEqual(self.shown(one)["others"], 1)
        self.change(one, vat_number=HALDEN, name="Motorent SA")   # the same company: the name is corrected everywhere
        self.assertEqual(self.shown(two)["name"], "Motorent SA")
        self.change(one, vat_number="BE" + samples.S2, name="Lockbyte")   # another company: the other entry stays
        self.assertEqual((self.shown(one)["name"], self.shown(two)["name"], self.shown(two)["vat_number"]), ("Lockbyte", "Motorent SA", HALDEN))
        self.change(one, vat_number=HALDEN, name="Motorent SA")   # and back: nothing is left of the other one
        self.assertEqual([c["name"] for c in self.contacts()], ["Motorent SA"])

    def remembered(self):
        return {name: self.contacts()[0][name] for name in ("category", "vat_treatment", "deductible")}

    def test_only_the_latest_entry_is_remembered(self):
        old = self.add(category="hardware")
        self.add(category="car_fuel")
        self.change(old, category="hardware", note="x")
        self.assertEqual(self.contacts()[0]["category"], "car_fuel")
        self.change(old, category="other", note="x")
        self.assertEqual(self.contacts()[0]["category"], "car_fuel")

    def test_a_correction_and_a_deletion_correct_the_next_proposal(self):
        self.add(category="hardware", lines=[(10000, 2100, 2100, 10000)])
        wrong = self.add(category="insurance", vat_treatment="exempt", lines=[(10000, 2100, 2100, 0)])
        self.assertEqual(self.remembered(), {"category": "insurance", "vat_treatment": "exempt", "deductible": 0})
        self.change(wrong, category="car_fuel", lines=[(10000, 2100, 2100, 5000), (900, 0, 0, 0)])
        self.assertEqual(self.remembered(), {"category": "car_fuel", "vat_treatment": "belgium", "deductible": 5000})
        self.assertEqual(self.client.get("/overview").json()["figures"]["vat_deductible"], 2100 + 1050)
        self.delete(wrong)
        self.assertEqual(self.remembered(), {"category": "hardware", "vat_treatment": "belgium", "deductible": 10000})
        self.assertEqual(self.client.post(f"/entries/{wrong}/restore", json={}).status_code, 204)
        self.assertEqual(self.remembered()["category"], "car_fuel")

    def test_nothing_is_remembered_without_an_entry(self):
        self.delete(self.add())
        self.assertEqual(self.remembered(), {"category": None, "vat_treatment": None, "deductible": None})

    def test_an_entry_that_moves_to_another_contact(self):
        self.add(category="hardware")
        moved = self.add(category="car_fuel")
        self.change(moved, name="Zeta Fictif", category="car_fuel")
        self.assertEqual([(c["name"], c["category"]) for c in self.contacts()], [("Motorent Éclair", "hardware"), ("Zeta Fictif", "car_fuel")])


class Finding(EntryTest):
    def test_period_limits(self):
        for day in ("2026-09-30", "2026-10-01", "2026-12-31", "2027-01-01"):
            self.add(name=day, invoice_date=day)
        quarter = {"start": "2026-10-01", "end": "2026-12-31"}
        self.assertEqual(self.names(**quarter), ["2026-12-31", "2026-10-01"])
        self.assertEqual(self.names(start="2026-01-01", end="2026-12-31"), ["2026-12-31", "2026-10-01", "2026-09-30"])
        self.assertEqual(self.names(), ["2027-01-01", "2026-12-31", "2026-10-01", "2026-09-30"])
        found = self.find(start="2025-01-01", end="2025-12-31")
        self.assertEqual((found["entries"], found["in_period"], found["count"], found["latest"]), ([], 0, 4, "2027-01-01"))

    def test_payment_status_in_brussels_time(self):
        out, income = self.add(due_date="2026-12-31"), self.add(direction="in", due_date="2026-12-31")
        plain = self.add()
        for now, expected in (
            (datetime(2026, 12, 30, 12, tzinfo=UTC), ("due", "expected")),
            (datetime(2026, 12, 30, 23, 30, tzinfo=UTC), ("due", "expected")),      # already the 31st: the day itself
            (datetime(2026, 12, 31, 22, 59, tzinfo=UTC), ("due", "expected")),      # one minute before midnight
            (datetime(2026, 12, 31, 23, 1, tzinfo=UTC), ("overdue", "overdue")),
        ):
            self.now = now
            found = {e["id"]: e["payment"] for e in self.find()["entries"]}
            self.assertEqual((found[out]["status"], found[income]["status"]), expected, now)
            self.assertEqual((found[out]["date"], found[plain]), ("2026-12-31", {"status": "unpaid", "date": None}))
            self.assertEqual(self.shown(out)["payment"]["status"], expected[0])

    def test_filters_and_totals(self):
        self.add(name="A", paid_date="2026-12-02")
        self.add(name="B", category="other")
        self.add(name="C", direction="in", category="consulting", lines=[(100000, 2100, 21000, 0)])
        for wanted, names, money_in, money_out in (
            ({}, ["C", "B", "A"], 121000, 99800), ({"show": "in"}, ["C"], 121000, 0), ({"show": "out"}, ["B", "A"], 0, 99800),
            ({"show": "unpaid"}, ["C", "B"], 121000, 49900), ({"category": "other"}, ["B"], 0, 49900), ({"show": "unpaid", "category": "car_fuel"}, [], 0, 0),
            ({"search": "b"}, ["B"], 0, 49900),
        ):
            found = self.find(**wanted)
            self.assertEqual(([e["name"] for e in found["entries"]], found["in"], found["out"]), (names, money_in, money_out), wanted)
            self.assertEqual(found["in_period"], 3)

    def test_search(self):
        self.add(name="Café Élan", invoice_number="INV/77", note="Dîner d'équipe", category="restaurants", lines=[(123456, 0, 0, 0)])
        self.add(name="Other")
        for search in ("cafe", "ÉLAN", "café  élan", "Elan", "inv/77", "diner", "ÉQUIPE"):
            self.assertEqual(self.names(search=search), ["Café Élan"], search)
        self.assertEqual(self.names(search="restau", search_categories=["restaurants"]), ["Café Élan"])
        self.assertEqual(self.names(search="1.234,56", search_total=[123456, 123456]), ["Café Élan"])
        self.assertEqual(self.names(search="1234", search_total=[123400, 123499]), ["Café Élan"])
        self.assertEqual(self.names(search="nothing"), [])
        self.assertEqual(self.names(search="cafe", start="2026-01-01", end="2026-11-30"), [])   # only the chosen period
        self.assertEqual(len(self.names(search="   ")), 2)

    def test_deleted_entries_count_nowhere(self):
        keep, gone = self.add(name="Keep"), self.add(name="Gone", invoice_number="G1")
        self.delete(gone)
        self.assertEqual(self.names(), ["Keep"])
        self.assertEqual(self.names(search="gone"), [])
        found = self.find()
        self.assertEqual((found["out"], found["count"], found["in_period"]), (49900, 1, 1))
        self.assertEqual(self.client.get("/overview").json()["count"], 1)
        self.add(name="Gone", invoice_number="G1")
        self.now += timedelta(hours=1)
        self.delete(keep)
        self.assertEqual([(d["name"], d["total"], d["days_left"], d["deleted"]) for d in self.client.get("/entries/deleted").json()],
                         [("Keep", 49900, 30, "2026-12-21"), ("Gone", 49900, 30, "2026-12-21")])

    def test_thirty_days(self):
        self.save(self.read(samples.sample_1()))
        old = self.find()["entries"][0]["id"]
        self.delete(old)
        self.now += timedelta(days=2)
        recent = self.add(name="Recent")
        self.delete(recent)
        self.now += timedelta(days=29)   # deleted 31 and 29 days ago
        self.assertEqual([(d["id"], d["days_left"]) for d in self.client.get("/entries/deleted").json()], [(recent, 1)])
        self.assertEqual(self.client.post(f"/entries/{old}/restore", json={}).json(), {"problem": "erased"})
        jobs.clean(self.now)
        with open_db() as db:
            self.assertEqual(list(db.scalars(select(Entry.id))), [recent])
            self.assertEqual(set(db.scalars(select(EntryLine.entry_id))), {recent})
            self.assertEqual(list(db.scalars(select(ExtractionStat.id))), [])
        self.assertEqual(self.client.post(f"/entries/{recent}/restore", json={}).status_code, 204)

    def test_two_thousand_entries(self):
        with open_db() as db:
            category = db.scalar(select(Category.id).where(Category.key == "software"))
            people = [Contact(name=f"Fictif {i}", name_hash=entries.hash_name(f"Fictif {i}")) for i in range(200)]
            db.add_all(people)
            db.flush()
            ids = list(db.scalars(insert(Entry).returning(Entry.id), [{
                "direction": "out" if i % 3 else "in", "type": "invoice", "contact_id": people[i % 200].id, "category_id": category, "invoice_number": f"N-{i}",
                "invoice_date": date(2026, 1, 1) + timedelta(days=i % 365), "vat_treatment": "belgium", "note": f"note {i}", "source": "manual"} for i in range(2000)]))
            db.execute(insert(EntryLine), [{"entry_id": n, "net_cents": 10000, "vat_rate_bp": 2100, "vat_cents": 2100, "deductible_bp": 10000} for n in ids for _ in range(2)])
            db.commit()
        year = {"start": "2026-01-01", "end": "2026-12-31"}
        for wanted, amount in ((year, 2000), (year | {"search": "note 1999"}, 1), (year | {"search": "fictif 7"}, 110)):
            started = time.perf_counter()
            found = self.find(**wanted)
            took = time.perf_counter() - started
            self.assertEqual(len(found["entries"]), amount)
            print(f"\n2,000 entries, {'search' if 'search' in wanted else 'list'}: {took * 1000:.0f} ms", end="")
            self.assertLess(took, 1)


class Secrets(EntryTest):
    def test_nothing_readable_anywhere(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            number = self.add(vat_number=HALDEN, invoice_number="MR-12-2204", note="A private remark")
            self.change(number, name="Halden Verzonnen", vat_number="BE" + samples.S2, invoice_number="HV-77", note="Another remark")
            self.find(search="verzonnen")
            self.client.post("/entries", json=self.new(name="Halden Verzonnen", total=1))
            self.delete(number)
        raw = out.getvalue()
        with engine().connect() as c:
            for table in ("contacts", "entries", "entry_lines", "audit_log"):
                for row in c.execute(text(f"SELECT * FROM {table}")):
                    raw += " ".join(bytes(v).decode("latin-1") if isinstance(v, (bytes, memoryview)) else str(v) for v in row) + "\n"
        self.assertIn("entry_changed", raw)
        for secret in ("Motorent", "clair", samples.S1, samples.S2, "2204", "HV-77", "remark", "Verzonnen", "verzonnen"):
            self.assertNotIn(secret, raw)

    def test_signed_out(self):
        api.app.dependency_overrides.clear()
        for method, path in (("POST", "/entries/find"), ("GET", "/entries/deleted"), ("GET", "/entries/choices"), ("POST", "/entries"),
                             ("GET", "/entries/1"), ("PUT", "/entries/1"), ("PUT", "/entries/1/paid"), ("DELETE", "/entries/1"), ("POST", "/entries/1/restore")):
            self.assertEqual(self.client.request(method, path).status_code, 401, method + path)


class PaidAtOnce(EntryTest):
    def test_words(self):
        for words in ("Payé par carte Bancontact", "Paid by card", "Betaald met kaart", "Payé en espèces", "CARTE BANCAIRE: PAYE", "Paid in cash"):
            self.assertTrue(says_paid_at_once(words), words)
        for words in ("Payé par domiciliation", "Paid by direct debit from your card", "Payé par virement", "To be paid by card", "Betaald via domiciliëring, kaart",
                      "Nous acceptons la carte", "Sera débité par SEPA, payé par carte", "Unpaid"):
            self.assertFalse(says_paid_at_once(words), words)

    def test_receipts(self):
        def paid(*lines, receipt=True):
            return paid_on_the_spot(read(samples.pdf([(50, 60 + 20 * i, 10, line) for i, line in enumerate(lines)])), receipt)
        self.assertTrue(paid("TICKET", "TOTAL 12,10", "Bancontact 12,10"))
        self.assertFalse(paid("FACTURE", "TOTAL 12,10", "Bancontact 12,10", receipt=False))
        self.assertFalse(paid("TICKET", "TOTAL 12,10", "Virement 12,10"))
        self.assertFalse(paid("TICKET", "Payé par carte", "Domiciliation SEPA"))

    def test_peppol_direct_debit_is_never_proposed(self):
        self.assertNotIn("paid_date", self.read(samples.sample_11(), "a.xml")["questions"])

    def test_the_question(self):
        review = self.read(samples.sample_7(), "receipt.jpg")
        self.assertEqual((review["paid_date"], "paid_date" in review["questions"]), ("2026-11-21", True))
        others = [q for q in review["questions"] if q != "paid_date"]
        self.assertEqual(self.save(review, confirmed=others, paid_date="2026-11-21").json(), {"problem": "unconfirmed"})
        self.assertEqual(self.save(review, paid_date="2026-12-22").json(), {"problem": "paid_future"})
        self.assertEqual(self.save(review, confirmed=others, paid_date=None).status_code, 201)   # "not paid yet" is an answer too
        self.assertEqual(self.shown(self.find()["entries"][0]["id"])["paid_date"], None)
        review = self.read(samples.sample_7() + b"\n", "receipt.jpg")
        self.assertEqual(self.save(review, paid_date="2026-11-21", duplicate_ok=True).status_code, 201)
        self.assertEqual(self.find()["entries"][0]["payment"], {"status": "paid", "date": "2026-11-21"})
        self.assertNotIn("paid_date", {f["field"] for q in self.client.get("/quality").json() for f in q["most_changed"]})


if __name__ == "__main__":
    unittest.main()
