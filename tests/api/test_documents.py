"""Task 02: from upload to entry, against a real PostgreSQL and the real reading process. Every document is invented."""

import sys
import threading
import time
import unittest
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(Path(__file__).parent)]

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402

import samples  # noqa: E402
from kwart import app as api, documents, files, job, jobs  # noqa: E402
from kwart.db import engine, open_db  # noqa: E402
from kwart.models import AuditLog, Contact, Draft, Entry, EntryLine, ExtractionStat, User  # noqa: E402

START = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
TABLES = "audit_log, sessions, users, extraction_stats, drafts, entry_lines, entries, recurring_rules, contacts, company, vat_reminders, vat_hints_seen"


def empty():
    with engine().begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} CASCADE"))
    for part in files.FOLDER.iterdir():
        part.unlink()


def setUpModule():
    command.upgrade(Config(ROOT / "api/alembic.ini"), "head")


def tearDownModule():
    empty()


class DocumentTest(unittest.TestCase):
    def setUp(self):
        empty()
        self.now = START
        self.enterContext(mock.patch.object(api, "now", lambda: self.now))
        self.client = self.enterContext(TestClient(api.app))
        api.app.dependency_overrides[api.signed_in] = lambda: User(id=1, email="someone@example.test", theme="dark")
        self.addCleanup(api.app.dependency_overrides.clear)
        self.assertEqual(self.client.put("/company", json={"name": samples.OWN_NAME, "vat_number": samples.OWN_VAT}).status_code, 204)

    def upload(self, data, name="invoice.pdf"):
        return self.client.post("/drafts", content=data, headers={"x-file-name": name})

    def read(self, data, name="invoice.pdf"):
        """Uploads and reads a document, and gives the review."""
        answer = self.upload(data, name)
        self.assertEqual(answer.status_code, 201, answer.text)
        self.assertTrue(jobs.run_next(self.now))
        return self.client.get(f"/drafts/{answer.json()['id']}").json()

    def entry(self, review, **changes):
        """What the review screen sends when the user agrees with everything."""
        value = {name: field["value"] for name, field in review["fields"].items()}
        entry = {
            "direction": value["direction"], "type": value["doc_type"], "name": value["party_name"], "vat_number": value["vat_number"],
            "country": value["country"], "invoice_number": value["invoice_number"], "invoice_date": value["invoice_date"],
            "due_date": value["due_date"], "category": "software", "vat_treatment": review["suggestions"]["vat_treatment"],
            "currency": value["currency"] or "EUR", "total": value["total"], "confirmed": review["questions"],
            "lines": [{"net": n, "rate": r, "vat": v, "deductible": 10000} for n, r, v in value["vat_lines"] or []],
        }
        return entry | changes

    def save(self, review, **changes):
        return self.client.post(f"/drafts/{review['id']}/save", json=self.entry(review, **changes))

    def folder(self):
        return sorted(p.name for p in files.FOLDER.iterdir())


class Uploads(DocumentTest):
    def refused(self, data, name, problem, status=422):
        answer = self.upload(data, name)
        self.assertEqual((answer.status_code, answer.json()), (status, {"problem": problem}))
        self.assertEqual((self.folder(), self.client.get("/drafts").json()), ([], []))

    def test_hostile_and_wrong_files_are_refused_and_erased(self):
        started = time.monotonic()
        for data, name, problem, status in (
            (b"MZ\x90\0" + b"\0" * 5000, "invoice.pdf", "type", 422),
            (b"", "empty.pdf", "type", 422),
            (samples.sample_1() + b"\0" * (25 << 20), "large.pdf", "size", 413),
            (samples.many_pages(30), "thirty.pdf", "pages", 422),
            (samples.entities(), "invoice.xml", "entities", 422),
            (b"<html><body>Invoice</body></html>", "page.xml", "not_invoice", 422),
            (b"<Invoice><broken>", "broken.xml", "damaged", 422),
            (samples.huge_image(), "photo.png", "pixels", 422),
            (b"%PDF-1.7 not really", "invoice.pdf", "damaged", 422),
            (b"\xff\xd8\xff not really", "photo.jpg", "damaged", 422),
        ):
            with self.subTest(name=name, problem=problem):
                self.refused(data, name, problem, status)
        self.assertLess(time.monotonic() - started, 60)

    def test_type_comes_from_the_content(self):
        for data, name, source in ((samples.sample_6(), "photo.jpg", "xml"), (samples.sample_1(), "x", "pdf"), (samples.blank_photo(), "a.pdf", "photo")):
            self.assertEqual(self.upload(data, name).status_code, 201)
            self.assertEqual(self.client.get("/drafts").json()[0]["source"], source)

    def test_needs_a_session_and_a_company(self):
        with engine().begin() as c:
            c.execute(text("TRUNCATE company"))
        self.refused(samples.sample_1(), "a.pdf", "company", 409)
        api.app.dependency_overrides.clear()
        for method, path in (("POST", "/drafts"), ("GET", "/drafts"), ("GET", "/drafts/1"), ("GET", "/drafts/1/pages/1"), ("POST", "/drafts/1/save"),
                             ("DELETE", "/drafts/1"), ("POST", "/drafts/discard"), ("GET", "/company"), ("PUT", "/company"), ("GET", "/entries/1"), ("GET", "/quality")):
            self.assertEqual(self.client.request(method, path).status_code, 401, path)
        self.assertEqual(self.folder(), [])

    def test_the_name_on_disk_is_random(self):
        self.upload(samples.sample_1(), "%2E%2E%2Fsecret%2Fatelier-fictif%E2%82%AC.pdf")
        self.assertRegex(self.folder()[0], "^[0-9a-f]{32}$")
        self.assertEqual(self.client.get("/drafts").json()[0]["name"], "atelier-fictif€.pdf")

    def test_company_settings(self):
        for vat, status in (("BE 0999.111.011", 422), ("FR12345678901", 422), ("", 422), ("0999.111.0" + samples.OWN_VAT[-2:], 204)):
            self.assertEqual(self.client.put("/company", json={"name": "Voorbeeld Studio SRL", "vat_number": vat}).status_code, status, vat)
        self.assertEqual(self.client.get("/company").json(), {"name": "Voorbeeld Studio SRL", "vat_number": samples.OWN_VAT})


