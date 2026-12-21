"""Integration tests for Turkish payroll accounting idempotency and reversal."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.model.document import Document
from frappe.tests import IntegrationTestCase

from erpnext.accounts.utils import get_fiscal_years
from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import approve_bordro_second_level
from erpnext.regional.turkey.sgk_bildirge import build_bulk_sgk_bildirge_payload, build_sgk_bildirge_payload


class TestBordroAccountingIntegration(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.db.savepoint("before_payroll")
		self.addCleanup(frappe.db.rollback, save_point="before_payroll")

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = "Faz 9 Bordro Company"
		if not get_fiscal_years("2027-03-15", raise_on_missing=False):
			frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": "2027",
					"year_start_date": "2027-01-01",
					"year_end_date": "2027-12-31",
				}
			).insert()
		if not frappe.db.exists("Warehouse Type", "Transit"):
			frappe.get_doc({"doctype": "Warehouse Type", "name": "Transit"}).insert(ignore_permissions=True)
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
		cls.personel = frappe.get_doc(
			{
				"doctype": "TR Personel",
				"ad_soyad": "Faz 9 Bordro Test",
				"sicil_no": frappe.generate_hash(length=10),
				"sgk_no": "12345678901",
				"tc_kimlik_no": "10000000146",
				"ise_giris_tarihi": "2026-01-01",
				"brut_ucret": 30000,
				"calisma_durumu": "Calisiyor",
				"company": cls.company,
			}
		).insert(ignore_permissions=True)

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

	def _make_bordro(self, period="2027-03-15", *, name=None):
		return frappe.get_doc(
			{
				"doctype": "TR Bordro",
				"personel": self.personel.name,
				"donem": period,
				"durum": "Taslak",
				"calisma_gunu": 30,
			}
		).insert(ignore_permissions=True, set_name=name)

	def test_employee_lock_precedes_payroll_lock(self):
		original = Document.check_if_latest
		checks = []

		def check(doc):
			if doc.doctype == "TR Bordro":
				lookup.assert_any_call("TR Personel", self.personel.name, "name", for_update=True)
				checks.append(doc.name)
			return original(doc)

		with (
			patch.object(frappe.db, "get_value", wraps=frappe.db.get_value) as lookup,
			patch.object(Document, "check_if_latest", check),
		):
			payroll = self._make_bordro()
			lookup.reset_mock()
			payroll.save()
			lookup.reset_mock()
			payroll.submit()
		self.assertEqual(len(checks), 3)

	def test_legacy_name_does_not_control_monthly_uniqueness(self):
		legacy_name = f"BORDRO-{self.personel.name}-2027-04"
		march = self._make_bordro(name=legacy_name).submit()
		march.reload()
		self.assertEqual(march.name, legacy_name)
		journal = march.journal_entry
		count = frappe.db.count("Journal Entry", {"company": self.company})
		with self.assertRaisesRegex(frappe.ValidationError, "aktif bordro"):
			self._make_bordro("2027-03-31").submit()
		self.assertEqual(frappe.db.count("Journal Entry", {"company": self.company}), count)
		april = self._make_bordro("2027-04-01")
		self.assertNotEqual(april.name, legacy_name)
		april.donem = "2027-03-01"
		with self.assertRaisesRegex(frappe.ValidationError, "aktif bordro"):
			april.save()
		april.reload()
		april.submit()
		april.reload()
		march.reload()
		self.assertEqual(march.journal_entry, journal)
		self.assertEqual(frappe.db.get_value("Journal Entry", journal, "docstatus"), 1)
		self.assertTrue(april.journal_entry)
		self.assertNotEqual(april.journal_entry, journal)

	def test_cancelled_payroll_can_be_replaced(self):
		original = self._make_bordro().submit()
		original.reload()
		self.assertEqual(original.aktif_donem_anahtari, f"{self.personel.name}|2027-03")
		original.db_set("cancellation_reason", "Dönem düzeltmesi")
		original.cancel()
		self.assertIsNone(frappe.db.get_value("TR Bordro", original.name, "aktif_donem_anahtari"))
		replacement = self._make_bordro().submit()
		self.assertNotEqual(original.name, replacement.name)
		self.assertEqual(frappe.db.get_value("Journal Entry", original.journal_entry, "docstatus"), 2)

	def test_bordro_calculates_and_has_no_duplicate_before_submit(self):
		bordro = self._make_bordro()
		self.assertGreater(bordro.net_ucret, 0)
		self.assertFalse(bordro.journal_entry)

	@patch("erpnext.regional.turkey.doctype.tr_izin.tr_izin.today", return_value="2027-03-01")
	def test_copied_payroll_posts_its_own_journal(self, _today):
		self._insert_march_leave()
		original = self._make_bordro()
		original.odeme_tarihi = "2027-03-31"
		original.submit()
		original.db_set("durum", "Ödendi")
		original.reload()
		self.assertEqual(original.calisma_gunu, 27)
		self.assertEqual(original.name, f"BORDRO-{original.personel}-2027-03")
		self.assertTrue(original.journal_entry)
		duplicate = frappe.copy_doc(original, ignore_no_copy=False)
		# copy_doc keeps docstatus under frappe.in_test; the desk Duplicate action yields a draft.
		duplicate.docstatus = 0
		self.assertFalse(duplicate.journal_entry)
		self.assertFalse(duplicate.approved_by)
		self.assertFalse(duplicate.approved_at)
		self.assertFalse(duplicate.odeme_tarihi)
		duplicate.donem = "2027-04-15"
		duplicate.insert()
		self.assertEqual(duplicate.durum, "Taslak")
		self.assertEqual(duplicate.calisma_gunu, 30)
		self.assertEqual(duplicate.ucretsiz_izin_gunu, 0)
		self.assertEqual(duplicate.sgk_matrah, 30000)
		self.assertEqual(duplicate.name, f"BORDRO-{original.personel}-2027-04")
		duplicate.submit()
		duplicate.reload()
		self.assertTrue(duplicate.journal_entry)
		self.assertNotEqual(duplicate.journal_entry, original.journal_entry)
		journal = frappe.get_doc("Journal Entry", duplicate.journal_entry)
		self.assertEqual(str(journal.posting_date), "2027-04-15")
		self.assertEqual(journal.total_debit, duplicate.isveren_maliyeti)
		self.assertEqual(frappe.db.get_value("Journal Entry", original.journal_entry, "docstatus"), 1)

	def test_database_rejects_second_active_payroll_when_app_check_is_missed(self):
		self._make_bordro()
		# Simulates a concurrent transaction whose snapshot predates the first commit.
		with patch("erpnext.regional.turkey.doctype.tr_bordro.tr_bordro.TRBordro._validate_monthly_payroll"):
			frappe.db.savepoint("duplicate_payroll")
			with self.assertRaises(frappe.UniqueValidationError):
				self._make_bordro("2027-03-31")
			frappe.db.rollback(save_point="duplicate_payroll")
		self.assertEqual(frappe.db.count("TR Bordro", {"personel": self.personel.name}), 1)

	def _make_legacy_journal(self, bordro, journal_entry, *, accounts=True):
		if accounts:
			frappe.db.set_value(
				"Journal Entry Account",
				{"parent": journal_entry},
				{"reference_type": "TR Bordro", "reference_name": bordro.name},
			)
		frappe.db.set_value(
			"GL Entry",
			{"voucher_no": journal_entry},
			{"against_voucher_type": "TR Bordro", "against_voucher": bordro.name},
		)

	def test_legacy_journal_cancel_ignores_only_its_ledger_rows(self):
		bordro = self._make_bordro().submit()
		bordro.reload()
		self._make_legacy_journal(bordro, bordro.journal_entry)
		bordro.db_set("cancellation_reason", "Eski fiş iptali")
		bordro.cancel()
		self.assertFalse(bordro.flags.ignore_links)
		self.assertEqual(bordro.ignore_linked_doctypes, ("GL Entry", "Payment Ledger Entry"))
		self.assertEqual(frappe.db.get_value("TR Bordro", bordro.name, "docstatus"), 2)
		self.assertEqual(frappe.db.get_value("Journal Entry", bordro.journal_entry, "docstatus"), 2)

	def test_active_legacy_reference_still_blocks_cancel_atomically(self):
		bordro = self._make_bordro().submit()
		bordro.reload()
		other = frappe.copy_doc(frappe.get_doc("Journal Entry", bordro.journal_entry))
		other.insert(ignore_permissions=True)
		other.submit()
		self._make_legacy_journal(bordro, bordro.journal_entry)
		self._make_legacy_journal(bordro, other.name)
		bordro.db_set("cancellation_reason", "Bağlı fiş kontrolü")
		bordro.reload()
		frappe.db.savepoint("blocked_cancel")
		with self.assertRaises(frappe.LinkExistsError):
			bordro.cancel()
		frappe.db.rollback(save_point="blocked_cancel")
		self.assertEqual(frappe.db.get_value("TR Bordro", bordro.name, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value("Journal Entry", bordro.journal_entry, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value("Journal Entry", other.name, "docstatus"), 1)

	def test_other_vouchers_ledger_reference_blocks_legacy_cancel(self):
		bordro = self._make_bordro().submit()
		bordro.reload()
		other = frappe.copy_doc(frappe.get_doc("Journal Entry", bordro.journal_entry))
		other.insert(ignore_permissions=True)
		other.submit()
		self._make_legacy_journal(bordro, bordro.journal_entry)
		self._make_legacy_journal(bordro, other.name, accounts=False)
		bordro.db_set("cancellation_reason", "Defter bağlantı kontrolü")
		bordro.reload()
		frappe.db.savepoint("ledger_blocked_cancel")
		with self.assertRaisesRegex(frappe.LinkExistsError, other.name):
			bordro.cancel()
		frappe.db.rollback(save_point="ledger_blocked_cancel")
		self.assertEqual(frappe.db.get_value("TR Bordro", bordro.name, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value("Journal Entry", bordro.journal_entry, "docstatus"), 1)

	def test_same_numbered_other_voucher_type_blocks_legacy_cancel(self):
		bordro = self._make_bordro().submit()
		bordro.reload()
		other = frappe.copy_doc(frappe.get_doc("Journal Entry", bordro.journal_entry))
		other.insert(ignore_permissions=True)
		other.submit()
		self._make_legacy_journal(bordro, bordro.journal_entry)
		frappe.db.set_value(
			"GL Entry",
			{"voucher_no": other.name},
			{
				"voucher_type": "Payment Entry",
				"voucher_no": bordro.journal_entry,
				"against_voucher_type": "TR Bordro",
				"against_voucher": bordro.name,
			},
		)
		bordro.db_set("cancellation_reason", "Belge türü kontrolü")
		bordro.reload()
		frappe.db.savepoint("voucher_type_blocked_cancel")
		with self.assertRaisesRegex(frappe.LinkExistsError, bordro.journal_entry):
			bordro.cancel()
		frappe.db.rollback(save_point="voucher_type_blocked_cancel")
		self.assertEqual(frappe.db.get_value("TR Bordro", bordro.name, "docstatus"), 1)

	def test_other_payrolls_ledger_rows_do_not_block_legacy_cancel(self):
		bordro = self._make_bordro().submit()
		bordro.reload()
		april = self._make_bordro("2027-04-15").submit()
		april.reload()
		frappe.db.set_value(
			"GL Entry",
			{"voucher_no": april.journal_entry},
			{"voucher_type": "TR Bordro", "voucher_no": april.name},
		)
		self._make_legacy_journal(bordro, bordro.journal_entry)
		bordro.db_set("cancellation_reason", "İlgisiz defter kontrolü")
		bordro.reload()
		bordro.cancel()
		self.assertEqual(frappe.db.get_value("TR Bordro", bordro.name, "docstatus"), 2)

	def test_cancel_rejects_a_changed_journal_link(self):
		bordro = self._make_bordro().submit()
		bordro.reload()
		other = frappe.copy_doc(frappe.get_doc("Journal Entry", bordro.journal_entry))
		other.docstatus = 0
		other.insert(ignore_permissions=True)
		other.submit()
		bordro.journal_entry = other.name
		bordro.cancellation_reason = "Bağlantı değişikliği"
		frappe.db.savepoint("changed_link_cancel")
		with self.assertRaisesRegex(frappe.ValidationError, "muhasebe fişi bağlantısı"):
			bordro.cancel()
		frappe.db.rollback(save_point="changed_link_cancel")
		self.assertEqual(frappe.db.get_value("Journal Entry", other.name, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value("TR Bordro", bordro.name, "docstatus"), 1)

	def test_discarded_draft_releases_period(self):
		draft = self._make_bordro()
		draft.discard()
		self.assertEqual(frappe.db.get_value("TR Bordro", draft.name, "docstatus"), 2)
		self.assertIsNone(frappe.db.get_value("TR Bordro", draft.name, "aktif_donem_anahtari"))
		replacement = self._make_bordro()
		self.assertEqual(replacement.aktif_donem_anahtari, f"{self.personel.name}|2027-03")

	def test_bordro_rejects_personel_without_read_permission(self):
		from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import validate_bordro_personel_access

		with self.assertRaises(frappe.PermissionError):
			validate_bordro_personel_access(self.personel.name, False)

	def _insert_march_leave(self):
		frappe.get_doc(
			{
				"doctype": "TR Izin",
				"personel": self.personel.name,
				"izin_tipi": "Ucretsiz Izin",
				"durum": "Onaylandı",
				"baslangic_tarihi": "2027-03-10",
				"bitis_tarihi": "2027-03-12",
			}
		).insert(ignore_permissions=True)

	@patch("erpnext.regional.turkey.doctype.tr_izin.tr_izin.today", return_value="2027-03-01")
	def test_approved_unpaid_leave_reduces_payroll_days(self, _today):
		self._insert_march_leave()
		bordro = self._make_bordro()
		self.assertEqual(bordro.calisma_gunu, 27)
		self.assertEqual(bordro.ucretsiz_izin_gunu, 3)
		self.assertEqual(bordro.sgk_matrah, 27000)
		for action in (bordro.save, bordro.submit):
			action()
			bordro.reload()
			self.assertEqual(bordro.calisma_gunu, 27)
			self.assertEqual(bordro.sgk_matrah, 27000)
			self.assertEqual(bordro.ucretsiz_izin_gunu, 3)
		je = frappe.get_doc("Journal Entry", bordro.journal_entry)
		self.assertEqual(je.docstatus, 1)
		self.assertEqual(je.total_debit, je.total_credit)
		wage = frappe.db.get_value("Account", {"account_number": "632.01", "company": self.company})
		self.assertEqual(sum(row.debit for row in je.accounts if row.account == wage), 27000)
		employee = build_sgk_bildirge_payload(bordro.name)["employees"][0]
		totals = build_bulk_sgk_bildirge_payload(self.company, "2027-03")["totals"]
		for values in (employee, totals):
			self.assertEqual((values["days"], values["gross"], values["sgk_base"]), (27, 27000, 27000))

	def test_bordro_submit_is_idempotent_and_cancel_reverses_journal_entry(self):
		bordro = self._make_bordro()

		bordro.submit()
		bordro.reload()
		self.assertTrue(bordro.journal_entry)
		self.assertEqual(bordro.approved_by, frappe.session.user)
		self.assertIsNotNone(bordro.approved_at)
		approved_at = bordro.approved_at
		journal_entry_name = bordro.journal_entry
		je = frappe.get_doc("Journal Entry", journal_entry_name)
		self.assertEqual(je.docstatus, 1)
		self.assertIn(f"TR Bordro: {bordro.name}", je.user_remark)
		self.assertEqual(len(je.accounts), 8)
		self.assertEqual(je.total_debit, bordro.isveren_maliyeti)
		self.assertEqual(je.total_debit, je.total_credit)
		for row in je.accounts:
			self.assertFalse(row.reference_type)
			self.assertFalse(row.reference_name)

		bordro.journal_entry = None  # A stale document must not bypass the persisted link.
		with self.assertRaises(frappe.ValidationError):
			bordro.run_method("on_submit")
		bordro.cancellation_reason = "Eksik fiş bağlantısı"
		with self.assertRaises(frappe.ValidationError):
			bordro.on_cancel()
		self.assertEqual(frappe.db.get_value("Journal Entry", journal_entry_name, "docstatus"), 1)

		bordro.reload()
		self.assertEqual(bordro.approved_at, approved_at)
		self.assertEqual(bordro.journal_entry, journal_entry_name)
		self.assertEqual(
			frappe.db.count("Journal Entry", {"company": self.company, "user_remark": je.user_remark}), 1
		)
		bordro.db_set("cancellation_reason", "Faz 9 reversal testi")
		bordro.cancel()
		self.assertFalse(bordro.flags.ignore_links)
		bordro.reload()
		self.assertEqual(bordro.docstatus, 2)
		self.assertEqual(bordro.journal_entry, journal_entry_name)
		self.assertEqual(frappe.db.get_value("Journal Entry", journal_entry_name, "docstatus"), 2)

	def test_second_approval_requires_different_system_manager(self):
		bordro = self._make_bordro().submit()
		with self.assertRaises(frappe.ValidationError):
			approve_bordro_second_level(bordro.name)
		bordro.reload()
		self.assertFalse(bordro.second_approved_by)

	def test_second_approval_cannot_be_repeated(self):
		bordro = self._make_bordro().submit()
		bordro.db_set("approved_by", "first@example.com")
		approve_bordro_second_level(bordro.name)
		bordro.reload()
		self.assertEqual(bordro.second_approved_by, frappe.session.user)
		self.assertIsNotNone(bordro.second_approved_at)
		with self.assertRaises(frappe.ValidationError):
			approve_bordro_second_level(bordro.name)
