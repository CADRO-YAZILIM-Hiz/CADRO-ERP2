from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from erpnext.regional.turkey.e_document_contract import build_einvoice_invoice_data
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
		for field in ("withholding_category", "tax_withholding_category"):
			with self.subTest(field=field):
				self.assertEqual(
					self.adapter._determine_invoice_type({field: "5015 Tevkifat"}),
					"TEVKIFAT",
				)

	def test_istisna_and_custom_tax_base_are_detected(self):
		self.assertEqual(self.adapter._determine_invoice_type({"is_istisna": 1}), "ISTISNA")
		self.assertEqual(self.adapter._determine_invoice_type({"ozel_matrah": 1}), "OZELMATRAH")

	def test_unknown_invoice_defaults_to_sales(self):
		self.assertEqual(self.adapter._determine_invoice_type({}), "SATIS")


class TestGIBInvoiceDataForwarding(unittest.TestCase):
	def test_special_fields_are_forwarded_to_adapter_payload(self):
		field_values = {
			"gib_invoice_type": "",
			"is_export": 1,
			"tax_withholding_category": "5015",
			"is_istisna": 1,
			"ozel_matrah": 1,
		}

		class Meta:
			@staticmethod
			def has_field(field):
				return field in field_values

		si = SimpleNamespace(
			name="SI-001",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer Name",
			net_total=100,
			grand_total=118,
			total_taxes_and_charges=18,
			is_return=0,
			items=[],
			taxes=[],
			meta=Meta(),
			get=lambda field: field_values.get(field),
		)
		with patch.object(frappe.db, "get_value", side_effect=["1234567890", "9876543210"]):
			data = build_einvoice_invoice_data(si)

		self.assertEqual(data["is_export"], 1)
		self.assertEqual(data["tax_withholding_category"], "5015")
		self.assertEqual(data["is_istisna"], 1)
		self.assertEqual(data["ozel_matrah"], 1)
