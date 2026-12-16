"""Tests for the optional HRMS Salary Slip adapter."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase


class TestBordroHrmsAdapter(IntegrationTestCase):
    def test_hrms_installation_is_detected(self):
        from erpnext.regional.turkey.payroll_adapter import is_hrms_installed

        self.assertFalse(is_hrms_installed())

    def test_salary_slip_payload_requires_hrms(self):
        from erpnext.regional.turkey.payroll_adapter import HRMSNotInstalledError, build_salary_slip_payload

        with self.assertRaises(HRMSNotInstalledError):
            build_salary_slip_payload("BORDRO-DOES-NOT-EXIST")