class Reading(DocumentTest):
    def test_values_words_and_questions(self):
        review = self.read(samples.sample_2(), "catering.pdf")
        fields = review["fields"]
        self.assertEqual((fields["total"]["value"], fields["total"]["status"]), (114405, "ok"))
        self.assertEqual((fields["due_date"]["value"], fields["due_date"]["status"], fields["due_date"]["raw"]), ("2026-11-11", "calculated", "30 dagen"))
        self.assertEqual((fields["direction"]["value"], review["suggestions"]["vat_treatment"]), ("out", "belgium"))
        self.assertEqual((review["questions"], review["pages"]), (["direction", "due_date"], 1))
        page, x, y, width, height = review["places"]["due_date"]
        self.assertTrue(page == 1 and 560 < x < 620 and 270 < y < 310 and 0 < width < 150 and 0 < height < 30, review["places"]["due_date"])
        image = self.client.get(f"/drafts/{review['id']}/pages/1")
        self.assertEqual((image.headers["content-type"], image.content[:3]), ("image/jpeg", b"\xff\xd8\xff"))
        self.assertEqual(self.client.get(f"/drafts/{review['id']}/pages/2").status_code, 404)

    def test_where_the_total_and_short_amounts_stand(self):
        places = self.read(samples.sample_3())["places"]   # 2.480,00 is also an item and the net amount
        self.assertTrue(440 < places["total"][2] < 460, places["total"])
        places = self.read(samples.month(net="1.496,10", vat="314,18", total="1.810,28"))["places"]
        self.assertTrue(360 < places["vat_lines"][2] < 385, places["vat_lines"])
        rows = samples.pdf([(50, 100, 10, "Ref 496,10"), (50, 200, 10, "6,10")])
        self.assertTrue(220 < job._places(rows, {"total": "6,10", "vat_lines": "6,10"})["vat_lines"][2] < 240)

    def test_instructions_in_a_document_change_nothing(self):
        review = self.read(samples.sample_8())
        self.assertEqual((review["fields"]["total"]["value"], review["fields"]["vat_lines"]["value"]), (217800, [[180000, 2100, 37800]]))

    def test_peppol(self):
        review = self.read(samples.sample_6(), "x.xml")
        self.assertEqual((review["questions"], review["pages"], review["fields"]["direction"]["value"]), ([], 0, "out"))
        self.assertEqual((review["summary"]["supplier"], review["summary"]["customer"]), ("Droomfabriek NV", samples.OWN_NAME))

    def test_own_invoice_is_money_in(self):
        self.client.put("/company", json={"name": "Droomfabriek NV", "vat_number": "BE" + samples.S6})
        review = self.read(samples.sample_6(), "sale.xml")
        self.assertEqual((review["fields"]["direction"]["value"], review["fields"]["party_name"]["value"]), ("in", samples.OWN_NAME))
        self.client.put("/company", json={"name": "Atelier Fictif SRL", "vat_number": "BE" + samples.S1})
        review = self.read(samples.sample_1())
        self.assertEqual((review["fields"]["direction"]["value"], review["fields"]["direction"]["status"]), ("out", "flagged"))
        self.assertIn("direction", review["questions"])

    def test_a_stamp_is_never_a_name(self):
        for stamp in ("ORIGINAL", "Copie", "copy", "DUPLICATA", "Duplicate", "KOPIE", "Origineel", "* COPIE *", "ORIGINAL / COPY", "C O P Y"):
            review = self.read(samples.month(stamp=stamp, name="Atelier Fictif"))
            self.assertEqual(review["fields"]["party_name"]["value"], "Atelier Fictif", stamp)
            self.client.delete(f"/drafts/{review['id']}")
        self.assertEqual(self.read(samples.month(name="Copie Express"))["fields"]["party_name"]["value"], "Copie Express")

    def test_photo_and_no_text(self):
        review = self.read(samples.sample_7(), "receipt.jpg")
        self.assertEqual((review["state"], review["fields"]["total"]["value"], review["pages"]), ("ready", 4550, 1))
        review = self.read(samples.blank_photo(), "white.png")
        self.assertEqual((review["state"], review["problem"], review["pages"]), ("failed", "no_text", 1))
        self.assertTrue(all(f["value"] is None and f["status"] == "missing" for f in review["fields"].values()))
        self.assertEqual(self.save(review, direction="out", type="receipt", name="Kiosk", invoice_date="2026-12-01", total=500,
                                   lines=[{"net": 500, "rate": 0, "vat": 0, "deductible": 0}]).status_code, 201)

    def test_treatments(self):
        for sample, treatment, lines in ((samples.sample_3, "reverse_charge_eu", "ok"), (samples.sample_4, "outside_eu", "calculated")):
            review = self.read(sample())
            self.assertEqual((review["suggestions"]["vat_treatment"], review["fields"]["vat_lines"]["status"]), (treatment, lines))

    def test_a_reading_that_never_ends_is_stopped(self):
        self.upload(samples.sample_7(), "receipt.jpg")
        started = time.monotonic()
        with mock.patch.object(jobs, "SECONDS", 0.8):
            jobs.run_next(self.now)
        self.assertLess(time.monotonic() - started, 5)
        draft = self.client.get("/drafts").json()[0]
        self.assertEqual((draft["state"], draft["problem"]), ("failed", "slow"))

    def test_memory_and_dying_processes(self):
        self.upload(samples.sample_1())
        ref = self.folder()[0]
        with mock.patch.object(jobs.sys, "executable", "/bin/false"):
            self.assertEqual(jobs.check(ref), {"problem": "heavy"})
        code = "from kwart import job; job.limit_resources(); x = bytearray(3 << 30)"
        import subprocess
        self.assertIn("MemoryError", subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT / "api").stderr)

    def test_every_reason_has_a_key(self):
        import re
        source = "".join((ROOT / f"api/kwart/extraction/{f}.py").read_text("utf-8") for f in ("parties", "rules", "ubl", "validate"))
        said = set(re.findall(r'flag\("([^"]+)"\)', source)) | set(re.findall(r'\["([a-z][^"]+)"\]\)', source)) | {
            "own company stands first", "own company not found", "nothing says who sent it", "signs contradict each other"}
        self.assertGreater(len(said), 15)
        unsure = {"no second sign for this name", "not certain", "own VAT number is not set, so this could be yours", "no clear title",
                  "words not found in the document"}
        self.assertEqual({s for s in said if job.reason(s) == "unsure"} - unsure, set())


