"""Task 05, spec 3.7: money in or out. Certain only when the document says so. Every document is invented."""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "api"), str(Path(__file__).parent)]

import samples  # noqa: E402
from samples import BRITISH, OWN_BARE, OWN_BLOCK, OWN_NAME, OWN_VAT, amounts_without_vat, column, pdf, sides  # noqa: E402
from kwart import job  # noqa: E402
from kwart.extraction import Context, OwnCompany  # noqa: E402

CTX = Context(date(2026, 12, 22), OwnCompany(OWN_VAT, OWN_NAME))
GERMAN = ["Musterfirma Nirgendwo GmbH", "Phantasiestraße 3", "10115 Berlin", "Deutschland", f"USt-IdNr.: {samples.D3}"]
FRENCH = ["Atelier du Mirage SARL", "4 rue du Songe", "75002 Paris", "France", "TVA FR83999111222"]
OWN = [OWN_NAME, "Rue Inventée 12", "1000 Bruxelles", f"TVA {samples.dotted(OWN_VAT[2:])}"]
NORTHBRIDGE = "NORTHBRIDGE FACILITIES MANAGEMENT LIMITED"

# As in the task, with their accents.
LABELS = {
    "English": (["Bill from", "Billed by", "From", "Issued by", "Seller"], ["Bill to", "Billed to", "Invoice to", "To", "Customer", "Client", "Buyer"]),
    "French": (["Facturé par", "Émetteur", "De", "Vendeur"], ["Facturé à", "Destinataire", "Client", "À", "Acheteur"]),
    "Dutch": (["Gefactureerd door", "Van", "Verkoper"], ["Factuur aan", "Gefactureerd aan", "Aan", "Klant", "Koper"]),
    "German": (["Rechnungssteller", "Von", "Verkäufer"], ["Rechnung an", "Rechnungsempfänger", "An", "Kunde", "Käufer"]),
}
SHORT = {"De", "Van", "Von", "An"}   # a name can start with them


def read(document) -> dict:
    result = job.values(document, CTX)
    fields = result["fields"]
    return {n: fields[n]["value"] for n in ("direction", "party_name", "vat_number", "country")} | {
        "certain": fields["direction"]["status"] == "ok", "why": fields["direction"]["reasons"], "sides": result["sides"], "places": result["places"], "fields": fields}


def one_column(*lines, more=()):
    """Everything under each other."""
    rows = column(50, 60, lines)
    return pdf([*rows, (50, 78 + 14 * len(lines), 10, "Invoice number: A-77"), (50, 92 + 14 * len(lines), 10, "Invoice date: 03/11/2026"), *amounts_without_vat(420), *more])


class DirectionTest(unittest.TestCase):
    def certain(self, document, direction, name=None):
        found = read(document)
        self.assertEqual((found["direction"], found["certain"], found["why"]), (direction, True, []))
        if name:
            self.assertEqual(found["party_name"], name)
        return found

    def asked(self, document, *why):
        found = read(document)
        self.assertFalse(found["certain"])
        if why:
            self.assertEqual(found["why"], list(why))
        return found


class Labels(DirectionTest):
    """Task 06A, part 3: a label that wasn't recognised, and a side that was certain by chance."""

    def test_letters_with_space_between_them(self):
        for size in (8, 10, 12):
            for points in (0, 0.5, 1, 1.5, 2, 2.5, 3):
                with self.subTest(size=size, points=points):
                    labels = [(40, 90, size, "BILL FROM:", points), (330, 90, size, "BILL TO:", points)]
                    document = pdf([(50, 60, 18, "INVOICE"), *labels, *column(40, 104, OWN_BLOCK), *column(330, 104, BRITISH), *column(50, 236, ("Invoice number: S-2026-014", "Invoice date: 30/11/2026")), *amounts_without_vat()])
                    self.certain(document, "in", NORTHBRIDGE)

    def test_spaces_typed_between_the_letters(self):
        self.certain(sides(["B I L L  F R O M :", *OWN_BLOCK], ["B I L L  T O :", *BRITISH]), "in", NORTHBRIDGE)
        self.certain(sides(["B I L L  F R O M :", *BRITISH], ["B I L L  T O :", *OWN_BLOCK]), "out", NORTHBRIDGE)

    def test_a_line_that_only_looks_like_a_company_decides_nothing(self):
        plain = one_column(*OWN, "", *GERMAN)
        why = self.asked(plain)["why"]
        for line in ("Client: website renewal", "Customer: 4410", "To: Leeds", "From: Brussels", "Klant: C-4410", "De: 1000 Bruxelles"):
            with self.subTest(line):
                self.assertEqual(self.asked(one_column(*OWN, "", *GERMAN, more=column(50, 620, [line, "Order 2026 118"])))["why"], why)


