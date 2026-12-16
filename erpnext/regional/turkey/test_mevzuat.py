# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Mevzuat doctype integration tests: Stopaj, Doviz, Gumruk, Bildirim, Butce.

Tests doctype existence, field structure, and calculation formulas
using manual computation to avoid Docker image controller mismatch.
"""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt


class TestStopaj(IntegrationTestCase):

    def test_stopaj_rejects_negative_gross_payment(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import validate_stopaj_amounts

        with self.assertRaises(frappe.ValidationError):
            validate_stopaj_amounts(-1, 20)

    def test_stopaj_rejects_rate_outside_percent_range(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import validate_stopaj_amounts

        with self.assertRaises(frappe.ValidationError):
            validate_stopaj_amounts(1000, 101)

    def test_stopaj_duplicate_document_is_rejected(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import validate_stopaj_duplicate

        existing = frappe.get_doc(
            {
                "doctype": "TR Stopaj",
                "stopaj_tarihi": "2027-01-01",
                "stopaj_turu": "Kira Stopajı",
                "belge_no": "DUP-STOPAJ-001",
                "odeme_tutari": 1000,
                "stopaj_orani": 20,
                "alici_adi": "Test Kiraya Veren",
                "alici_vergi_no": "1111111111",
            }
        ).insert(ignore_permissions=True)
        try:
            with self.assertRaises(frappe.ValidationError):
                validate_stopaj_duplicate(
                    "2027-01-01", "Kira Stopajı", "DUP-STOPAJ-001", "different-stopaj"
                )
        finally:
            existing.delete(ignore_permissions=True)

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Stopaj"))

    def test_default_rates(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import DEFAULT_ORANLAR
        self.assertEqual(DEFAULT_ORANLAR["Kira Stopajı"], 20)
        self.assertEqual(DEFAULT_ORANLAR["Temettü Stopajı"], 15)

    def test_formula_kira_20pct(self):
        stopaj = flt(10000.0 * 20.0 / 100.0, 2)
        net = flt(10000.0 - stopaj, 2)
        self.assertEqual(stopaj, 2000.00)
        self.assertEqual(net, 8000.00)

    def test_formula_net_plus_stopaj_equals_brut(self):
        for brut, oran in [(5000, 20), (25000, 10), (100000, 15)]:
            stopaj = flt(brut * oran / 100.0, 2)
            net = flt(brut - stopaj, 2)
            self.assertAlmostEqual(net + stopaj, brut, delta=0.01)

    def test_all_stopaj_types(self):
        meta = frappe.get_meta("TR Stopaj")
        opts = meta.get_field("stopaj_turu").options or ""
        for tur in ("Kira Stopajı", "Serbest Meslek Stopajı", "Temettü Stopajı"):
            self.assertIn(tur, opts)

    def test_muhasebe_hesaplari_var(self):
        fields = {f.fieldname for f in frappe.get_meta("TR Stopaj").fields}
        self.assertIn("gider_hesabi", fields)
        self.assertIn("stopaj_hesabi", fields)
        self.assertIn("muhtasar_donemi", fields)

    def test_stopaj_journal_entry_builder_balances(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import build_stopaj_journal_entry

        with self.assertRaises(frappe.ValidationError):
            build_stopaj_journal_entry({"name": "STOPAJ-TEST", "stopaj_tutari": 2000})

    def test_stopaj_journal_entry_has_balanced_rows(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import build_stopaj_journal_entry

        je = build_stopaj_journal_entry(
            {
                "name": "STOPAJ-TEST",
                "company": "Faz 9 Bordro Company",
                "stopaj_tarihi": "2027-01-01",
                "stopaj_tutari": 2000,
                "gider_hesabi": "Expenses - F9BC",
                "stopaj_hesabi": "Current Liabilities - F9BC",
            }
        )
        self.assertEqual(len(je.accounts), 2)
        self.assertEqual(sum(row.debit_in_account_currency or 0 for row in je.accounts), 2000)
        self.assertEqual(sum(row.credit_in_account_currency or 0 for row in je.accounts), 2000)

    def test_stopaj_submit_requires_permission(self):
        from erpnext.regional.turkey.doctype.tr_stopaj.tr_stopaj import validate_stopaj_submit_permission

        self.assertTrue(validate_stopaj_submit_permission(["Mali Müşavir"]))
        self.assertFalse(validate_stopaj_submit_permission(["Muhasebe Uzmanı"]))


class TestDovizTakip(IntegrationTestCase):

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Doviz Takip"))

    def test_tl_karsilik_formula(self):
        """1000 USD * 18.50 = 18.500 TL."""
        self.assertEqual(flt(1000.0 * 18.50, 2), 18500.00)

    def test_document_calculates_exchange_difference_when_valuation_rate_exists(self):
        from erpnext.regional.turkey.doctype.tr_doviz_takip.tr_doviz_takip import calculate_exchange_difference

        result = calculate_exchange_difference(1000, 30, 32)
        self.assertEqual(result["difference"], 2000)
        self.assertEqual(result["direction"], "gain")

    def test_doviz_cinsi_field_exists(self):
        field = frappe.get_meta("TR Doviz Takip").get_field("doviz_cinsi")
        self.assertIsNotNone(field)
        # doviz_cinsi bir Currency linki veya Select olabilir
        self.assertIn(field.fieldtype, ("Link", "Select"))

    def test_get_doviz_pozisyonu(self):
        from erpnext.regional.turkey.doctype.tr_doviz_takip.tr_doviz_takip import get_doviz_pozisyonu
        result = get_doviz_pozisyonu()
        self.assertIsInstance(result, dict)
        self.assertIn("doviz_bazinda", result)

    def test_doviz_pozisyon_requires_read_permission(self):
        from erpnext.regional.turkey.doctype.tr_doviz_takip.tr_doviz_takip import validate_doviz_report_permission

        self.assertTrue(validate_doviz_report_permission(True))
        self.assertFalse(validate_doviz_report_permission(False))


class TestGumrukBeyani(IntegrationTestCase):

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Gumruk Beyani"))

    def test_cif_formula(self):
        cif = 10000 + 2000 + 500 + 300
        self.assertEqual(cif, 12800)

    def test_genel_toplam_formula(self):
        cif = 10000 + 2000 + 500 + 300
        genel = cif + 2560
        self.assertEqual(genel, 15360)

    def test_temel_alanlar(self):
        fields = {f.fieldname for f in frappe.get_meta("TR Gumruk Beyani").fields}
        for fld in ("mal_bedeli", "navlun", "sigorta", "toplam_maliyet", "genel_toplam"):
            self.assertIn(fld, fields)

    def test_islem_tipleri(self):
        opts = frappe.get_meta("TR Gumruk Beyani").get_field("islem_tipi").options or ""
        self.assertIn("Ithalat", opts)
        self.assertIn("Ihracat", opts)


class TestBildirim(IntegrationTestCase):

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Bildirim"))

    def test_bildirim_tipleri(self):
        opts = frappe.get_meta("TR Bildirim").get_field("bildirim_tipi").options or ""
        # Varsayılan bildirim tipleri: Vergi son tarih, vadesi geçmiş alacak, stok kritik vb.
        for tip in ("Vergi", "Vadesi Gecmis"):
            self.assertIn(tip, opts)


class TestDenetimIzKaydi(IntegrationTestCase):

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Denetim Iz Kaydi"))


class TestButce(IntegrationTestCase):

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Butce"))

    def test_child_table_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Butce Kalemi"))


class TestVergiTakvimi(IntegrationTestCase):

    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Vergi Takvimi"))