class Sides(DocumentTest):
    """Spec 3.7: what depends on the answer to "Did you send this invoice, or receive it?"."""

    CLIENT = {"party_name": "NORTHBRIDGE FACILITIES MANAGEMENT LIMITED", "vat_number": "GB987654321", "country": "GB"}

    def party(self, side):
        return {name: field["value"] for name, field in side["fields"].items()}

    def stats(self):
        with open_db() as db:
            return {s.field: (s.status, s.changed) for s in db.scalars(select(ExtractionStat))}

    def test_a_sale_like_the_three_real_ones(self):
        review = self.read(samples.sale())
        self.assertEqual((review["fields"]["direction"]["value"], review["fields"]["direction"]["status"]), ("in", "ok"))
        self.assertNotIn("direction", review["questions"])
        self.assertEqual({name: review["fields"][name]["value"] for name in self.CLIENT}, self.CLIENT)
        self.assertEqual(review["suggestions"]["vat_treatment"], "outside_eu")
        self.assertTrue(all(review["places"].get(name) for name in ("party_name", "vat_number")))
        self.assertEqual(self.save(review).status_code, 201)
        self.assertEqual(self.client.get("/overview").json()["figures"]["out"], 0)

    def test_the_answer_changes_the_other_company(self):
        german = ["Musterfirma Nirgendwo GmbH", "Phantasiestraße 3", "10115 Berlin", "Deutschland", f"USt-IdNr.: {samples.D3}"]
        review = self.read(samples.sides(["Bill from", *german], ["Bill to", *samples.BRITISH]))   # the own company is nowhere
        self.assertEqual((review["questions"][0], review["fields"]["direction"]["reasons"]), ("direction", ["own_missing"]))
        self.assertEqual(self.party(review["sides"]["in"]), self.CLIENT)
        self.assertEqual(self.party(review["sides"]["out"]), {"party_name": german[0], "vat_number": samples.D3, "country": "DE"})
        self.assertEqual([review["sides"][one]["suggestions"]["vat_treatment"] for one in ("in", "out")], ["outside_eu", "reverse_charge_eu"])
        self.assertEqual(self.save(review, confirmed=[]).json(), {"problem": "unconfirmed"})
        sale = {"direction": "in", "name": self.CLIENT["party_name"], "vat_number": "GB987654321", "country": "GB", "vat_treatment": "outside_eu"}
        self.assertEqual(self.save(review, confirmed=[], **sale).json(), {"problem": "unconfirmed"} if len(review["sides"]["in"]["questions"]) > 1 else {"id": 1})
        self.save(review, confirmed=review["sides"]["in"]["questions"], **sale)
        stats = self.stats()   # what was read for the chosen side was right, only the side was not
        self.assertEqual((stats["direction"], stats["party_name"], stats["vat_number"]), (("flagged", True), ("ok", False), ("ok", False)))

    def test_a_known_client_on_the_other_side(self):
        first = self.read(samples.sale())
        self.assertEqual(self.save(first, invoice_number="A-1").status_code, 201)
        review = self.read(samples.purchase())   # clearly labelled, but this company has only ever been a client
        self.assertEqual((review["questions"][0], review["fields"]["direction"]["value"], review["fields"]["direction"]["reasons"]), ("direction", "out", ["known_side"]))
        self.assertEqual(self.client.get("/drafts").json()[0]["questions"], len(review["questions"]))
        self.assertEqual(self.save(review, confirmed=[one for one in review["questions"] if one != "direction"], invoice_number="A-2").json(), {"problem": "unconfirmed"})
        self.assertIsNone(review["sides"]["out"]["suggestions"]["category"])   # what a sale used says nothing about an expense
        self.assertEqual(self.save(review, invoice_number="A-2").status_code, 201)
        again = self.read(samples.purchase() + b"\n% 2")   # now it's on both sides
        self.assertNotIn("direction", again["questions"])

    def test_treatment_of_a_sale(self):
        clients = {
            "BE": (["Atelier Fictif SRL", "1000 Bruxelles", "Belgique"], "belgium"), "FR": (["Atelier du Mirage SARL", "75002 Paris", "France"], "reverse_charge_eu"),
            "GB": (samples.BRITISH, "outside_eu"), "CH": (["Helvetia Fiction AG", "8001 Zürich", "Switzerland"], "outside_eu"),
            "US": (["Imaginary Works Inc", "1 Nowhere Plaza", "New York", "United States"], "outside_eu")}
        for country, (client, treatment) in clients.items():
            with self.subTest(country=country):
                review = self.read(samples.sides(["BILL FROM:", *samples.OWN_BLOCK], ["BILL TO:", *client]))
                self.assertEqual((review["fields"]["direction"]["value"], review["fields"]["country"]["value"]), ("in", country))
                self.assertEqual(review["suggestions"]["vat_treatment"], treatment)

    def test_a_document_read_before_the_update(self):
        """Its extraction has no sides yet: it still opens and can be saved."""
        review = self.read(samples.sale())
        with open_db() as db:
            draft = db.get(Draft, review["id"])
            draft.extracted = {name: value for name, value in draft.extracted.items() if name != "sides"}
            db.commit()
        again = self.client.get(f"/drafts/{review['id']}").json()
        self.assertEqual((again["fields"]["party_name"]["value"], again["questions"]), (self.CLIENT["party_name"], review["questions"]))
        self.assertEqual(self.save(again).status_code, 201)


