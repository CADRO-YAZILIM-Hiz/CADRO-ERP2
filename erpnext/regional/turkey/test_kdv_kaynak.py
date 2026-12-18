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
			sum_invoice_vat(
				[{"docstatus": 1, "posting_date": "2027-01-01", "company": "C", "vat": -1}], "C", "2027-01"
			)

	def test_out_of_scope_negative_rows_are_ignored(self):
		from erpnext.regional.turkey.kdv_iade import sum_invoice_vat

		row = {"docstatus": 1, "posting_date": "2027-01-01", "company": "C", "vat": -1}
		rows = [dict(row, docstatus=0), dict(row, company="D"), dict(row, posting_date="2026-12-31")]
		self.assertEqual(sum_invoice_vat(rows, "C", "2027-01"), 0)

	def test_invalid_month_is_rejected_even_without_invoices(self):
		from erpnext.regional.turkey.kdv_iade import KdvIadeError, sum_invoice_vat

		for period in ("2027-00", "2027-13", "abcd-01", "2027-1"):
			with self.subTest(period=period), self.assertRaises(KdvIadeError):
				sum_invoice_vat([], "C", period)

	def test_credit_note_vat_reduces_period_output_vat(self):
		from erpnext.regional.turkey.kdv_iade import sum_invoice_vat

		invoices = [
			{"docstatus": 1, "posting_date": "2027-01-05", "company": "C", "vat": 1000, "is_return": 0},
			{"docstatus": 1, "posting_date": "2027-01-20", "company": "C", "vat": -200, "is_return": 1},
		]
		self.assertEqual(sum_invoice_vat(invoices, "C", "2027-01"), 800)
