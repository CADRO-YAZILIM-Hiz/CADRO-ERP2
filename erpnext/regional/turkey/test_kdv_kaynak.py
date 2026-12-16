from __future__ import annotations

import unittest


class TestKdvKaynak(unittest.TestCase):
    def test_sum_invoice_vat_uses_submitted_period_rows(self):
        from erpnext.regional.turkey.kdv_iade import sum_invoice_vat

        invoices = [
            {"docstatus": 1, "posting_date": "2027-01-05", "company": "Faz 9 Bordro Company", "vat": 1000},
            {"docstatus": 1, "posting_date": "2027-01-31", "company": "Faz 9 Bordro Company", "vat": 500},
            {"docstatus": 1, "posting_date": "2027-02-01", "company": "Faz 9 Bordro Company", "vat": 900},
        ]
        self.assertEqual(sum_invoice_vat(invoices, "Faz 9 Bordro Company", "2027-01"), 1500)

    def test_invoice_vat_rejects_negative_amount(self):
        from erpnext.regional.turkey.kdv_iade import KdvIadeError, sum_invoice_vat

        with self.assertRaises(KdvIadeError):
            sum_invoice_vat([{"docstatus": 1, "posting_date": "2027-01-01", "vat": -1}], "Company", "2027-01")

    def test_credit_note_vat_reduces_period_output_vat(self):
        from erpnext.regional.turkey.kdv_iade import sum_invoice_vat

        invoices = [
            {"docstatus": 1, "posting_date": "2027-01-05", "company": "C", "vat": 1000, "is_return": 0},
            {"docstatus": 1, "posting_date": "2027-01-20", "company": "C", "vat": -200, "is_return": 1},
        ]
        self.assertEqual(sum_invoice_vat(invoices, "C", "2027-01"), 800)
