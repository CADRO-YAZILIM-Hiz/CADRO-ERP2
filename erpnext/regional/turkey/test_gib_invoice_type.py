from __future__ import annotations

import unittest

from erpnext.regional.turkey.gib_adapter import GIBEInvoiceAdapter


class TestGIBInvoiceType(unittest.TestCase):
	def setUp(self):
		self.adapter = GIBEInvoiceAdapter()

	def test_explicit_invoice_type_code_wins(self):
		self.assertEqual(
			self.adapter._determine_invoice_type({"gib_invoice_type": "OZELMATRAH"}),
			"OZELMATRAH",
		)

	def test_return_and_export_take_precedence(self):
		self.assertEqual(self.adapter._determine_invoice_type({"is_return": 1, "is_export": 1}), "IADE")
		self.assertEqual(self.adapter._determine_invoice_type({"is_export": 1}), "IHRACAT")

	def test_tevkifat_is_detected_from_invoice_fields(self):
		self.assertEqual(
			self.adapter._determine_invoice_type({"withholding_category": "5015 Tevkifat"}),
			"TEVKIFAT",
		)

	def test_istisna_and_custom_tax_base_are_detected(self):
		self.assertEqual(self.adapter._determine_invoice_type({"is_istisna": 1}), "ISTISNA")
		self.assertEqual(self.adapter._determine_invoice_type({"ozel_matrah": 1}), "OZELMATRAH")

	def test_unknown_invoice_defaults_to_sales(self):
		self.assertEqual(self.adapter._determine_invoice_type({}), "SATIS")
