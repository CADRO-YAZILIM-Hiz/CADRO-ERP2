"""Tests for the Turkish SGK draft declaration builder."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase


class TestSgkBildirge(IntegrationTestCase):
    def test_bulk_builder_rejects_unreadable_company(self):
        from erpnext.regional.turkey.sgk_bildirge import SgkBildirgeError, build_bulk_sgk_bildirge_payload

        original_user = frappe.session.user
        try:
            frappe.set_user("Guest")
            with self.assertRaises(SgkBildirgeError):
                build_bulk_sgk_bildirge_payload("Faz 9 Bordro Company", "2027-01")
        finally:
            frappe.set_user(original_user)
    def test_bulk_builder_rejects_empty_period(self):
        from erpnext.regional.turkey.sgk_bildirge import SgkBildirgeError, build_bulk_sgk_bildirge_payload

        with self.assertRaises(SgkBildirgeError):
            build_bulk_sgk_bildirge_payload("Faz 9 Bordro Company", "2099-01")

    def test_bulk_builder_rejects_invalid_month(self):
        from erpnext.regional.turkey.sgk_bildirge import SgkBildirgeError, build_bulk_sgk_bildirge_payload

        with self.assertRaises(SgkBildirgeError):
            build_bulk_sgk_bildirge_payload("Faz 9 Bordro Company", "2027-13")

    def test_builder_requires_submitted_bordro(self):
        from erpnext.regional.turkey.sgk_bildirge import SgkBildirgeError, build_sgk_bildirge_payload

        with self.assertRaises(SgkBildirgeError):
            build_sgk_bildirge_payload("BORDRO-DOES-NOT-EXIST")

    def test_xml_renderer_escapes_values_without_external_submission(self):
        from erpnext.regional.turkey.sgk_bildirge import render_sgk_xml

        xml = render_sgk_xml(
            {
                "company": "Şirket & Test",
                "period": "2026-11",
                "employees": [
                    {"sgk_no": "SGK-1", "name": "A < B", "days": 30, "gross": 30000.0}
                ],
            }
        )
        self.assertIn("Şirket &amp; Test", xml)
        self.assertIn("A &lt; B", xml)
        self.assertNotIn("http://", xml)

    def test_xml_renderer_rejects_missing_header(self):
        from erpnext.regional.turkey.sgk_bildirge import SgkBildirgeError, render_sgk_xml

        with self.assertRaises(SgkBildirgeError):
            render_sgk_xml({"company": "", "period": "2027-01", "employees": []})

    def test_xml_renderer_rejects_negative_payroll_values(self):
        from erpnext.regional.turkey.sgk_bildirge import SgkBildirgeError, render_sgk_xml

        with self.assertRaises(SgkBildirgeError):
            render_sgk_xml(
                {
                    "company": "Faz 9 Bordro Company",
                    "period": "2027-01",
                    "employees": [{"sgk_no": "SGK-1", "name": "Test", "days": -1, "gross": 1}],
                }
            )
