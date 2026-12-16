from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase


class TestGumrukMaliyet(IntegrationTestCase):
    def test_equal_distribution(self):
        from erpnext.regional.turkey.gumruk_maliyet import calculate_allocated_costs

        result = calculate_allocated_costs(
            [{"mal_bedeli": 100, "agirlik": 10}, {"mal_bedeli": 300, "agirlik": 30}],
            navlun=100,
            sigorta=40,
            ardiye=20,
            diger_masraflar=0,
            method="Esit",
        )

        self.assertEqual([row["navlun_payi"] for row in result], [50.0, 50.0])
        self.assertEqual([row["sigorta_payi"] for row in result], [20.0, 20.0])
        self.assertEqual([row["toplam_maliyet"] for row in result], [180.0, 380.0])

    def test_value_ratio_distribution(self):
        from erpnext.regional.turkey.gumruk_maliyet import calculate_allocated_costs

        result = calculate_allocated_costs(
            [{"mal_bedeli": 100}, {"mal_bedeli": 300}],
            navlun=100,
            sigorta=40,
            ardiye=20,
            diger_masraflar=0,
            method="Mal Bedeli Oranı",
        )

        self.assertEqual([row["navlun_payi"] for row in result], [25.0, 75.0])
        self.assertEqual([row["toplam_maliyet"] for row in result], [140.0, 420.0])

    def test_weight_ratio_rejects_zero_total_weight(self):
        from erpnext.regional.turkey.gumruk_maliyet import calculate_allocated_costs

        with self.assertRaises(frappe.ValidationError):
            calculate_allocated_costs(
                [{"mal_bedeli": 100, "agirlik": 0}],
                navlun=100,
                sigorta=0,
                ardiye=0,
                diger_masraflar=0,
                method="Ağırlık Oranı",
            )

    def test_rounding_residual_reaches_last_item(self):
        from erpnext.regional.turkey.gumruk_maliyet import calculate_allocated_costs

        result = calculate_allocated_costs(
            [{"mal_bedeli": 1}, {"mal_bedeli": 1}, {"mal_bedeli": 1}],
            navlun=0.01,
            sigorta=0,
            ardiye=0,
            diger_masraflar=0,
            method="Mal Bedeli Oranı",
        )

        self.assertEqual(sum(row["navlun_payi"] for row in result), 0.01)
        self.assertEqual(result[-1]["navlun_payi"], 0.01)


class TestGumrukBeyani(IntegrationTestCase):
    def test_doctype_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Gumruk Beyani"))

    def test_item_table_exists(self):
        self.assertTrue(frappe.db.exists("DocType", "TR Gumruk Kalemi"))

    def test_import_requires_purchase_invoice(self):
        from erpnext.regional.turkey.doctype.tr_gumruk_beyani.tr_gumruk_beyani import validate_gumruk_document_links

        with self.assertRaises(frappe.ValidationError):
            validate_gumruk_document_links("Ithalat", None, None)

    def test_export_requires_sales_invoice(self):
        from erpnext.regional.turkey.doctype.tr_gumruk_beyani.tr_gumruk_beyani import validate_gumruk_document_links

        with self.assertRaises(frappe.ValidationError):
            validate_gumruk_document_links("Ihracat", None, None)

    def test_existing_formula_without_items_is_preserved(self):
        doc = frappe.get_doc(
            {
                "doctype": "TR Gumruk Beyani",
                "beyanname_no": "TEST-GUMRUK-001",
                "beyanname_tarihi": "2027-01-01",
                "islem_tipi": "Ithalat",
                "mal_bedeli": 10000,
                "navlun": 2000,
                "sigorta": 500,
                "ardiye": 300,
                "diger_masraflar": 0,
                "kdv_tutari": 2560,
                "purchase_invoice": "PINV-TEST",
            }
        )
        doc._hesapla_toplam()
        self.assertEqual(doc.toplam_maliyet, 12800)
        self.assertEqual(doc.genel_toplam, 15360)

    def test_item_rows_update_declaration_totals(self):
        doc = frappe.get_doc(
            {
                "doctype": "TR Gumruk Beyani",
                "beyanname_no": "TEST-GUMRUK-002",
                "beyanname_tarihi": "2027-01-01",
                "islem_tipi": "Ithalat",
                "navlun": 100,
                "purchase_invoice": "PINV-TEST",
                "kalemler": [
                    {"miktar": 2, "birim_fiyat": 100, "agirlik": 10},
                    {"miktar": 1, "birim_fiyat": 300, "agirlik": 20},
                ],
            }
        )
        doc.validate()
        self.assertEqual(doc.mal_bedeli, 500)
        self.assertEqual(sum(row.navlun_payi for row in doc.kalemler), 100)
        self.assertEqual(doc.toplam_maliyet, 600)

    def test_negative_item_values_are_rejected(self):
        doc = frappe.get_doc(
            {
                "doctype": "TR Gumruk Beyani",
                "beyanname_no": "TEST-GUMRUK-003",
                "beyanname_tarihi": "2027-01-01",
                "islem_tipi": "Ithalat",
                "purchase_invoice": "PINV-TEST",
                "kalemler": [{"miktar": 1, "birim_fiyat": -1}],
            }
        )
        with self.assertRaises(frappe.ValidationError):
            doc.validate()