class SideBySide(DirectionTest):
    def test_the_layout_that_was_read_the_wrong_way_round(self):
        for swapped in (False, True):
            for document, direction in ((samples.sale(swapped), "in"), (samples.purchase(swapped), "out")):
                with self.subTest(direction=direction, swapped=swapped):
                    found = self.certain(document, direction, NORTHBRIDGE)
                    self.assertEqual((found["vat_number"], found["country"]), ("GB987654321", "GB"))
                    self.assertEqual({f["status"] for f in found["sides"][direction].values()}, {"ok"})
                    self.assertIn("party_name", found["places"])

    def test_every_label_in_every_language_and_both_directions(self):
        for language, (senders, recipients) in LABELS.items():
            pairs = [(s, recipients[0]) for s in senders] + [(senders[0], r) for r in recipients]
            for sender, recipient in pairs:
                for form in ("{}", "{}:", "{} :"):
                    for change in (str, str.upper, str.lower):
                        s, r = change(form.format(sender)), change(form.format(recipient))
                        with self.subTest(language=language, sender=s, recipient=r):
                            self.certain(sides([s, *OWN], [r, *GERMAN]), "in", GERMAN[0])
                            self.certain(sides([s, *GERMAN], [r, *OWN]), "out", GERMAN[0])

    def test_a_label_before_the_name(self):
        for language, (senders, recipients) in LABELS.items():
            for sender, recipient in [(s, recipients[0]) for s in senders] + [(senders[0], r) for r in recipients]:
                for colon in (":", ""):
                    with self.subTest(language=language, sender=sender, recipient=recipient, colon=colon):
                        self.certain(sides([f"{sender}{colon} {OWN[0]}", *OWN[1:]], [f"{recipient}{colon} {GERMAN[0]}", *GERMAN[1:]]), "in",
                                     GERMAN[0] if colon or recipient not in SHORT else None)
                        self.certain(sides([f"{sender}{colon} {GERMAN[0]}", *GERMAN[1:]], [f"{recipient}{colon} {OWN[0]}", *OWN[1:]]), "out",
                                     GERMAN[0] if colon or sender not in SHORT else None)

    def test_only_one_of_the_two_has_a_label(self):
        self.certain(sides(OWN, ["Bill to", *BRITISH]), "in", NORTHBRIDGE)
        self.certain(sides(GERMAN, ["Kunde", *OWN]), "out", GERMAN[0])

    def test_a_name_over_two_lines(self):
        for lines, name in ((["NORTHBRIDGE FACILITIES", "MANAGEMENT LIMITED"], NORTHBRIDGE), (["Atelier du Mirage", "et des Songes SARL"], "Atelier du Mirage et des Songes SARL"),
                            (["Grand Imaginary Trading", "and Shipping Company", "Limited"], "Grand Imaginary Trading and Shipping Company Limited")):
            found = self.certain(sides(["Bill from", *OWN], ["Bill to", *lines, "14 Nowhere Street", "Leeds LS1 4ZZ", "United Kingdom"]), "in", name)
            self.assertEqual(found["fields"]["party_name"]["status"], "ok")
        # The own name over two lines
        self.certain(sides(["Bill from", "VOORBEELD", "STUDIO SRL", "Rue Inventée 12"], ["Bill to", *BRITISH]), "in", NORTHBRIDGE)
        # Without a legal form, the second line can be a building: Kwart asks
        found = self.certain(sides(["Bill from", *OWN], ["Bill to", "Northbridge", "Innovation House", "14 Nowhere Street", "United Kingdom"]), "in", "Northbridge")
        self.assertEqual(found["fields"]["party_name"]["status"], "flagged")

    def test_everything_comes_from_the_same_block(self):
        """The own address and number never mix with those of the client, also when a line is missing on one side."""
        for client in (BRITISH[:3], ["Meridian Facilities SA", "Rue Neuve 1", "Luxembourg"], ["Helvetia Fiction AG", "Traumweg 2", "8001 Zürich", "Schweiz", "VAT ID: CHE-123.456.789"]):
            found = read(sides(["BILL FROM:", *OWN_BLOCK], ["BILL TO:", *client]))
            self.assertNotEqual(found["vat_number"], OWN_VAT)
            self.assertEqual(found["direction"], "in")
            self.assertEqual(found["country"], {0: None, 1: "LU", 2: "CH"}[(["M", "H"].index(client[0][0]) + 1) if client[0][0] in "MH" else 0])
            self.assertEqual(found["vat_number"], "CHE123456789" if client[0][0] == "H" else None)

    def test_a_table_of_labels(self):
        rows = [(50, 100, 10, "Client:"), (140, 100, 10, "Meridian Facilities SA"), (50, 114, 10, "Adresse:"), (140, 114, 10, "4 rue du Songe, 75002 Paris, France"),
                (50, 128, 10, "TVA:"), (140, 128, 10, "FR83999111222"), (50, 40, 14, OWN_NAME), (50, 56, 10, f"TVA {OWN_VAT}"),
                (50, 200, 10, "Facture n°: S-1"), (50, 214, 10, "Date de facture: 03/11/2026"), *amounts_without_vat()]
        found = self.certain(pdf(rows), "in", "Meridian Facilities SA")
        self.assertEqual((found["vat_number"], found["country"]), ("FR83999111222", "FR"))


