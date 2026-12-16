from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase


class TestKdvIadeDoctype(IntegrationTestCase):
    def test_doctype_and_calculated_fields_exist(self):
        self.assertTrue(frappe.db.exists("DocType", "TR KDV Iade"))
        fields = {field.fieldname for field in frappe.get_meta("TR KDV Iade").fields}
        self.assertTrue({"gross_entitlement", "available_entitlement", "approved_amount", "status"}.issubset(fields))

    def test_draft_calculates_available_entitlement(self):
        doc = frappe.get_doc(
            {
                "doctype": "TR KDV Iade",
                "company": "Faz 9 Bordro Company",
                "donem": "2027-01-01",
                "input_vat": 12000,
                "eligible_refundable_vat": 5000,
                "prior_refunds": 1000,
                "requested_refund": 5000,
            }
        ).insert(ignore_permissions=True)
        self.assertEqual(doc.output_vat, 0)
        self.assertEqual(doc.available_entitlement, 4000)
        self.assertEqual(doc.approved_amount, 4000)
        doc.delete(ignore_permissions=True)