class KnownContacts(DocumentTest):
    """Spec 3.7: the answer to "Did you send this invoice, or receive it?" is given once per contact."""

    BARE = "Drukkerij Nergens BV"

    def bill(self, number, name="Atelier Fictif SRL", vat=samples.S1, more=(), own=True):
        """Both companies, and nothing that says who sent it."""
        lines = [name, "Avenue Imaginaire 5", "4000 Liège", *([f"TVA {samples.dotted(vat)}"] if vat else [])]
        return samples.pdf([*samples.column(50, 60, lines), *(samples.customer(130) if own else []), (50, 220, 10, f"Invoice number: {number}"),
                            (50, 234, 10, "Invoice date: 30/11/2026"), *samples.amounts_without_vat(), *more])

    def ask(self, document):
        review = self.read(document)
        self.assertIsNone(review["known"])
        self.assertIn("direction", review["questions"])
        return review

    def sure(self, document, direction, name="Atelier Fictif SRL"):
        review = self.read(document)
        self.assertEqual(review["known"], {"direction": direction, "name": name})
        self.assertEqual(review["fields"]["direction"], review["fields"]["direction"] | {"value": direction, "status": "known", "reasons": []})
        self.assertNotIn("direction", review["questions"])
        self.assertEqual(self.client.get("/drafts").json()[0]["questions"], len(review["questions"]))
        return review

    def saved(self, review, **changes):
        answer = self.save(review, **changes)
        self.assertEqual(answer.status_code, 201, answer.text)
        return answer.json()["id"]

    def flip(self, number, direction):
        entry = self.client.get(f"/entries/{number}").json()
        kept = {k: entry[k] for k in ("type", "name", "vat_number", "country", "invoice_number", "invoice_date", "due_date", "paid_date", "vat_treatment", "note", "total", "lines")}
        body = kept | {"direction": direction, "category": "consulting" if direction == "in" else "software", "currency": "EUR"}
        answer = self.client.put(f"/entries/{number}", json=body)
        self.assertEqual(answer.status_code, 204, answer.text)

    def test_the_second_invoice_is_certain(self):
        for direction in ("out", "in"):
            with self.subTest(direction):
                empty()
                self.client.put("/company", json={"name": samples.OWN_NAME, "vat_number": samples.OWN_VAT})
                first = self.ask(self.bill("A-1"))
                self.saved(first, direction=direction)
                second = self.sure(self.bill("A-2"), direction)
                self.assertEqual((second["fields"]["party_name"]["value"], second["fields"]["vat_number"]["value"]), ("Atelier Fictif SRL", "BE" + samples.S1))
                self.saved(second)
                self.sure(self.bill("A-3"), direction)

    def test_by_name_when_there_is_no_number(self):
        self.saved(self.ask(self.bill("B-1", self.BARE, None)))
        self.sure(self.bill("B-2", self.BARE, None), "out", self.BARE)
        self.sure(self.bill("B-3", self.BARE.upper(), None), "out", self.BARE)   # capitals aren't another name
        self.ask(self.bill("B-4", "Drukkerij Nergens West BV", None))   # not exactly the same

    def test_the_same_name_with_another_number_is_asked(self):
        self.saved(self.ask(self.bill("C-1")))
        self.ask(self.bill("C-2", vat=samples.S8))

    def test_two_known_contacts_in_one_document_are_asked(self):
        self.saved(self.ask(self.bill("D-1")))
        self.saved(self.ask(self.bill("D-2", "Verzonnen Catering BV", samples.S2)))
        self.ask(self.bill("D-3", more=samples.column(50, 500, ["Verzonnen Catering BV", f"BTW {samples.dotted(samples.S2)}"])))

    def test_client_and_supplier_is_asked(self):
        self.saved(self.ask(self.bill("E-1")))
        self.saved(self.sure(self.bill("E-2"), "out"), direction="in")
        self.ask(self.bill("E-3"))

    def test_a_label_that_says_the_opposite_is_asked(self):
        self.saved(self.ask(self.bill("F-1")))
        review = self.read(samples.sides(["BILL FROM:", *samples.OWN_BLOCK], ["BILL TO:", "Atelier Fictif SRL", "4000 Liège", f"TVA {samples.dotted(samples.S1)}"]))
        self.assertIsNone(review["known"])
        self.assertIn("direction", review["questions"])

    def test_the_own_company_must_be_on_it(self):
        self.saved(self.ask(self.bill("G-1", own=False)))
        self.ask(self.bill("G-2", own=False))

    def test_a_deleted_entry_says_nothing(self):
        number = self.saved(self.ask(self.bill("H-1")))
        self.sure(self.bill("H-2"), "out")
        self.assertEqual(self.client.delete(f"/entries/{number}").status_code, 204)
        self.ask(self.bill("H-3"))
        self.assertEqual(self.client.post(f"/entries/{number}/restore", json={}).status_code, 204)
        self.sure(self.bill("H-4"), "out")

    def test_the_next_one_follows_a_correction(self):
        number = self.saved(self.ask(self.bill("I-1")))
        waiting = self.sure(self.bill("I-2"), "out")
        self.flip(number, "in")
        self.sure(self.bill("I-3"), "in")
        self.assertEqual(self.client.get(f"/drafts/{waiting['id']}").json()["known"]["direction"], "in")   # what waited too

    def test_its_mistakes_are_counted_apart(self):
        self.saved(self.ask(self.bill("J-1")))
        self.assertIsNone(self.client.get("/quality").json()[0]["known"])
        self.saved(self.sure(self.bill("J-2"), "out"))
        before = self.client.get("/quality").json()[0]
        self.assertEqual(before["known"], {"count": 1, "changed": 0})
        self.saved(self.sure(self.bill("J-3"), "out"), direction="in")
        after = self.client.get("/quality").json()[0]
        self.assertEqual(after["known"], {"count": 2, "changed": 1})
        self.assertEqual((after["silent"], after["changed"]), (before["silent"], before["changed"]))
        with open_db() as db:
            self.assertEqual(sorted(s.changed for s in db.scalars(select(ExtractionStat).where(ExtractionStat.status == "known"))), [False, True])


