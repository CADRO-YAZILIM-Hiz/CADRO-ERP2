"""Focused integration tests for TR Stopaj accounting lifecycle."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase


class TestStopajAccountingIntegration(IntegrationTestCase):
    company = "Faz 9 Bordro Company"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._ensure_accounts()

    @classmethod
    def _ensure_accounts(cls):
        for number, name, parent, root_type in (
            ("770.01", "Stopaj Gideri", "Expenses - F9BC", "Expense"),
            ("360.05", "Ödenecek Stopaj", "Current Liabilities - F9BC", "Liability"),
        ):
            if frappe.db.exists("Account", {"company": cls.company, "account_number": number}):
                continue
            parent_name = frappe.db.get_value("Account", {"name": parent, "company": cls.company}, "name")
            if not parent_name:
                raise AssertionError(f"Üst hesap bulunamadı: {parent}")
            frappe.get_doc(
                {
                    "doctype": "Account",
                    "account_name": name,
                    "account_number": number,
                    "company": cls.company,
                    "parent_account": parent_name,
                    "root_type": root_type,
                    "is_group": 0,
                }
            ).insert(ignore_permissions=True)

    def test_stopaj_submit_creates_balanced_journal_entry_and_cancel_reverses(self):
        gider = frappe.db.get_value("Account", {"company": self.company, "account_number": "770.01"}, "name")
        stopaj = frappe.db.get_value("Account", {"company": self.company, "account_number": "360.05"}, "name")
        doc = frappe.get_doc(
            {
                "doctype": "TR Stopaj",
                "name": "TEST-STOPAJ-INTEGRATION",
                "stopaj_tarihi": "2027-01-01",
                "stopaj_turu": "Kira Stopajı",
                "belge_no": "TEST-STOPAJ-001",
                "odeme_tutari": 10000,
                "stopaj_orani": 20,
                "alici_adi": "Faz 10 Stopaj Test",
                "alici_vergi_no": "1111111111",
                "company": self.company,
                "gider_hesabi": gider,
                "stopaj_hesabi": stopaj,
            }
        ).insert(ignore_permissions=True)
        doc.flags.ignore_permissions = True
        doc.submit()
        doc.reload()
        self.assertTrue(doc.journal_entry)
        je = frappe.get_doc("Journal Entry", doc.journal_entry)
        self.assertEqual(je.docstatus, 1)
        self.assertEqual(sum(row.debit_in_account_currency for row in je.accounts), 2000)
        self.assertEqual(sum(row.credit_in_account_currency for row in je.accounts), 2000)
        doc.cancel()
        self.assertEqual(frappe.db.get_value("Journal Entry", je.name, "docstatus"), 2)