class OneColumn(DirectionTest):
    def test_under_each_other(self):
        self.certain(one_column("From", *OWN, "", "Bill to", *BRITISH), "in", NORTHBRIDGE)
        self.certain(one_column("From", *BRITISH, "", "Bill to", *OWN), "out", NORTHBRIDGE)
        self.certain(one_column("Gefactureerd aan", *GERMAN, "Van:", *OWN), "in", GERMAN[0])

    def test_the_own_vat_number_in_five_ways(self):
        n = OWN_VAT[2:]
        ways = (OWN_VAT, OWN_BARE, f"BE {n[:4]}.{n[4:7]}.{n[7:]}", f"BE {n[:4]} {n[4:7]} {n[7:]}", n, f"BE{n[1:]}", n[1:])
        for way in ways:
            with self.subTest(way=way):
                own = ["V. Studio", "Rue Inventée 12", f"VAT {way}"]   # the name is no help here
                self.certain(sides(["From", *own], ["To", *BRITISH]), "in", NORTHBRIDGE)
                self.certain(sides(["From", *BRITISH], ["To", *own]), "out", NORTHBRIDGE)
        # Part of a longer number isn't the own number
        self.asked(sides(["From", "V. Studio", f"IBAN BE12{n}34"], ["To", *BRITISH]), "own_missing")

    def test_only_the_own_name(self):
        for name in (OWN_NAME, "VOORBEELD STUDIO", "Voorbeeld Studio, Rue Inventée 12, 1000 Bruxelles"):
            self.certain(one_column("Seller", name, "Rue Inventée 12", "Buyer", *BRITISH), "in", NORTHBRIDGE)
            self.certain(one_column("Seller", *BRITISH, "Buyer", name, "Rue Inventée 12"), "out", NORTHBRIDGE)

    def test_whose_vat_number_it_is(self):
        rows = lambda near: pdf([(50, 60, 14, GERMAN[0]), (50, 76, 10, "Phantasiestraße 3, 10115 Berlin"), (50, 90, 10, f"USt-IdNr. {samples.D3}"),
                                 (50, 200, 10, "Invoice number: 2026-9"), (50, 214, 10, "Invoice date: 03/11/2026"), (50, 240, 10, near), *amounts_without_vat()])
        for near in ("N° TVA du client", "TVA client", "Votre n° de TVA", "Uw btw-nummer", "Customer VAT number", "Ihre USt-IdNr."):
            self.certain(rows(f"{near}: {OWN_VAT}"), "out", GERMAN[0])


