"""Integration tests for Turkish payroll accounting idempotency and reversal."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import today


class TestBordroAccountingIntegration(IntegrationTestCase):
    def _remove_existing_bordrolar(self):
        for name in frappe.get_all("TR Bordro", {"personel": self.personel.name}, pluck="name"):
            bordro = frappe.get_doc("TR Bordro", name)
            if bordro.docstatus == 1:
                bordro.cancel()
            if frappe.db.exists("TR Bordro", name):
                frappe.delete_doc("TR Bordro", name, force=True, ignore_permissions=True)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = "Faz 9 Bordro Company"
        for stale_personel in frappe.get_all("TR Personel", {"sicil_no": "FAZ9-001"}, pluck="name"):
            for bordro_name in frappe.get_all("TR Bordro", {"personel": stale_personel}, pluck="name"):
                bordro = frappe.get_doc("TR Bordro", bordro_name)
                if bordro.docstatus == 1:
                    bordro.cancel()
                frappe.delete_doc("TR Bordro", bordro_name, force=True, ignore_permissions=True)
            frappe.delete_doc("TR Personel", stale_personel, force=True, ignore_permissions=True)
        if not frappe.db.exists("Warehouse Type", "Transit"):
            frappe.get_doc({"doctype": "Warehouse Type", "name": "Transit"}).insert(
                ignore_permissions=True
            )
        if not frappe.db.exists("Company", cls.company):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": cls.company,
                    "abbr": "F9BC",
                    "country": "Türkiye",
                    "default_currency": "TRY",
                }
            ).insert(ignore_permissions=True)
        cls._ensure_payroll_accounts()
        cls._ensure_journal_counter()
        cls.personel = frappe.get_doc(
            {
                "doctype": "TR Personel",
                "ad_soyad": "Faz 9 Bordro Test",
                "sicil_no": "FAZ9-001",
                "tc_kimlik_no": "10000000146",
                "ise_giris_tarihi": "2026-01-01",
                "brut_ucret": 30000,
                "calisma_durumu": "Calisiyor",
                "company": cls.company,
            }
        ).insert(ignore_permissions=True)
        frappe.db.commit()

    @classmethod
    def _ensure_payroll_accounts(cls):
        accounts = (
            ("632.01", "Personel Ücret Giderleri", "Expense", "Expenses"),
            ("632.02", "SGK İşveren Primi Giderleri", "Expense", "Expenses"),
            ("632.03", "İşsizlik İşveren Primi Giderleri", "Expense", "Expenses"),
            ("360.01", "Ödenecek SGK Primleri", "Liability", "Current Liabilities"),
            ("360.02", "Ödenecek İşsizlik Primleri", "Liability", "Current Liabilities"),
            ("360.03", "Ödenecek Gelir Vergisi", "Liability", "Current Liabilities"),
            ("360.04", "Ödenecek Damga Vergisi", "Liability", "Current Liabilities"),
            ("335.01", "Personele Borçlar", "Liability", "Current Liabilities"),
        )
        for number, account_name, root_type, parent_prefix in accounts:
            if frappe.db.exists("Account", {"account_number": number, "company": cls.company}):
                continue
            parent = frappe.db.get_value(
                "Account", {"name": f"{parent_prefix} - F9BC", "company": cls.company}, "name"
            )
            if not parent:
                raise AssertionError(f"Test şirketinde üst hesap yok: {parent_prefix}")
            frappe.get_doc(
                {
                    "doctype": "Account",
                    "account_name": account_name,
                    "account_number": number,
                    "company": cls.company,
                    "parent_account": parent,
                    "root_type": root_type,
                    "is_group": 0,
                }
            ).insert(ignore_permissions=True)

    @classmethod
    def _ensure_journal_counter(cls):
        path = frappe.get_app_path(
            "erpnext", "regional", "turkey", "doctype", "tr_yevmiye_numarasi", "tr_yevmiye_numarasi.json"
        )
        from frappe.modules.import_file import import_file_by_path

        if not frappe.db.exists("DocType", "TR Yevmiye Numarasi"):
            import_file_by_path(path, force=True, ignore_version=True)
            frappe.db.commit()
        from erpnext.accounts.utils import get_fiscal_year

        fiscal_year = str(get_fiscal_year("2026-11-01", company=cls.company)[0])
        counter_name = frappe.db.get_value(
            "TR Yevmiye Numarasi", {"company": cls.company, "fiscal_year": fiscal_year}, "name"
        )
        existing = counter_name
        if not existing:
            frappe.get_doc(
                {
                    "doctype": "TR Yevmiye Numarasi",
                    "company": cls.company,
                    "fiscal_year": fiscal_year,
                    "current_number": 0,
                    "prefix": "YVM-",
                }
            ).insert(ignore_permissions=True)

    @classmethod
    def tearDownClass(cls):
        for bordro_name in frappe.get_all("TR Bordro", {"personel": cls.personel.name}, pluck="name"):
            bordro = frappe.get_doc("TR Bordro", bordro_name)
            if bordro.docstatus == 1:
                bordro.cancel()
            if bordro.journal_entry and frappe.db.exists("Journal Entry", bordro.journal_entry):
                journal_entry = frappe.get_doc("Journal Entry", bordro.journal_entry)
                if journal_entry.docstatus == 1:
                    journal_entry.cancel()
            if frappe.db.exists("TR Bordro", bordro_name):
                frappe.delete_doc("TR Bordro", bordro_name, force=True, ignore_permissions=True)
        if getattr(cls, "personel", None) and frappe.db.exists("TR Personel", cls.personel.name):
            frappe.delete_doc("TR Personel", cls.personel.name, force=True, ignore_permissions=True)
            frappe.db.commit()
        super().tearDownClass()

    def test_bordro_calculates_and_has_no_duplicate_before_submit(self):
        self._remove_existing_bordrolar()
        bordro = frappe.get_doc(
            {
                "doctype": "TR Bordro",
                "personel": self.personel.name,
                "donem": "2026-12-01",
                "durum": "Taslak",
                "calisma_gunu": 30,
            }
        ).insert(ignore_permissions=True)
        self.assertGreater(bordro.net_ucret, 0)
        self.assertFalse(bordro.journal_entry)
        bordro.delete(ignore_permissions=True)

    def test_bordro_rejects_personel_without_read_permission(self):
        from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import validate_bordro_personel_access

        with self.assertRaises(frappe.PermissionError):
            validate_bordro_personel_access(self.personel.name, False)

    def test_approved_unpaid_leave_reduces_payroll_days(self):
        self._remove_existing_bordrolar()
        izin = frappe.get_doc(
            {
                "doctype": "TR Izin",
                "personel": self.personel.name,
                "izin_tipi": "Ucretsiz Izin",
                "durum": "Onaylandı",
                "baslangic_tarihi": "2027-03-10",
                "bitis_tarihi": "2027-03-12",
            }
        ).insert(ignore_permissions=True)
        try:
            bordro = frappe.get_doc(
                {
                    "doctype": "TR Bordro",
                    "personel": self.personel.name,
                    "donem": "2027-03-01",
                    "durum": "Taslak",
                    "calisma_gunu": 30,
                }
            )
            bordro.insert(ignore_permissions=True)
            self.assertEqual(bordro.calisma_gunu, 27)
            self.assertEqual(bordro.sgk_matrah, 27000)
            bordro.save(ignore_permissions=True)
            self.assertEqual(bordro.calisma_gunu, 27)
            self.assertEqual(bordro.ucretsiz_izin_gunu, 3)
            bordro.delete(ignore_permissions=True)
        finally:
            izin.delete(ignore_permissions=True)

    def test_bordro_submit_is_idempotent_and_cancel_reverses_journal_entry(self):
        self._remove_existing_bordrolar()
        bordro = frappe.get_doc(
            {
                "doctype": "TR Bordro",
                "personel": self.personel.name,
                "donem": "2027-04-01",
                "durum": "Taslak",
                "calisma_gunu": 30,
            }
        )
        bordro.insert(ignore_permissions=True)

        bordro.submit()
        bordro.reload()
        self.assertTrue(bordro.journal_entry)
        self.assertEqual(bordro.approved_by, frappe.session.user)
        self.assertIsNotNone(bordro.approved_at)
        journal_entry_name = bordro.journal_entry
        self.assertEqual(frappe.db.get_value("Journal Entry", journal_entry_name, "docstatus"), 1)
        self.assertEqual(
            frappe.db.count(
                "Journal Entry Account",
                {"reference_type": "TR Bordro", "reference_name": bordro.name},
            ),
            8,
        )

        with self.assertRaises(frappe.ValidationError):
            bordro.run_method("on_submit")

        bordro.reload()
        bordro.db_set("cancellation_reason", "Faz 9 reversal testi")
        bordro.cancel()
        self.assertEqual(frappe.db.get_value("Journal Entry", journal_entry_name, "docstatus"), 2)

    def test_second_approval_requires_different_system_manager(self):
        from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import approve_bordro_second_level

        self.assertRaises(
            frappe.ValidationError,
            approve_bordro_second_level,
            "TEST-BORDRO-SUBMIT",
        )

    def test_second_approval_cannot_be_repeated(self):
        from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import approve_bordro_second_level

        frappe.db.set_value("TR Bordro", "TEST-BORDRO-SUBMIT", "approved_by", "System Manager")
        frappe.db.set_value("TR Bordro", "TEST-BORDRO-SUBMIT", "second_approved_by", "Administrator")
        with self.assertRaises(frappe.ValidationError):
            approve_bordro_second_level("TEST-BORDRO-SUBMIT")