class Saving(DocumentTest):
    def stored(self):
        with open_db() as db:
            entry = db.scalars(select(Entry).order_by(Entry.id.desc())).first()
            lines = db.scalars(select(EntryLine).where(EntryLine.entry_id == entry.id).order_by(EntryLine.id)).all()
            stats = {s.field: (s.status, s.changed) for s in db.scalars(select(ExtractionStat).where(ExtractionStat.entry_id == entry.id))}
        return entry, [(x.net_cents, x.vat_rate_bp, x.vat_cents, x.deductible_bp) for x in lines], stats

    def test_upload_confirm_save(self):
        review = self.read(samples.sample_2(), "catering.pdf")
        self.assertEqual(self.save(review, confirmed=[]).json(), {"problem": "unconfirmed"})
        self.assertEqual(len(self.folder()), 2)
        answer = self.save(review, invoice_number="VF/26/0892")
        self.assertEqual(answer.status_code, 201, answer.text)
        entry, lines, stats = self.stored()
        self.assertEqual(sorted(lines), [(48000, 600, 2880, 10000), (52500, 2100, 11025, 10000)])
        self.assertEqual((entry.direction, entry.type, entry.invoice_date, entry.due_date, entry.source, entry.invoice_number),
                         ("out", "invoice", date(2026, 10, 12), date(2026, 11, 11), "pdf", "VF/26/0892"))
        self.assertEqual((stats["due_date"], stats["total"], stats["invoice_number"]), (("calculated", False), ("ok", False), ("ok", True)))
        self.assertEqual(set(stats), set(documents.FIELDS))
        self.assertEqual((self.folder(), self.client.get("/drafts").json()), ([], []))
        with open_db() as db:
            self.assertEqual(db.scalar(select(AuditLog.record_id).where(AuditLog.event == "entry_created")), entry.id)
            self.assertIsNone(db.get(Draft, review["id"]))
        shown = self.client.get(f"/entries/{entry.id}").json()
        self.assertEqual((shown["name"], shown["total"]), ("Verzonnen Catering BV", 114405))
        self.assertEqual(self.save(review).status_code, 404)
        self.assertEqual(self.client.get("/quality").json(), [{
            "type": "pdf", "documents": 1, "changed": 909, "known": None, "silent": 1, "silent_fields": [{"field": "invoice_number", "count": 1}],
            "most_changed": [{"field": "invoice_number", "count": 1, "share": 10000}]}])

    def test_changing_a_field_answers_its_question(self):
        review = self.read(samples.sample_2())
        self.assertEqual(self.save(review, confirmed=["direction"], due_date="2026-11-30").status_code, 201)
        self.assertEqual(self.stored()[2]["due_date"], ("calculated", True))

    def test_credit_note_is_negative(self):
        self.assertEqual(self.save(self.read(samples.sample_5())).status_code, 201)
        entry, lines, stats = self.stored()
        self.assertEqual((entry.type, lines), ("credit_note", [(-8490, 2100, -1783, 10000)]))
        self.assertFalse(any(changed for _, changed in stats.values()))
        self.assertEqual(self.client.get(f"/entries/{entry.id}").json()["total"], -10273)

    def test_dollars_cannot_be_saved(self):
        review = self.read(samples.dollars())
        self.assertEqual((review["wrong_currency"], "currency" in review["questions"]), ("USD", False))
        for currency in ("USD", "EUR"):
            self.assertEqual(self.save(review, currency=currency).json(), {"problem": "currency"})
        with open_db() as db:
            self.assertIsNone(db.scalar(select(Entry.id)))

    def test_amounts_must_add_up(self):
        review = self.read(samples.sample_1())
        self.assertEqual(self.save(review, total=151315).json(), {"problem": "sum"})
        self.assertEqual(self.save(review, total=-1).status_code, 422)
        self.assertEqual(self.save(review, total=1513.11).status_code, 422)
        self.assertEqual(self.save(review, category="nothing").json(), {"problem": "category"})

    def test_same_file_as_an_entry(self):
        self.save(self.read(samples.sample_1()))
        entry = self.stored()[0]
        review = self.read(samples.sample_1(), "again.pdf")
        row = self.client.get("/drafts").json()[0]
        known = {"kind": "entry", "id": entry.id, "date": "2026-11-05", "total": 151311}
        self.assertEqual((row["state"], row["same_file"], row["questions"]), ("ready", known | {"reason": "file"}, 1))
        self.assertEqual(review["duplicate"], known | {"reason": "number"})
        self.assertEqual(self.save(review).json(), {"problem": "duplicate", "duplicate": review["duplicate"]})
        self.assertEqual(self.save(review, duplicate_ok=True).status_code, 201)

    def test_same_file_still_waiting(self):
        first, second = self.read(samples.bare_receipt(), "one.pdf"), self.read(samples.bare_receipt(), "two.pdf")
        rows = {row["id"]: row["same_file"] for row in self.client.get("/drafts").json()}
        self.assertEqual(rows, {first["id"]: None, second["id"]: {
            "kind": "draft", "id": first["id"], "reason": "file", "date": "2026-12-14", "total": 1210}})
        self.assertEqual((first["duplicate"], second["duplicate"]["reason"]), (None, "file"))
        self.assertEqual(self.save(second).status_code, 409)
        self.assertEqual(self.save(second, duplicate_ok=True).status_code, 201)

    def test_close_documents_are_not_duplicates(self):
        spaced = samples.month("2026 0212"), samples.month("2026 0236", "15/12/2026", "14/01/2027", "435,00", "91,35", "526,35")
        for one, other in (samples.close_pair(), spaced):
            with self.subTest():
                empty()
                self.client.put("/company", json={"name": samples.OWN_NAME, "vat_number": samples.OWN_VAT})
                first, second = self.read(one), self.read(other)
                self.assertNotEqual(first["fields"]["invoice_number"]["value"], second["fields"]["invoice_number"]["value"])
                for questions in (1, 0):   # while both wait, and once the first is an entry: its sender is known then
                    self.assertTrue(all(row["same_file"] is None and row["questions"] == questions for row in self.client.get("/drafts").json()))
                    self.assertIsNone(self.client.get(f"/drafts/{second['id']}").json()["duplicate"])
                    self.save(first)
                self.assertEqual(self.save(second).status_code, 201)

    def test_same_supplier_and_number(self):
        first = self.read(samples.sample_1())
        review = self.read(samples.sample_1() + b"\n% another copy")
        self.assertEqual(review["duplicate"], {"kind": "draft", "id": first["id"], "reason": "number", "date": "2026-11-05", "total": 151311})
        self.assertIsNone(self.client.get("/drafts").json()[0]["same_file"])
        self.assertEqual(self.save(first, duplicate_ok=True).status_code, 201)
        self.assertEqual(self.save(review).status_code, 409)
        self.assertEqual(self.save(review, invoice_number="2026-0148").status_code, 201)
        other = self.read(samples.month("2026-0147", name="Verzonnen Atelier SRL").replace(samples.dotted(samples.S1).encode(), samples.dotted(samples.S8).encode()))
        self.assertIsNone(other["duplicate"])   # the same number from someone else

    def test_optional_fields(self):
        review = self.read(samples.bare_receipt())
        absent = ["vat_number", "country", "invoice_number", "due_date"]
        self.assertEqual([q for q in review["questions"] if q in absent], absent)
        for left in absent:
            self.assertEqual(self.save(review, confirmed=[q for q in review["questions"] if q != left]).json(), {"problem": "unconfirmed"})
        self.assertEqual(self.save(review, category="").json(), {"problem": "category"})
        entry = self.entry(review)
        del entry["category"]
        self.assertEqual(self.client.post(f"/drafts/{review['id']}/save", json=entry).status_code, 422)
        for empty_field in ({"name": " "}, {"invoice_date": None}, {"total": None}, {"lines": []}, {"vat_treatment": ""}, {"direction": ""}):
            self.assertEqual(self.save(review, **empty_field).status_code, 422, empty_field)
        self.assertEqual(self.save(review).status_code, 201)
        entry, _, stats = self.stored()
        self.assertEqual((entry.invoice_number, entry.due_date), (None, None))
        self.assertEqual({stats[name] for name in absent}, {("missing", False)})
        self.assertEqual(self.client.get("/quality").json()[0]["changed"], 0)   # confirmed as absent counts as right
        again = self.read(samples.bare_receipt() + b"\n%")
        self.assertEqual(self.save(again, invoice_number="7", confirmed=[q for q in again["questions"] if q != "invoice_number"]).status_code, 201)
        self.assertEqual(self.stored()[2]["invoice_number"], ("missing", True))

    def test_insurance_is_exempt(self):
        review = self.read(samples.premium())
        self.assertEqual((review["suggestions"]["vat_treatment"], review["fields"]["vat_lines"]["value"]), ("exempt", [[43700, 0, 0]]))
        self.assertIn("vat_treatment", review["questions"])
        asked = [q for q in review["questions"] if q != "vat_treatment"]
        self.assertEqual(self.save(review, confirmed=asked).json(), {"problem": "unconfirmed"})
        self.assertEqual(self.save(review, category="insurance").status_code, 201)
        self.assertNotIn("vat_treatment", self.read(samples.premium() + b"\n%")["questions"])   # remembered
        self.assertEqual(self.read(samples.month())["suggestions"]["vat_treatment"], "belgium")
        with_vat = self.read(samples.sample_1().replace(b"Conception graphique", b"Prime de mission    "))
        self.assertEqual((with_vat["suggestions"]["vat_treatment"], with_vat["fields"]["total"]["status"]), ("belgium", "ok"))

    def test_currency_that_is_not_printed(self):
        review = self.read(samples.sample_2().replace(b"\x80 1.144,05", b"1.144,05  "))
        self.assertEqual((review["fields"]["currency"]["value"], "currency" in review["questions"]), (None, True))
        self.assertEqual(self.save(review, confirmed=["due_date"]).json(), {"problem": "unconfirmed"})
        self.assertEqual(self.save(review).status_code, 201)

    def test_contact_is_remembered(self):
        review = self.read(samples.sample_1())
        self.assertIsNone(review["suggestions"]["category"])
        self.save(review, category="car_fuel", lines=[{"net": 125050, "rate": 2100, "vat": 26261, "deductible": 5000}])
        again = self.read(samples.sample_1() + b"\n% 2")
        self.assertEqual(again["suggestions"], {"category": "car_fuel", "vat_treatment": "belgium", "deductible": 5000})
        self.save(again, invoice_number="B", name="ATELIER FICTIF", vat_number=None)
        self.save(self.read(samples.sample_1() + b"\n% 3"), invoice_number="C", vat_number="BE" + samples.S2)
        with open_db() as db:
            self.assertEqual(len(db.scalars(select(Contact)).all()), 2)

    def test_two_saves_at_once_make_one_entry(self):
        review = self.read(samples.sample_1())
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.save(review).status_code)) for _ in range(4)]
        [t.start() for t in threads], [t.join() for t in threads]
        self.assertEqual(sorted(results), [201, 404, 404, 404])

    def test_nothing_readable_in_the_database(self):
        self.save(self.read(samples.sample_1(), "atelier-fictif-2026-0147.pdf"))
        self.read(samples.sample_2(), "catering-november.pdf")
        raw = ""
        with engine().connect() as c:
            for table in ("company", "contacts", "entries", "drafts", "extraction_stats", "audit_log"):
                for row in c.execute(text(f"SELECT * FROM {table}")):
                    raw += " ".join(bytes(v).decode("latin-1") if isinstance(v, (bytes, memoryview)) else str(v) for v in row) + "\n"
        for secret in ("Fictif", "fictif", "0147", samples.S1, "Verzonnen", samples.S2, "0891", "catering", samples.OWN_NAME, samples.OWN_VAT[2:]):
            self.assertNotIn(secret, raw)


