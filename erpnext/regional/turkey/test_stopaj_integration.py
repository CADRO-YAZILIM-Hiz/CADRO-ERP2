"""Focused integration tests for TR Stopaj accounting lifecycle."""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase

from erpnext.accounts.utils import get_fiscal_years


def make_stopaj_accounts(abbr="CTS1"):
	if not frappe.db.exists("Warehouse Type", "Transit"):
		frappe.get_doc({"doctype": "Warehouse Type", "name": "Transit"}).insert(ignore_permissions=True)

	company_name = f"_Test CADRO Stopaj {abbr}"
	company = frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": company_name,
			"abbr": abbr,
			"country": "Türkiye",
			"default_currency": "TRY",
			"chart_of_accounts": "Standard",
		}
	)
	if not frappe.db.exists("Company", company_name):
		company.insert(ignore_permissions=True)

	# A previous test may have rolled back a year without invalidating the cache.
	frappe.cache.hdel("fiscal_years", company_name)
	if not get_fiscal_years("2027-01-01", company=company_name, raise_on_missing=False):
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": f"_Test Stopaj 2027 {abbr} {frappe.generate_hash(length=6)}",
				"year_start_date": "2027-01-01",
				"year_end_date": "2027-12-31",
				"companies": [{"company": company_name}],
			}
		).insert(ignore_permissions=True)

	links = {"company": company_name}
	for field, number, name, parent in (
		("gider_hesabi", "770.01", "Stopaj Gideri", "Expenses"),
		("stopaj_hesabi", "360.05", "Ödenecek Stopaj", "Current Liabilities"),
	):
		existing = frappe.db.get_value("Account", {"company": company_name, "account_number": number})
		if existing:
			links[field] = existing
			continue
		account = frappe.get_doc(
			{
				"doctype": "Account",
				"account_name": name,
				"account_number": number,
				"company": company_name,
				"parent_account": f"{parent} - {abbr}",
				"is_group": 0,
			}
		).insert(ignore_permissions=True)
		links[field] = account.name
	return links


class TestStopajAccountingIntegration(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Company setup can run DDL; finish it before opening test savepoints.
		cls.accounts = make_stopaj_accounts()
		cls.other_accounts = make_stopaj_accounts("CTS2")
		cls.company = cls.accounts["company"]

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("before_stopaj")
		self.addCleanup(frappe.db.rollback, save_point="before_stopaj")
		self.belge_no = f"TEST-STOPAJ-{frappe.generate_hash(length=12)}"

	def _new_stopaj(self, accounts=None):
		return frappe.get_doc(
			{
				"doctype": "TR Stopaj",
				"stopaj_tarihi": "2027-01-01",
				"stopaj_turu": "Kira Stopajı",
				"belge_no": self.belge_no,
				"odeme_tutari": 10000,
				"stopaj_orani": 20,
				"alici_adi": "Faz 10 Stopaj Test",
				"alici_vergi_no": "1111111111",
				**(accounts or self.accounts),
			}
		)

	def test_posting_date_has_a_fiscal_year_for_each_company(self):
		for accounts in (self.accounts, self.other_accounts):
			doc = self._new_stopaj(accounts)
			with self.subTest(company=doc.company):
				self.assertTrue(
					get_fiscal_years(doc.stopaj_tarihi, company=doc.company, raise_on_missing=False)
				)

	def test_same_document_in_another_company_is_allowed(self):
		self._new_stopaj().insert(ignore_permissions=True)
		other = self._new_stopaj(self.other_accounts).insert(ignore_permissions=True)
		self.assertNotEqual(other.company, self.company)

	def test_stopaj_submit_creates_balanced_journal_entry_and_cancel_reverses(self):
		doc = self._new_stopaj().insert(ignore_permissions=True)
		with self.assertRaisesRegex(frappe.ValidationError, doc.name):
			self._new_stopaj().insert(ignore_permissions=True)
		doc.flags.ignore_permissions = True
		doc.submit()
		doc.reload()
		with self.assertRaisesRegex(frappe.ValidationError, doc.name):
			self._new_stopaj().insert(ignore_permissions=True)
		self.assertTrue(doc.journal_entry)
		je = frappe.get_doc("Journal Entry", doc.journal_entry)
		self.assertEqual(je.company, self.company)
		self.assertEqual(je.docstatus, 1)
		self.assertEqual(sum(row.debit_in_account_currency for row in je.accounts), 2000)
		self.assertEqual(sum(row.credit_in_account_currency for row in je.accounts), 2000)

		def ledger_rows():
			return frappe.get_all(
				"GL Entry",
				filters={"company": self.company, "voucher_type": "Journal Entry", "voucher_no": je.name},
				fields=["account", "debit", "credit"],
				as_list=True,
			)

		posted = [(doc.gider_hesabi, 2000, 0), (doc.stopaj_hesabi, 0, 2000)]
		self.assertCountEqual(ledger_rows(), posted)
		doc.cancel()
		self.assertEqual(frappe.db.get_value("Journal Entry", je.name, "docstatus"), 2)
		reversals = [(doc.gider_hesabi, 0, 2000), (doc.stopaj_hesabi, 2000, 0)]
		self.assertCountEqual(ledger_rows(), [*posted, *reversals])
		replacement = self._new_stopaj().insert(ignore_permissions=True)
		self.assertNotEqual(replacement.name, doc.name)
		self.assertEqual(frappe.db.get_value("TR Stopaj", doc.name, "docstatus"), 2)
