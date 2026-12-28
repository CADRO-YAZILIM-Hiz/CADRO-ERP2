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

	def test_tevkifat_xml_includes_withholding_tax_total(self):
		invoice = {
			"name": "SI-TEVKIFAT",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1110,
			"total_taxes_and_charges": 180,
			"is_tevkifat": 1,
			"withholding_tax_base": 1000,
			"withholding_tax_amount": 70,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "5015",
			"items": [],
			"taxes": [{"tax_amount": 180, "is_vat": 1}],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn("<cac:WithholdingTaxTotal>", xml)
		self.assertIn('<cbc:TaxableAmount currencyID="TRY">1000.00</cbc:TaxableAmount>', xml)
		self.assertIn('<cbc:TaxAmount currencyID="TRY">70.00</cbc:TaxAmount>', xml)
		self.assertIn("<cbc:TaxTypeCode>5015</cbc:TaxTypeCode>", xml)
		self.assertIn("<cac:TaxScheme>", xml)
		self.assertIn("<cbc:ID>601</cbc:ID>", xml)
		self.assertIn("<cbc:Name>STOPAJ</cbc:Name>", xml)
		self.assertIn('<cbc:TaxInclusiveAmount currencyID="TRY">1180.00</cbc:TaxInclusiveAmount>', xml)
		self.assertIn('<cbc:PayableAmount currencyID="TRY">1110.00</cbc:PayableAmount>', xml)

	def test_tevkifat_adds_withholding_only_when_grand_total_is_net(self):
		invoice = {
			"name": "SI-TEVKIFAT-NET",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1110,
			"total_taxes_and_charges": 180,
			"is_tevkifat": 1,
			"withholding_tax_base": 1000,
			"withholding_tax_amount": 70,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "5015",
			"items": [],
			"taxes": [{"tax_amount": 180, "account_head": "KDV - C"}],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			self.assertEqual(self.adapter._line_extension_amount(invoice), 1000)
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:TaxInclusiveAmount currencyID="TRY">1180.00</cbc:TaxInclusiveAmount>', xml)
		self.assertIn('<cbc:PayableAmount currencyID="TRY">1110.00</cbc:PayableAmount>', xml)

	def test_istisna_xml_includes_exemption_reason_code(self):
		invoice = {
			"name": "SI-ISTISNA",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1000,
			"total_taxes_and_charges": 0,
			"is_istisna": 1,
			"tax_exemption_reason_code": "301",
			"items": [],
			"taxes": [],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn("<cbc:TaxExemptionReasonCode>301</cbc:TaxExemptionReasonCode>", xml)
		self.assertIn("<cbc:ID>0015</cbc:ID>", xml)
		self.assertIn("<cbc:Name>KDV</cbc:Name>", xml)
		self.assertIn("<cbc:TaxTypeCode>0015</cbc:TaxTypeCode>", xml)

	def test_istisna_requires_exemption_reason_code(self):
		invoice = {
			"name": "SI-ISTISNA-MISSING-CODE",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1000,
			"total_taxes_and_charges": 0,
			"is_istisna": 1,
			"items": [],
			"taxes": [],
		}
		with self.assertRaises(frappe.ValidationError):
			self.adapter._build_ubl_tr_invoice(invoice)

	def test_istisna_rejects_nonzero_vat_total(self):
		invoice = {
			"name": "SI-ISTISNA-NONZERO-VAT",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1110,
			"total_taxes_and_charges": 180,
			"is_istisna": 1,
			"tax_exemption_reason_code": "301",
			"items": [],
			"taxes": [{"tax_amount": 180, "account_head": "KDV - C"}],
		}
		with self.assertRaises(frappe.ValidationError):
			self.adapter._build_ubl_tr_invoice(invoice)

	def test_istisna_ignores_non_vat_charges_when_validating_zero_vat(self):
		invoice = {
			"name": "SI-ISTISNA-FREIGHT",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1050,
			"total_taxes_and_charges": 50,
			"is_istisna": 1,
			"tax_exemption_reason_code": "301",
			"items": [],
			"taxes": [{"tax_amount": 50, "charge_type": "Actual", "account_head": "Freight - CADRO"}],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:TaxAmount currencyID="TRY">0.00</cbc:TaxAmount>', xml)

	def test_non_vat_charges_are_included_in_tevkifat_total_reconciliation(self):
		invoice = {
			"net_total": 1000,
			"grand_total": 1160,
			"total_taxes_and_charges": 230,
			"is_tevkifat": 1,
			"withholding_tax_base": 1000,
			"withholding_tax_amount": 70,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "5015",
			"items": [],
			"taxes": [
				{"tax_amount": 180, "tax_rate": 18, "account_head": "KDV - C"},
				{"tax_amount": 50, "charge_type": "Actual", "account_head": "Freight - C"},
			],
		}
		self.assertEqual(self.adapter._gross_vat_amount(invoice), 180)
		self.assertEqual(self.adapter._non_vat_charge_amount(invoice), 50)

	def test_percentage_non_vat_charge_is_not_treated_as_vat(self):
		self.assertFalse(self.adapter._is_vat_tax_row({"tax_rate": 10, "charge_type": "Actual"}))

	def test_invoice_lines_use_the_invoice_currency(self):
		xml = self.adapter._build_invoice_lines(
			{
				"currency": "USD",
				"items": [{"item_name": "Service", "qty": 1, "rate": 10, "amount": 10}],
			}
		)
		self.assertIn('currencyID="USD"', xml)
		self.assertNotIn('currencyID="TRY"', xml)

	def test_invoice_discount_is_forwarded_and_serialized_as_allowance(self):
		invoice = {
			"currency": "USD",
			"net_total": 90,
			"discount_amount": 10,
			"items": [],
		}
		self.assertIn("<cac:AllowanceCharge>", self.adapter._build_allowance_charge(invoice, "USD"))
		self.assertIn(
			"<cbc:ChargeIndicator>false</cbc:ChargeIndicator>",
			self.adapter._build_allowance_charge(invoice, "USD"),
		)
		self.assertIn(
			'<cbc:Amount currencyID="USD">10.00</cbc:Amount>',
			self.adapter._build_allowance_charge(invoice, "USD"),
		)

	def test_discount_is_reflected_once_in_legal_monetary_total(self):
		invoice = {
			"name": "SI-DISCOUNT-TOTAL",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 90,
			"grand_total": 106.2,
			"discount_amount": 11.8,
			"apply_discount_on": "Grand Total",
			"total_taxes_and_charges": 16.2,
			"items": [{"item_name": "Service", "qty": 1, "rate": 100, "amount": 100}],
			"taxes": [{"tax_amount": 16.2, "tax_amount_after_discount_amount": 16.2, "is_vat": 1}],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:LineExtensionAmount currencyID="TRY">100.00</cbc:LineExtensionAmount>', xml)
		self.assertIn('<cbc:AllowanceTotalAmount currencyID="TRY">10.00</cbc:AllowanceTotalAmount>', xml)
		self.assertIn('<cbc:TaxExclusiveAmount currencyID="TRY">90.00</cbc:TaxExclusiveAmount>', xml)
		self.assertIn('<cbc:TaxInclusiveAmount currencyID="TRY">106.20</cbc:TaxInclusiveAmount>', xml)
		self.assertIn("<cac:AllowanceCharge>", xml)

	def test_discounted_net_item_does_not_emit_document_allowance(self):
		invoice = {
			"currency": "TRY",
			"net_total": 90,
			"discount_amount": 10,
			"items": [{"amount": 90, "net_amount": 90}],
		}
		self.assertFalse(self.adapter._build_allowance_charge(invoice, "TRY"))

	def test_mixed_item_amount_representations_are_rejected(self):
		invoice = {
			"net_total": 180,
			"discount_amount": 20,
			"items": [
				{"amount": 90, "net_amount": 90},
				{"amount": 100},
			],
		}
		with self.assertRaises(frappe.ValidationError):
			self.adapter._line_extension_amount(invoice)

	def test_non_vat_charge_is_serialized_and_included_in_totals(self):
		invoice = {
			"name": "SI-FREIGHT",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1230,
			"total_taxes_and_charges": 230,
			"items": [],
			"taxes": [
				{"tax_amount": 180, "account_head": "KDV - C", "is_vat": 1},
				{"tax_amount": 50, "charge_type": "Actual", "account_head": "Freight - C"},
			],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:ChargeTotalAmount currencyID="TRY">50.00</cbc:ChargeTotalAmount>', xml)
		self.assertIn("<cbc:ChargeIndicator>true</cbc:ChargeIndicator>", xml)
		self.assertIn('<cbc:TaxExclusiveAmount currencyID="TRY">1050.00</cbc:TaxExclusiveAmount>', xml)
		self.assertIn('<cbc:TaxInclusiveAmount currencyID="TRY">1230.00</cbc:TaxInclusiveAmount>', xml)

	def test_negative_non_vat_adjustment_is_serialized_as_allowance(self):
		invoice = {
			"currency": "TRY",
			"net_total": 1000,
			"grand_total": 1130,
			"items": [],
			"taxes": [
				{"tax_amount": 180, "account_head": "KDV - C", "is_vat": 1},
				{"tax_amount": -50, "account_head": "Discount Tax - C"},
			],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:Amount currencyID="TRY">50.00</cbc:Amount>', xml)
		self.assertIn('<cbc:AllowanceTotalAmount currencyID="TRY">50.00</cbc:AllowanceTotalAmount>', xml)
		self.assertIn('<cbc:TaxExclusiveAmount currencyID="TRY">950.00</cbc:TaxExclusiveAmount>', xml)
		self.assertIn('<cbc:TaxInclusiveAmount currencyID="TRY">1130.00</cbc:TaxInclusiveAmount>', xml)

	def test_other_tax_is_emitted_in_tax_total(self):
		invoice = {
			"currency": "TRY",
			"net_total": 1000,
			"grand_total": 1230,
			"items": [],
			"taxes": [
				{"tax_amount": 180, "is_vat": 1},
				{"tax_amount": 50, "tax_type_code": "9015", "account_head": "ÖTV - C"},
				{"tax_amount": 0, "charge_type": "Actual", "account_head": "Freight - C"},
			],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:TaxAmount currencyID="TRY">230.00</cbc:TaxAmount>', xml)

	def test_other_tax_requires_supported_positive_code(self):
		with self.assertRaises(frappe.ValidationError):
			self.adapter._other_tax_code({"taxes": [{"tax_amount": 50, "account_head": "ÖTV - C"}]})
		with self.assertRaises(frappe.ValidationError):
			self.adapter._other_tax_code(
				{
					"taxes": [
						{"tax_amount": 50, "tax_type_code": "9015"},
						{"tax_amount": 20, "tax_type_code": "9020"},
					]
				}
			)
		self.assertEqual(
			self.adapter._other_tax_code(
				{
					"taxes": [
						{"tax_amount": 50, "tax_type_code": "9015"},
						{"tax_amount": -20, "tax_type_code": "<bad>"},
					]
				}
			),
			"9015",
		)
		with self.assertRaises(frappe.ValidationError):
			self.adapter._other_tax_code({"taxes": [{"tax_amount": 50, "tax_type_code": "9999"}]})
		with self.assertRaises(frappe.ValidationError):
			self.adapter._other_tax_code({"taxes": [{"tax_amount": 50, "tax_type_code": "９０１５"}]})

	def test_allowance_charge_is_before_tax_total(self):
		invoice = {"currency": "TRY", "net_total": 90, "discount_amount": 10, "items": []}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertLess(xml.index("<cac:AllowanceCharge>"), xml.index("<cac:TaxTotal>"))

	def test_tax_inclusive_item_uses_forwarded_tax_exclusive_amount(self):
		invoice = {
			"currency": "TRY",
			"net_total": 100,
			"grand_total": 118,
			"items": [{"item_name": "Service", "qty": 1, "rate": 118, "amount": 118, "net_amount": 100}],
			"taxes": [{"tax_amount": 18, "is_vat": 1}],
		}
		self.assertIn(">100.00</cbc:LineExtensionAmount>", self.adapter._build_invoice_lines(invoice))

	def test_cash_discount_is_reconciled_without_reducing_gross_tax(self):
		invoice = {
			"currency": "TRY",
			"net_total": 1000,
			"grand_total": 1100,
			"is_tevkifat": 1,
			"is_cash_or_non_trade_discount": 1,
			"discount_amount": 10,
			"withholding_tax_base": 1000,
			"withholding_tax_amount": 70,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "5015",
			"items": [],
			"taxes": [{"tax_amount": 180, "is_vat": 1}],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:TaxInclusiveAmount currencyID="TRY">1180.00</cbc:TaxInclusiveAmount>', xml)

	def test_no_items_ordinary_discount_keeps_discount_in_line_extension(self):
		invoice = {"net_total": 90, "discount_amount": 10, "items": []}
		self.assertEqual(self.adapter._line_extension_amount(invoice), 100)
		self.assertEqual(self.adapter._allowance_amount(invoice, 100), 10)

	def test_allowance_amount_precedes_base_amount(self):
		xml = self.adapter._build_allowance_charge({"net_total": 90, "discount_amount": 10}, "TRY")
		self.assertLess(xml.index("<cbc:Amount"), xml.index("<cbc:BaseAmount"))

	def test_gross_vat_prefers_zero_adjusted_tax_amount(self):
		invoice = {
			"total_taxes_and_charges": 180,
			"taxes": [
				{
					"tax_amount": 180,
					"tax_amount_after_discount_amount": 0,
					"account_head": "KDV - C",
				}
			],
		}
		self.assertEqual(self.adapter._gross_vat_amount(invoice), 0)

	def test_explicit_vat_flag_is_forwarded_even_when_false(self):
		field_values = {}

		class Meta:
			@staticmethod
			def has_field(field):
				return False

		tax = SimpleNamespace(
			tax_amount=50,
			tax_rate=18,
			tax_amount_after_discount_amount=0,
			is_vat=0,
		)
		si = SimpleNamespace(
			name="SI-001",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer Name",
			net_total=100,
			grand_total=100,
			total_taxes_and_charges=0,
			is_return=0,
			items=[],
			taxes=[tax],
			meta=Meta(),
			get=lambda field: field_values.get(field),
		)
		with patch.object(frappe.db, "get_value", side_effect=["1234567890", "9876543210"]):
			data = build_einvoice_invoice_data(si)
		self.assertEqual(data["taxes"][0]["is_vat"], 0)

	def test_standard_tax_rate_is_forwarded_when_tax_rate_is_missing(self):
		class Meta:
			@staticmethod
			def has_field(field):
				return False

		tax = SimpleNamespace(tax_amount=50, rate=10, tax_amount_after_discount_amount=50)
		si = SimpleNamespace(
			name="SI-RATE",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer Name",
			net_total=100,
			grand_total=150,
			total_taxes_and_charges=50,
			is_return=0,
			items=[],
			taxes=[tax],
			meta=Meta(),
			get=lambda field: None,
		)
		with patch.object(frappe.db, "get_value", side_effect=["1234567890", "9876543210"]):
			data = build_einvoice_invoice_data(si)
		self.assertEqual(data["taxes"][0]["tax_rate"], 10)

	def test_gross_vat_does_not_use_company_currency_base_amount(self):
		invoice = {
			"total_taxes_and_charges": 0,
			"taxes": [{"base_tax_amount_after_discount_amount": 180, "account_head": "KDV - C"}],
		}
		self.assertEqual(self.adapter._gross_vat_amount(invoice), 0)

	def test_tevkifat_xml_excludes_withholding_tax_from_gross_vat(self):
		invoice = {
			"name": "SI-TEVKIFAT-GROSS",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 1000,
			"grand_total": 1110,
			"total_taxes_and_charges": 250,
			"is_tevkifat": 1,
			"withholding_tax_base": 1000,
			"withholding_tax_amount": 70,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "5015",
			"items": [],
			"taxes": [
				{"tax_amount": 180, "tax_rate": 18, "account_head": "KDV - C"},
				{"tax_amount": 70, "tax_rate": 7, "account_head": "Tevkifat Payable - C"},
			],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:TaxAmount currencyID="TRY">180.00</cbc:TaxAmount>', xml)
		self.assertIn('<cbc:PayableAmount currencyID="TRY">1110.00</cbc:PayableAmount>', xml)

	def test_tevkifat_xml_uses_discount_adjusted_vat_amount(self):
		invoice = {
			"name": "SI-TEVKIFAT-DISCOUNT",
			"posting_date": "2026-12-25",
			"currency": "TRY",
			"company": "CADRO",
			"customer": "CUST",
			"net_total": 900,
			"grand_total": 999,
			"total_taxes_and_charges": 162,
			"is_tevkifat": 1,
			"withholding_tax_base": 900,
			"withholding_tax_amount": 63,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "5015",
			"items": [],
			"taxes": [
				{
					"tax_amount": 180,
					"tax_amount_after_discount_amount": 162,
					"base_tax_amount_after_discount_amount": 162,
					"account_head": "KDV - C",
				},
				{"tax_amount": 63, "account_head": "Tevkifat Payable - C"},
			],
		}
		with (
			patch.object(self.adapter, "_get_company_tax_id", return_value="1234567890"),
			patch.object(self.adapter, "_get_customer_tax_id", return_value="9876543210"),
		):
			xml = self.adapter._build_ubl_tr_invoice(invoice)
		self.assertIn('<cbc:TaxAmount currencyID="TRY">162.00</cbc:TaxAmount>', xml)

	def test_withholding_category_resolves_named_code(self):
		code = self.adapter._normalize_withholding_category("5015 Tevkifat")
		self.assertEqual(code, "5015")

	def test_tevkifat_requires_amount_and_rate(self):
		invoice = {
			"is_tevkifat": 1,
			"tax_withholding_category": "5015",
			"items": [],
		}
		with self.assertRaises(frappe.ValidationError):
			self.adapter._build_ubl_tr_invoice(invoice)

	def test_tevkifat_category_must_resolve_to_a_gib_code(self):
		invoice = {
			"is_tevkifat": 1,
			"withholding_tax_base": 100,
			"withholding_tax_amount": 7,
			"withholding_tax_rate": 7,
			"tax_withholding_category": "Bilinmeyen Kategori",
			"items": [],
		}
		with self.assertRaises(frappe.ValidationError):
			self.adapter._build_ubl_tr_invoice(invoice)


class TestGIBInvoiceDataForwarding(unittest.TestCase):
	def test_special_fields_are_forwarded_to_adapter_payload(self):
		field_values = {
			"gib_invoice_type": "",
			"is_export": 1,
			"tax_withholding_category": "5015",
			"withholding_tax_base": 100,
			"withholding_tax_amount": 7,
			"withholding_tax_rate": 7,
			"tax_exemption_reason_code": "301",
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
			taxes=[SimpleNamespace(tax_amount=7, tax_rate=7, tax_amount_after_discount_amount=7, is_vat=1)],
			meta=Meta(),
			get=lambda field: field_values.get(field),
		)
		with patch.object(frappe.db, "get_value", side_effect=["1234567890", "9876543210"]):
			data = build_einvoice_invoice_data(si)

		self.assertEqual(data["is_export"], 1)
		self.assertEqual(data["tax_withholding_category"], "5015")
		self.assertEqual(data["taxes"][0]["tax_amount_after_discount_amount"], 7)
		self.assertEqual(data["taxes"][0]["is_vat"], 1)
		self.assertEqual(data["withholding_tax_amount"], 7)
		self.assertEqual(data["tax_exemption_reason_code"], "301")
		self.assertEqual(data["is_istisna"], 1)
		self.assertEqual(data["ozel_matrah"], 1)
