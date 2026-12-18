from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.regional.turkey.doctype.tr_kdv_iade.tr_kdv_iade import approve_kdv_iade


class TestKdvIadeDoctype(IntegrationTestCase):
	def test_doctype_and_calculated_fields_exist(self):
		self.assertTrue(frappe.db.exists("DocType", "TR KDV Iade"))
		fields = {field.fieldname for field in frappe.get_meta("TR KDV Iade").fields}
		self.assertTrue(
			{"gross_entitlement", "available_entitlement", "approved_amount", "status"}.issubset(fields)
		)

	def _draft(self):
		company = frappe.generate_hash(length=10)
		frappe.db.bulk_insert(
			"Company", ["name", "company_name", "default_currency"], [(company, company, "TRY")]
		)
		return frappe.get_doc(
			{
				"doctype": "TR KDV Iade",
				"company": company,
				"donem": "2027-01-15",
				"input_vat": 12000,
				"eligible_refundable_vat": 5000,
				"prior_refunds": 1000,
				"requested_refund": 5000,
			}
		)

	def test_draft_calculates_available_entitlement(self):
		doc = self._draft().insert(ignore_permissions=True)
		self.assertEqual(doc.status, "Taslak")
		self.assertEqual(doc.output_vat, 0)
		self.assertEqual(doc.available_entitlement, 4000)
		self.assertEqual(doc.approved_amount, 4000)

	def test_new_document_cannot_start_approved(self):
		doc = self._draft()
		doc.status = "Onaylandı"
		with self.assertRaises(frappe.ValidationError):
			doc.insert(ignore_permissions=True)

	def test_approval_requires_document_write_before_transition(self):
		doc = self._draft().insert(ignore_permissions=True)
		doc.status = "İncelemede"
		doc.save(ignore_permissions=True)
		with (
			patch.object(frappe, "get_roles", return_value=["Mali Müşavir"]),
			patch.object(frappe, "get_doc", return_value=doc),
			patch.object(doc, "check_permission", side_effect=frappe.PermissionError) as check,
			self.assertRaises(frappe.PermissionError),
		):
			approve_kdv_iade(doc.name)
		check.assert_called_once_with("write")
		self.assertEqual(doc.status, "İncelemede")

	def test_monthly_company_currency_vat_and_recalculation_after_cancellation(self):
		doc = self._draft()
		company = doc.company
		vat, other = f"vat-{company}", f"other-{company}"
		frappe.db.bulk_insert(
			"Account",
			["name", "company", "account_number"],
			[(vat, company, "391.01"), (other, company, "600")],
		)
		sale, credit = f"sale-{company}", f"credit-{company}"
		invoices = [
			(sale, company, "2027-01-01", 1, 0),
			(credit, company, "2027-01-31", 1, 1),
			(f"next-{company}", company, "2027-02-01", 1, 0),
			(f"draft-{company}", company, "2027-01-15", 0, 0),
		]
		frappe.db.bulk_insert(
			"Sales Invoice", ["name", "company", "posting_date", "docstatus", "is_return"], invoices
		)
		# Deliberately distinguish invoice currency, pre-discount base and final base VAT.
		frappe.db.bulk_insert(
			"Sales Taxes and Charges",
			[
				"name",
				"parent",
				"parenttype",
				"parentfield",
				"account_head",
				"tax_amount_after_discount_amount",
				"base_tax_amount",
				"base_tax_amount_after_discount_amount",
			],
			[
				(f"tax-{name}", name, "Sales Invoice", "taxes", vat, amount / 40, amount * 2, amount)
				for (name, *_), amount in zip(invoices, [9000, -1000, 500, 600], strict=True)
			]
			+ [(other, sale, "Sales Invoice", "taxes", other, 10, 800, 400)],
		)
		doc.insert(ignore_permissions=True)
		self.assertEqual(doc.output_vat, 8000)
		self.assertEqual(doc.approved_amount, 3000)
		for name in (sale, credit):
			frappe.db.set_value("Sales Invoice", name, "docstatus", 2)
		doc.save(ignore_permissions=True)
		doc.reload()
		self.assertEqual(doc.output_vat, 0)
		self.assertEqual(doc.approved_amount, 4000)