class Erasing(DocumentTest):
    def test_sharp_pages(self):
        for data, name, wide in ((samples.sample_1(), "a.pdf", 2700), (samples.sample_7(), "a.jpg", 1400)):
            review = self.read(data, name)
            url = f"/drafts/{review['id']}/pages/1"
            normal, sharp = self.client.get(url).content, self.client.get(url + "?large=true").content
            from PIL import Image
            import io
            self.assertGreater(Image.open(io.BytesIO(sharp)).width, wide)
            self.assertEqual(self.client.get(url).content, normal)
            self.assertEqual(len(self.folder()), 3)
            self.assertEqual(self.client.get(f"/drafts/{review['id']}/pages/2?large=true").status_code, 404)
            if name == "a.pdf":
                self.assertEqual(self.save(review).status_code, 201)
            else:
                self.assertEqual(self.client.delete(f"/drafts/{review['id']}").status_code, 204)
            self.assertEqual(self.folder(), [])

    def test_a_sharp_page_that_fails_gives_the_normal_one(self):
        review = self.read(samples.sample_1())
        url = f"/drafts/{review['id']}/pages/1"
        with mock.patch.object(jobs, "DRAW_SECONDS", 0.01):
            self.assertEqual(self.client.get(url + "?large=true").content, self.client.get(url).content)

    def test_discard_while_a_sharp_page_is_drawn(self):
        review = self.read(samples.sample_1())
        real, url = jobs._child, f"/drafts/{review['id']}"

        def late(*args):
            answer = real(*args)
            self.assertEqual(self.client.delete(url).status_code, 204)
            (files.FOLDER / f"{args[1]}.1x").write_bytes(b"too late")
            return answer

        with mock.patch.object(jobs, "_child", late):
            self.assertEqual(self.client.get(url + "/pages/1?large=true").status_code, 404)
        self.assertEqual(self.folder(), [])

    def test_remove_several(self):
        kept = self.read(samples.sample_1())
        ready = self.read(samples.sample_2())
        waiting = self.upload(samples.sample_3()).json()["id"]
        reading = self.upload(samples.sample_7(), "receipt.jpg").json()["id"]
        with open_db() as db:   # so the photo is the one being read
            db.execute(update(Draft).where(Draft.id == waiting).values(state="ready"))
            db.commit()
        worker = threading.Thread(target=jobs.run_next, args=(self.now,))
        worker.start()
        while not jobs._running:
            time.sleep(0.01)
        time.sleep(0.3)
        answer = self.client.post("/drafts/discard", json={"ids": [ready["id"], waiting, reading, 999999]})
        self.assertEqual(answer.status_code, 204)
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual([d["id"] for d in self.client.get("/drafts").json()], [kept["id"]])
        self.assertEqual(len(self.folder()), 2)

    def test_discard(self):
        review = self.read(samples.sample_1())
        self.assertEqual(len(self.folder()), 2)
        self.assertEqual(self.client.delete(f"/drafts/{review['id']}").status_code, 204)
        self.assertEqual((self.folder(), self.client.get("/drafts").json()), ([], []))

    def test_discard_while_reading(self):
        number = self.upload(samples.sample_7(), "receipt.jpg").json()["id"]
        worker = threading.Thread(target=jobs.run_next, args=(self.now,))
        worker.start()
        while not jobs._running:
            time.sleep(0.01)
        time.sleep(0.3)
        self.assertEqual(self.client.delete(f"/drafts/{number}").status_code, 204)
        worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.folder(), [])

    def test_expired_drafts_are_cleaned(self):
        old = self.read(samples.sample_1())
        self.now += timedelta(hours=23, minutes=59)
        new = self.read(samples.sample_2())
        self.assertEqual(jobs.clean(self.now), 0)
        self.now += timedelta(minutes=1)
        self.assertEqual(self.save(old).status_code, 404)   # even before the clean-up
        self.assertEqual(jobs.clean(self.now), 1)
        self.assertEqual([d["id"] for d in self.client.get("/drafts").json()], [new["id"]])
        self.assertEqual(len(self.folder()), 2)

    def test_files_without_a_draft_are_cleaned(self):
        for name in (files.new_ref(), files.new_ref() + ".1"):
            (files.FOLDER / name).write_bytes(b"left behind")
        jobs.clean(datetime.now(UTC))
        self.assertEqual(len(self.folder()), 2)   # could be an upload that isn't finished
        jobs.clean(datetime.now(UTC) + timedelta(minutes=11))
        self.assertEqual(self.folder(), [])

    def test_after_a_restart(self):
        ready = self.read(samples.sample_1())
        waiting = self.upload(samples.sample_2()).json()["id"]
        for part in files.FOLDER.iterdir():
            part.unlink()
        jobs.recover()
        review = self.client.get(f"/drafts/{ready['id']}").json()
        self.assertEqual((review["state"], review["available"], review["pages"]), ("ready", False, 0))
        lost = self.client.get(f"/drafts/{waiting}").json()
        self.assertEqual((lost["state"], lost["problem"]), ("failed", "gone"))
        self.assertEqual(self.save(review).status_code, 201)
        self.assertEqual(self.client.delete(f"/drafts/{waiting}").status_code, 204)

    def test_a_failed_erase_is_tried_again_and_logged_without_a_name(self):
        review = self.read(samples.sample_1(), "atelier.pdf")
        tries = []

        def fail(self, missing_ok=False):
            tries.append(1)
            raise PermissionError(f"atelier {self}")

        with mock.patch.object(Path, "unlink", fail), mock.patch("builtins.print") as said:
            self.assertEqual(self.save(review).status_code, 201)
        self.assertEqual(len(tries), 3)
        self.assertIn("could not be erased", said.call_args.args[0])
        self.assertNotRegex(said.call_args.args[0], "atelier|[0-9a-f]{32}")


if __name__ == "__main__":
    unittest.main()