class Asked(DirectionTest):
    def test_without_labels(self):
        self.asked(samples.sample_1(), "no_sides")
        self.asked(one_column(*OWN, "", *GERMAN), "own_first")
        self.asked(sides(OWN, GERMAN))

    def test_contradicting_labels(self):
        self.asked(sides(["Bill from", *OWN], ["Seller", *GERMAN]), "contradict")
        self.asked(sides(["Bill to", *OWN], ["Customer", *GERMAN]), "contradict")
        self.asked(sides(["Bill from", *OWN], ["Bill to", *OWN]), "contradict")

    def test_both_companies_unknown(self):
        found = self.asked(sides(["Bill from", *GERMAN], ["Bill to", *BRITISH]), "own_missing")
        self.assertEqual([found["sides"][side]["party_name"]["value"] for side in ("in", "out")], [NORTHBRIDGE, GERMAN[0]])

    def test_the_own_company_in_a_sentence(self):
        for sentence in ("Services delivered to Voorbeeld Studio in November", "From Voorbeeld Studio we received the order of 3 November.",
                         "De Voorbeeld Studio à Bruxelles nous avons reçu la commande"):
            self.asked(one_column(*GERMAN, "", sentence), "own_missing")
            self.asked(sides(["Bill from", *GERMAN], [sentence]), "own_missing")

    def test_short_words_in_a_sentence_or_a_period(self):
        for line in ("From 01/11/2026 to 30/11/2026", "From: 01/11/2026", "De 9:00 à 17:00", "Transport van Gent naar Brussel", "To be paid within 30 days",
                     "Client number: 4471", "Customer service: 02 555 66 77", "An Post Ltd", "De Smet & Fils SRL"):
            with self.subTest(line=line):
                self.asked(one_column(*GERMAN, "", line, "", *OWN), "no_sides")

    def test_no_other_company(self):
        self.asked(pdf([*column(50, 60, ["Bill to", OWN_NAME, "Rue Inventée 12"]), *amounts_without_vat()]))

    def test_receipt_without_the_own_company(self):
        self.asked(samples.bare_receipt(), "own_missing")


class Peppol(DirectionTest):
    def test_the_seller_and_the_buyer_are_named(self):
        self.certain(samples.sample_6(), "out", "Droomfabriek NV")
        swapped = samples.sample_6().decode().replace("Droomfabriek NV", "@").replace(OWN_NAME, "Droomfabriek NV").replace("@", OWN_NAME)
        swapped = swapped.replace("BE" + samples.S6, "@").replace(OWN_VAT, "BE" + samples.S6).replace("@", OWN_VAT)
        self.certain(swapped.encode(), "in", "Droomfabriek NV")

    def test_a_buyer_without_vat_number(self):
        """Known by its company number or its Peppol address, whatever its name."""
        tax = f"<cac:PartyTaxScheme><cbc:CompanyID>{OWN_VAT}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>"
        xml = samples.sample_6().decode()
        self.assertIn(tax, xml)
        for number in (OWN_VAT[2:], OWN_VAT, f"0208:{OWN_VAT[2:]}"):
            other = xml.replace(tax, "").replace(OWN_NAME, "V. Studio", 1).replace(f"<cbc:RegistrationName>{OWN_NAME}</cbc:RegistrationName>",
                                f"<cbc:RegistrationName>V. Studio</cbc:RegistrationName><cbc:CompanyID>{number}</cbc:CompanyID>")
            self.certain(other.encode(), "out", "Droomfabriek NV")

    def test_neither_is_the_own_company(self):
        other = samples.sample_6().decode().replace(OWN_NAME, "Meridian SA").replace(OWN_VAT, "BE" + samples.S1).encode()
        found = self.asked(other, "own_missing")
        self.assertEqual([found["sides"][side]["party_name"]["value"] for side in ("in", "out")], ["Meridian SA", "Droomfabriek NV"])


if __name__ == "__main__":
    unittest.main()
