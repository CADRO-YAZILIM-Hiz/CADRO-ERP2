# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Unit tests for Parasut e-invoice adapter.

These tests mock HTTP calls — no real Parasut API calls are made.
"""

from __future__ import annotations

import io
import json
import traceback
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, mock_open, patch

import frappe

from erpnext.regional.turkey.e_document_contract import DocumentStatus, build_einvoice_invoice_data
from erpnext.regional.turkey.parasut_adapter import (
	ParasutEArsivAdapter,
	ParasutEInvoiceAdapter,
	ParasutEIrsaliyeAdapter,
	_map_parasut_status,
)

# Sample invoice data matching what send_einvoice() in e_document_contract.py produces
SAMPLE_INVOICE = {
	"name": "FAT-2026-00042",
	"posting_date": "2026-11-29",
	"currency": "TRY",
	"company": "CADRO Teknoloji A.S.",
	"customer": "MUSTERI-001",
	"customer_name": "Ornek Musteri A.S.",
	"net_total": 10000.0,
	"grand_total": 12000.0,
	"total_taxes_and_charges": 2000.0,
	"company_tax_id": "1234567890",
	"customer_tax_id": "9876543210",
	"is_return": False,
	"items": [
		{"item_name": "Test Urun 1", "qty": 10, "rate": 1000, "amount": 10000},
	],
	"taxes": [
		{"tax_rate": 20.0, "tax_amount": 2000, "is_vat": 1},
	],
}


class TestParasutStatusMapping(unittest.TestCase):
	"""Status string mapping tests — no HTTP calls."""

	def test_known_statuses_map_correctly(self):
		self.assertEqual(_map_parasut_status("draft"), DocumentStatus.QUEUED)
		self.assertEqual(_map_parasut_status("sent"), DocumentStatus.PROCESSING)
		self.assertEqual(_map_parasut_status("accepted"), DocumentStatus.ACCEPTED)
		self.assertEqual(_map_parasut_status("rejected"), DocumentStatus.REJECTED)
		self.assertEqual(_map_parasut_status("cancelled"), DocumentStatus.CANCELLED)
		self.assertEqual(_map_parasut_status("error"), DocumentStatus.FAILED)

	def test_unknown_status_defaults_to_processing(self):
		self.assertEqual(_map_parasut_status("bilinmeyen_durum"), DocumentStatus.PROCESSING)

	def test_empty_status_defaults_to_processing(self):
		self.assertEqual(_map_parasut_status(""), DocumentStatus.PROCESSING)

	def test_alternate_spellings(self):
		self.assertEqual(_map_parasut_status("canceled"), DocumentStatus.CANCELLED)
		self.assertEqual(_map_parasut_status("approved"), DocumentStatus.ACCEPTED)
		self.assertEqual(_map_parasut_status("denied"), DocumentStatus.REJECTED)
		self.assertEqual(_map_parasut_status("failed"), DocumentStatus.FAILED)
		self.assertEqual(_map_parasut_status("waiting"), DocumentStatus.QUEUED)
		self.assertEqual(_map_parasut_status("processing"), DocumentStatus.PROCESSING)


class TestParasutAdapterInit(unittest.TestCase):
	"""Adapter initialization tests."""

	def test_init_with_key_and_url(self):
		adapter = ParasutEInvoiceAdapter(
			api_key="test-key-123",
			base_url="https://api.parasut.com/v4",
		)
		self.assertEqual(adapter._api_key, "test-key-123")
		self.assertEqual(adapter._base_url, "https://api.parasut.com/v4")

	def test_http_error_does_not_expose_api_key(self):
		adapter = ParasutEInvoiceAdapter(
			api_key="secret-parasut-token",
			base_url="https://api.parasut.com/v4",
		)
		with patch("urllib.request.urlopen", side_effect=RuntimeError("secret-parasut-token")):
			with self.assertRaises(RuntimeError) as context:
				adapter._request("GET", "https://api.parasut.com/v4/e_invoices/1")
		self.assertNotIn("secret-parasut-token", str(context.exception))

	@patch("urllib.request.urlopen")
	def test_http_error_body_does_not_reach_runtime_error(self, mock_urlopen):
		import urllib.error

		adapter = ParasutEInvoiceAdapter(api_key="secret-parasut-token")
		mock_urlopen.return_value.__enter__.side_effect = urllib.error.HTTPError(
			url="", code=401, msg="Unauthorized", hdrs=None, fp=None
		)
		with self.assertRaises(RuntimeError) as context:
			adapter._request("GET", "https://api.parasut.com/v4/e_invoices/1")
		self.assertNotIn("secret-parasut-token", str(context.exception))

	@patch("urllib.request.urlopen")
	def test_http_error_traceback_does_not_expose_token(self, mock_urlopen):
		import urllib.error

		body = io.BytesIO(b'{"error":"secret-parasut-token"}')
		error = urllib.error.HTTPError(
			url="https://api.parasut.com/v4/e_invoices",
			code=401,
			msg="Unauthorized secret-parasut-token",
			hdrs=None,
			fp=body,
		)
		mock_urlopen.return_value.__enter__.side_effect = error
		adapter = ParasutEInvoiceAdapter(api_key="secret-parasut-token")
		with self.assertRaises(RuntimeError) as context:
			adapter._request("GET", "https://api.parasut.com/v4/e_invoices/1", retry=False)
		formatted_traceback = "".join(traceback.format_exception(context.exception))
		self.assertNotIn("secret-parasut-token", formatted_traceback)

	@patch("urllib.request.urlopen", side_effect=RuntimeError("secret-parasut-token"))
	def test_single_attempt_retries_report_correct_count_and_hide_cause(self, mock_urlopen):
		adapter = ParasutEInvoiceAdapter(api_key="secret-parasut-token")
		with self.assertRaises(RuntimeError) as context:
			adapter._request("POST", "https://api.parasut.com/v4/e_invoices", retry=False)
		formatted_traceback = "".join(traceback.format_exception(context.exception))
		self.assertNotIn("secret-parasut-token", formatted_traceback)
		self.assertEqual(str(context.exception), "Parasut API unreachable after 1 attempt")
		mock_urlopen.assert_called_once()

	def test_init_defaults_to_sandbox(self):
		adapter = ParasutEInvoiceAdapter()
		self.assertEqual(adapter._base_url, "https://api.parasut.com/v4")

	def test_init_strips_trailing_slash(self):
		adapter = ParasutEInvoiceAdapter(base_url="https://api.parasut.com/v4/")
		self.assertEqual(adapter._base_url, "https://api.parasut.com/v4")


class TestParasutBuildPayload(unittest.TestCase):
	"""Payload construction tests — no HTTP calls."""

	def test_build_invoice_payload_structure(self):
		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		payload = adapter._build_einvoice_payload(SAMPLE_INVOICE)

		self.assertIn("data", payload)
		self.assertEqual(payload["data"]["type"], "e_invoices")

		attrs = payload["data"]["attributes"]
		self.assertEqual(attrs["invoice_number"], "FAT-2026-00042")
		self.assertEqual(attrs["customer_name"], "Ornek Musteri A.S.")
		self.assertEqual(attrs["total"], 12000.0)
		self.assertEqual(attrs["currency"], "TRY")
		self.assertEqual(attrs["invoice_type"], "SATIS")

		self.assertEqual(len(attrs["items"]), 1)
		self.assertEqual(attrs["items"][0]["item_code"], "Test Urun 1")
		self.assertEqual(attrs["items"][0]["quantity"], 10)
		self.assertEqual(attrs["items"][0]["unit_price"], 1000)
		self.assertEqual(len(SAMPLE_INVOICE["items"]), 1)

	def test_build_return_invoice_has_iade_type(self):
		return_invoice = {**SAMPLE_INVOICE, "is_return": True}
		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		payload = adapter._build_einvoice_payload(return_invoice)
		self.assertEqual(payload["data"]["attributes"]["invoice_type"], "IADE")

	def test_build_payload_handles_empty_items(self):
		empty = {**SAMPLE_INVOICE, "items": [], "taxes": []}
		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		payload = adapter._build_einvoice_payload(empty)
		self.assertEqual(payload["data"]["attributes"]["items"], [])

	def test_build_payload_uses_zero_tax_rate_when_taxes_are_empty(self):
		invoice = {
			**SAMPLE_INVOICE,
			"taxes": [],
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 0.0)

	def test_build_payload_uses_each_item_tax_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": 20},
				{"item_name": "B", "qty": 1, "rate": 20, "amount": 20, "tax_rate": 10},
			],
			"taxes": [{"tax_rate": 20}, {"tax_rate": 10}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual([item["tax_rate"] for item in payload["data"]["attributes"]["items"]], [20.0, 10.0])

	def test_production_invoice_items_can_carry_tax_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": 20}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_item_tax_rate_mapping_is_normalized(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": {"KDV": 20}}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_item_tax_rate_json_string_is_normalized(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": '{"VAT": 20}'}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_invalid_item_tax_rate_defaults_to_zero(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": "invalid"}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 0.0)

	def test_empty_item_override_uses_invoice_vat_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10}],
			"taxes": [{"tax_rate": 20, "tax_amount": 2, "is_vat": 1}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_multiple_invoice_vat_rates_are_rejected_without_item_mapping(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10}],
			"taxes": [{"is_vat": 1, "tax_rate": 10}, {"is_vat": 1, "tax_rate": 20}],
		}
		with self.assertRaises(frappe.ValidationError):
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)

	def test_invoice_fallback_rejects_duplicate_rate_vat_rows(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10}],
			"taxes": [{"is_vat": 1, "tax_rate": 10}, {"is_vat": 1, "tax_rate": 10}],
		}
		with self.assertRaises(frappe.ValidationError):
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)

	def test_empty_item_mapping_uses_production_tax_rate_shape(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": {}}],
			"taxes": [{"tax_rate": 20, "tax_amount": 2, "is_vat": 1}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_empty_prod_item_mapping_uses_invoice_vat_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": "{}"}],
			"taxes": [{"tax_rate": 20, "tax_amount": 2, "is_vat": 1}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_mapped_item_does_not_suppress_another_items_fallback(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": "{}"},
				{"item_name": "B", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"VAT": 10}'},
			],
			"taxes": [{"tax_rate": 20, "tax_amount": 2, "is_vat": 1}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual([item["tax_rate"] for item in payload["data"]["attributes"]["items"]], [20.0, 10.0])

	def test_legacy_mapping_works_when_production_mapping_key_is_empty(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": "{}",
					"tax_rate": {"VAT": 10},
				}
			],
			"taxes": [{"tax_rate": 20, "tax_amount": 2, "is_vat": 1}],
		}
		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		with patch.object(adapter, "_resolve_invoice_tax_rate") as resolve_invoice_tax_rate:
			payload = adapter._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 10.0)
		resolve_invoice_tax_rate.assert_not_called()

	def test_builder_forwards_item_tax_rate_mapping(self):
		item = SimpleNamespace(
			item_name="A", item_code="A", qty=1, rate=10, amount=10, item_tax_rate='{"VAT": 10}'
		)
		si = SimpleNamespace(
			name="SI-ITEM-TAX",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer",
			net_total=10,
			grand_total=12,
			total_taxes_and_charges=2,
			is_return=0,
			items=[item],
			taxes=[],
			meta=SimpleNamespace(has_field=lambda field: False),
		)
		with patch.object(frappe.db, "get_value", side_effect=["1", "2"]):
			data = build_einvoice_invoice_data(si)
		self.assertEqual(data["items"][0]["item_tax_rate"], '{"VAT": 10}')

	def test_builder_resolves_vat_from_company_account_metadata(self):
		rows = [
			SimpleNamespace(
				account_head="KDV - CADRO",
				rate=20,
				tax_amount=2,
				charge_type="On Net Total",
				is_tax_withholding_account=0,
			),
			SimpleNamespace(
				account_head="OTV - CADRO",
				rate=10,
				tax_amount=1,
				charge_type="On Net Total",
				is_tax_withholding_account=0,
			),
		]
		si = SimpleNamespace(
			name="SI-VAT-METADATA",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer",
			net_total=10,
			grand_total=13,
			total_taxes_and_charges=3,
			is_return=0,
			items=[],
			taxes=rows,
			meta=SimpleNamespace(has_field=lambda field: False),
		)

		def mock_get_all(doctype, filters, *, fields):
			self.assertEqual(doctype, "Account")
			self.assertEqual(filters["company"], "CADRO")
			self.assertEqual(filters["name"], ["in", ["KDV - CADRO", "OTV - CADRO"]])
			self.assertNotIn("account_number", filters)
			self.assertEqual(filters["account_type"], "Tax")
			self.assertEqual(fields, ["name", "account_number", "account_type"])
			return [
				SimpleNamespace(name="KDV - CADRO", account_number="391.01.04", account_type="Tax"),
				SimpleNamespace(name="OTV - CADRO", account_number="360", account_type="Tax"),
			]

		with (
			patch.object(frappe.db, "get_value", side_effect=["1", "2"]),
			patch.object(frappe, "get_all", side_effect=mock_get_all),
		):
			data = build_einvoice_invoice_data(si)
		self.assertEqual([row["is_vat"] for row in data["taxes"]], [1, 0])
		self.assertEqual([row["tax_rate"] for row in data["taxes"]], [20, 10])

	def test_builder_preserves_explicit_vat_without_account_lookup(self):
		si = SimpleNamespace(
			name="SI-EXPLICIT-VAT",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer",
			net_total=10,
			grand_total=12,
			total_taxes_and_charges=2,
			is_return=0,
			items=[],
			taxes=[SimpleNamespace(tax_rate=20, tax_amount=2, is_vat=1)],
			meta=SimpleNamespace(has_field=lambda field: False),
		)
		with (
			patch.object(frappe.db, "get_value", side_effect=["1", "2"]),
			patch.object(frappe, "get_all", return_value=[]) as get_all,
		):
			data = build_einvoice_invoice_data(si)
		self.assertEqual(data["taxes"][0]["is_vat"], 1)
		get_all.assert_not_called()

	def test_builder_preserves_explicit_non_vat_on_vat_root_account(self):
		si = SimpleNamespace(
			name="SI-EXPLICIT-NON-VAT",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer",
			net_total=10,
			grand_total=11,
			total_taxes_and_charges=1,
			is_return=0,
			items=[],
			taxes=[SimpleNamespace(tax_rate=10, tax_amount=1, is_vat=0, account_head="391 - Charge")],
			meta=SimpleNamespace(has_field=lambda field: False),
		)
		with (
			patch.object(frappe.db, "get_value", side_effect=["1", "2"]),
			patch.object(frappe, "get_all", return_value=[]) as get_all,
		):
			data = build_einvoice_invoice_data(si)
		self.assertEqual(data["taxes"][0]["is_vat"], 0)
		get_all.assert_not_called()

	def test_unnumbered_account_keeps_unknown_vat_and_builder_payload_fails(self):
		si = SimpleNamespace(
			name="SI-UNNUMBERED-TAX",
			posting_date="2026-12-25",
			currency="TRY",
			company="CADRO",
			customer="Customer",
			customer_name="Customer",
			net_total=10,
			grand_total=12,
			total_taxes_and_charges=2,
			is_return=0,
			items=[
				SimpleNamespace(item_name="A", item_code="A", qty=1, rate=10, amount=10, item_tax_rate="{}")
			],
			taxes=[
				SimpleNamespace(
					rate=20,
					tax_amount=2,
					account_head="Numarasız KDV",
					charge_type="On Net Total",
					is_tax_withholding_account=0,
					account_type="Tax",
				)
			],
			meta=SimpleNamespace(has_field=lambda field: False),
		)
		account = SimpleNamespace(name="Numarasız KDV", account_number=None, account_type="Tax")
		with (
			patch.object(frappe.db, "get_value", side_effect=["1", "2"]),
			patch.object(frappe, "get_all", return_value=[account]),
		):
			data = build_einvoice_invoice_data(si)
		self.assertIsNone(data["taxes"][0]["is_vat"])
		with self.assertRaises(frappe.ValidationError) as context:
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(data)
		self.assertIn("KDV sınıflandırılamayan", str(context.exception))

	def test_compound_item_tax_mapping_is_rejected(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "tax_rate": {"KDV": 20, "OTV": 10}}
			],
		}
		with self.assertRaises(frappe.ValidationError):
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)

	def test_item_vat_account_override_ignores_freight_charge(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": '{"KDV": 10, "Freight": 0}',
				}
			],
			"taxes": [
				{
					"account_head": "KDV",
					"charge_type": "On Net Total",
					"is_vat": 1,
					"tax_rate": 20,
					"tax_amount": 2,
				},
				{
					"account_head": "Freight",
					"is_vat": 0,
					"charge_type": "Actual",
					"tax_rate": 0,
					"tax_amount": 2,
				},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 10.0)

	def test_unmapped_item_ignores_invoice_actual_freight_row(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": "{}"}],
			"taxes": [
				{
					"account_head": "KDV",
					"charge_type": "On Net Total",
					"is_vat": 1,
					"tax_rate": 20,
					"tax_amount": 2,
				},
				{"account_head": "Freight", "charge_type": "Actual", "tax_rate": 0, "tax_amount": 2},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_not_applicable_vat_uses_other_applicable_vat_account(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": '{"KDV20": "N/A", "KDV10": 10}',
				}
			],
			"taxes": [
				{"account_head": "KDV20", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{"account_head": "KDV10", "is_vat": 1, "tax_rate": 10, "tax_amount": 1},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 10.0)

	def test_not_applicable_only_vat_account_emits_zero_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"KDV": "N/A"}'}
			],
			"taxes": [{"account_head": "KDV", "is_vat": 1, "tax_rate": 20, "tax_amount": 2}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 0.0)

	def test_known_non_vat_only_mapping_emits_zero_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"OTV": 10}'}],
			"taxes": [{"account_head": "OTV", "is_vat": 0, "tax_rate": 10, "tax_amount": 1}],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 0.0)

	def test_partial_not_applicable_mapping_preserves_unmapped_vat_row_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"KDV20": "N/A"}'}
			],
			"taxes": [
				{"account_head": "KDV20", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{"account_head": "KDV10", "is_vat": 1, "tax_rate": 10, "tax_amount": 1},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 10.0)

	def test_actual_charge_mapping_never_becomes_item_vat(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"freight": 7}'}
			],
			"taxes": [
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{
					"account_head": "freight",
					"is_vat": 0,
					"charge_type": "Actual",
					"tax_rate": 7,
					"tax_amount": 7,
				},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_unclassified_actual_freight_does_not_block_valid_vat(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": '{"KDV": 20, "freight": 0}',
				}
			],
			"taxes": [
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{
					"account_head": "freight",
					"is_vat": None,
					"charge_type": "Actual",
					"tax_rate": 0,
					"tax_amount": 2,
				},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_multiple_applied_vat_rows_same_rate_are_rejected(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"KDV": 10}'}],
			"taxes": [
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 10, "tax_amount": 1},
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 10, "tax_amount": 1},
			],
		}
		with self.assertRaises(frappe.ValidationError) as context:
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertIn("Birden fazla uygulanabilir", str(context.exception))

	def test_unmatched_mapping_cannot_hide_unknown_account(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"different": 10}'}
			],
			"taxes": [{"account_head": "unknown", "is_vat": None, "tax_rate": 20, "tax_amount": 2}],
		}
		with self.assertRaises(frappe.ValidationError) as context:
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertIn("KDV sınıflandırılamayan", str(context.exception))

	def test_unidentified_tax_account_mapping_is_rejected(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"unknown": 20}'}
			],
			"taxes": [
				{
					"account_head": "unknown",
					"is_vat": None,
					"charge_type": "On Net Total",
					"tax_rate": 20,
					"tax_amount": 2,
				},
			],
		}
		with self.assertRaises(frappe.ValidationError) as context:
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertIn("KDV sınıflandırılamayan", str(context.exception))

	def test_not_applicable_vat_does_not_hide_unknown_account(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": '{"KDV": "N/A", "unknown": 10}',
				}
			],
			"taxes": [
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{"account_head": "unknown", "is_vat": None, "tax_rate": 10, "tax_amount": 1},
			],
		}
		with self.assertRaises(frappe.ValidationError) as context:
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertIn("KDV sınıflandırılamayan", str(context.exception))

	def test_single_legacy_mapping_does_not_evaluate_ambiguous_fallback(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10, "item_tax_rate": '{"VAT": 10}'}],
			"taxes": [{"is_vat": 1, "tax_rate": 20}, {"is_vat": 1, "tax_rate": 10}],
		}
		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		with patch.object(adapter, "_resolve_invoice_tax_rate") as resolve_invoice_tax_rate:
			payload = adapter._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 10.0)
		resolve_invoice_tax_rate.assert_not_called()

	def test_non_vat_not_applicable_value_does_not_change_vat_override(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": '{"KDV": 10, "Freight": "N/A"}',
				}
			],
			"taxes": [
				{
					"account_head": "KDV",
					"charge_type": "On Net Total",
					"is_vat": 1,
					"tax_rate": 20,
					"tax_amount": 2,
				},
				{
					"account_head": "Freight",
					"is_vat": 0,
					"charge_type": "Actual",
					"tax_rate": 0,
					"tax_amount": 2,
				},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 10.0)

	def test_missing_is_vat_is_rejected_instead_of_assumed_non_vat(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10}],
			"taxes": [
				{
					"account_head": "KDV",
					"charge_type": "On Net Total",
					"is_vat": 1,
					"tax_rate": 20,
					"tax_amount": 2,
				},
				{
					"account_head": "OTV",
					"charge_type": "On Net Total",
					"is_vat": None,
					"tax_rate": 10,
					"tax_amount": 1,
				},
			],
		}
		with self.assertRaises(frappe.ValidationError) as context:
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertIn("KDV sınıflandırılamayan", str(context.exception))

	def test_withholding_rate_does_not_make_invoice_vat_ambiguous(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [{"item_name": "A", "qty": 1, "rate": 10, "amount": 10}],
			"taxes": [
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{"account_head": "Stopaj", "is_tax_withholding_account": 1, "tax_rate": 10, "tax_amount": 1},
			],
		}
		payload = ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)
		self.assertEqual(payload["data"]["attributes"]["items"][0]["tax_rate"], 20.0)

	def test_multiple_vat_accounts_must_resolve_to_one_item_rate(self):
		invoice = {
			**SAMPLE_INVOICE,
			"items": [
				{
					"item_name": "A",
					"qty": 1,
					"rate": 10,
					"amount": 10,
					"item_tax_rate": '{"KDV": 10, "KDV2": 20}',
				}
			],
			"taxes": [
				{"account_head": "KDV", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
				{"account_head": "KDV2", "is_vat": 1, "tax_rate": 20, "tax_amount": 2},
			],
		}
		with self.assertRaises(frappe.ValidationError):
			ParasutEInvoiceAdapter(api_key="test-key")._build_einvoice_payload(invoice)


class TestParasutSend(unittest.TestCase):
	"""Send method tests with mocked HTTP."""

	@patch("urllib.request.urlopen")
	def test_send_posts_json_payload_to_invoices_endpoint(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps({"data": {"id": "einv-12345"}}).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(
			api_key="test-key",
			base_url="https://api.parasut.com/v4",
		)
		adapter.send(SAMPLE_INVOICE)

		request = mock_urlopen.call_args.args[0]
		self.assertEqual(request.method, "POST")
		self.assertEqual(request.full_url, "https://api.parasut.com/v4/e_invoices")
		self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
		self.assertEqual(json.loads(request.data.decode())["data"]["type"], "e_invoices")

	@patch("urllib.request.urlopen")
	@patch("urllib.request.Request")
	def test_send_returns_correlation_id(self, mock_request, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps(
			{"data": {"id": "einv-12345", "type": "e_invoices"}}
		).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		cid = adapter.send(SAMPLE_INVOICE)

		self.assertEqual(cid, "einv-12345")

	@patch("urllib.request.urlopen")
	@patch("erpnext.regional.turkey.parasut_adapter.logger.error")
	def test_send_handles_missing_data_id(self, log_error, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps({"secret": "secret-parasut-token"}).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(api_key="secret-parasut-token")
		with self.assertRaises(RuntimeError) as context:
			adapter.send(SAMPLE_INVOICE)

		self.assertEqual(str(context.exception), "Parasut response did not contain data.id")
		self.assertNotIn("secret-parasut-token", "".join(traceback.format_exception(context.exception)))
		log_error.assert_called_once_with("Parasut response did not contain a provider ID")

	@patch("urllib.request.urlopen")
	def test_send_retries_on_timeout(self, mock_urlopen):
		call_count = [0]

		def side_effect(*args, **kwargs):
			call_count[0] += 1
			if call_count[0] < 3:
				raise TimeoutError("timed out")
			mock_resp = MagicMock()
			mock_resp.read.return_value = json.dumps({"data": {"id": "late-id"}}).encode()
			return mock_resp

		mock_urlopen.return_value.__enter__.side_effect = side_effect

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		with self.assertRaises(RuntimeError):
			adapter.send(SAMPLE_INVOICE)
		self.assertEqual(call_count[0], 1)


class TestParasutStatus(unittest.TestCase):
	"""Status polling tests with mocked HTTP."""

	@patch("urllib.request.urlopen")
	def test_status_maps_accepted(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps(
			{"data": {"attributes": {"status": "accepted"}}}
		).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		status = adapter.status("PARASUT-corr-001")
		self.assertEqual(status, DocumentStatus.ACCEPTED)

	@patch("urllib.request.urlopen")
	def test_status_returns_failed_on_http_error(self, mock_urlopen):
		import urllib.error

		mock_urlopen.return_value.__enter__.side_effect = urllib.error.HTTPError(
			url="", code=500, msg="Error", hdrs=None, fp=None
		)

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		status = adapter.status("PARASUT-corr-001")
		self.assertEqual(status, DocumentStatus.FAILED)

	@patch("urllib.request.urlopen")
	def test_status_maps_queued(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps({"data": {"attributes": {"status": "draft"}}}).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		status = adapter.status("PARASUT-corr-002")
		self.assertEqual(status, DocumentStatus.QUEUED)


class TestParasutCancel(unittest.TestCase):
	"""Cancel method tests with mocked HTTP."""

	@patch("urllib.request.urlopen")
	def test_cancel_returns_new_id(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps({"data": {"id": "cancel-123"}}).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		cancel_id = adapter.cancel("PARASUT-corr-001")
		self.assertTrue(cancel_id.startswith("CANCEL-"))


class TestParasutDownload(unittest.TestCase):
	"""Download methods tests with mocked HTTP."""

	@patch("urllib.request.urlopen")
	def test_download_pdf_returns_bytes(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = b"%PDF-1.4 test pdf content"
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		pdf = adapter.download_pdf("PARASUT-corr-001")
		self.assertIsInstance(pdf, bytes)
		self.assertTrue(pdf.startswith(b"%PDF"))

	@patch("urllib.request.urlopen")
	def test_download_pdf_returns_none_on_404(self, mock_urlopen):
		import urllib.error

		mock_urlopen.return_value.__enter__.side_effect = urllib.error.HTTPError(
			url="", code=404, msg="Not Found", hdrs=None, fp=None
		)

		adapter = ParasutEInvoiceAdapter(api_key="test-key")
		pdf = adapter.download_pdf("PARASUT-corr-001")
		self.assertIsNone(pdf)

	@patch("urllib.request.urlopen")
	def test_download_pdf_traceback_does_not_expose_credentials(self, mock_urlopen):
		import urllib.error

		error = urllib.error.HTTPError(
			url="https://api.parasut.com/v4/e_invoices/secret-parasut-token/pdf",
			code=401,
			msg="Unauthorized secret-parasut-token",
			hdrs=None,
			fp=io.BytesIO(b'{"error":"secret-parasut-token"}'),
		)
		mock_urlopen.return_value.__enter__.side_effect = error
		adapter = ParasutEInvoiceAdapter(api_key="secret-parasut-token")
		with self.assertRaises(RuntimeError) as context:
			adapter.download_pdf("secret-parasut-token")
		formatted_traceback = "".join(traceback.format_exception(context.exception))
		self.assertNotIn("secret-parasut-token", formatted_traceback)


class TestParasutEArsivAdapter(unittest.TestCase):
	"""E-arsiv adapter tests."""

	@patch("urllib.request.urlopen")
	def test_earsiv_send_delegates_to_einvoice(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps({"data": {"id": "einv-999"}}).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEArsivAdapter(api_key="test-key")
		cid = adapter.send(SAMPLE_INVOICE)
		self.assertEqual(cid, "einv-999")


class TestParasutEIrsaliyeAdapter(unittest.TestCase):
	"""E-irsaliye adapter tests."""

	@patch("urllib.request.urlopen")
	def test_despatch_send_returns_correlation_id(self, mock_urlopen):
		mock_response = MagicMock()
		mock_response.read.return_value = json.dumps({"data": {"id": "desp-001"}}).encode()
		mock_urlopen.return_value.__enter__.return_value = mock_response

		adapter = ParasutEIrsaliyeAdapter(api_key="test-key")
		cid = adapter.send(
			{
				"name": "IRS-2026-00001",
				"posting_date": "2026-11-29",
				"company": "Test Sirket",
				"customer_name": "Test Musteri",
				"customer_tax_id": "1111111111",
				"items": [{"item_name": "Urun A", "qty": 5}],
			}
		)
		self.assertTrue(cid.startswith("DESPATCH-"))
