"""Monthly payroll regression tests without inserting personnel or payroll records."""

from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import TRBordro, approve_bordro_second_level
from erpnext.regional.turkey.doctype.tr_personel.tr_personel import TRPersonel


class TestBordroDonem(TestCase):
	def test_overlapping_leave_is_deducted_once_for_the_whole_month(self):
		personel = frappe._dict(name="TEST-PERSONEL", brut_ucret=30000)
		rows = [
			frappe._dict(baslangic_tarihi="2027-02-28", bitis_tarihi="2027-03-02"),
			frappe._dict(baslangic_tarihi="2027-03-02", bitis_tarihi="2027-03-03"),
			frappe._dict(baslangic_tarihi="2027-03-31", bitis_tarihi="2027-04-02"),
		]
		for donem in ("2027-03-01", "2027-03-15"):
			with self.subTest(donem=donem):
				bordro = TRBordro(
					{
						"doctype": "TR Bordro",
						"personel": personel.name,
						"donem": donem,
						"calisma_gunu": 30,
						"ucretsiz_izin_gunu": 0,
					}
				)
				with (
					patch.object(frappe, "get_doc", return_value=personel),
					patch.object(frappe.db, "sql", side_effect=[rows, [(0,)], rows, [(0,)]]),
				):
					for _ in range(2):
						bordro._hesapla_bordro()
						self.assertEqual(bordro.calisma_gunu, 26)
						self.assertEqual(bordro.ucretsiz_izin_gunu, 4)
						self.assertEqual(bordro.sgk_matrah, 26000)
						self.assertEqual(bordro._get_donem_brutu(), 26000)

	def test_zero_payable_days_survive_recalculation(self):
		personel = frappe._dict(name="TEST-PERSONEL", brut_ucret=30000)
		bordro = TRBordro(
			{"doctype": "TR Bordro", "personel": personel.name, "donem": "2027-03-15", "calisma_gunu": 3}
		)
		with (
			patch.object(frappe, "get_doc", return_value=personel),
			patch.object(TRBordro, "_hesapla_gelir_vergisi", return_value=0),
			patch(
				"erpnext.regional.turkey.doctype.tr_izin.tr_izin.get_approved_unpaid_leave_days",
				side_effect=[5, 5, 0],
			),
		):
			for _ in range(2):
				bordro._hesapla_bordro()
				self.assertEqual(
					(bordro.calisma_gunu, bordro.ucretsiz_izin_gunu, bordro.net_ucret), (0, 3, 0)
				)
			bordro._hesapla_bordro()
			self.assertEqual((bordro.calisma_gunu, bordro.ucretsiz_izin_gunu), (3, 0))

	def test_approval_locks_document_and_checks_session_permission_before_writing(self):
		bordro = Mock()
		bordro.check_permission.side_effect = frappe.PermissionError
		with (
			patch.object(frappe, "get_roles", return_value=["System Manager"]) as roles,
			patch.object(frappe, "get_doc", return_value=bordro) as load,
			self.assertRaises(frappe.PermissionError),
		):
			approve_bordro_second_level("TEST-BORDRO")
		roles.assert_called_once_with(frappe.session.user)
		load.assert_called_once_with("TR Bordro", "TEST-BORDRO", for_update=True)
		bordro.check_permission.assert_called_once_with("submit")
		bordro.db_set.assert_not_called()

	def test_failed_reversal_does_not_bypass_link_checks(self):
		bordro = TRBordro({"doctype": "TR Bordro", "journal_entry": "TEST-JE", "cancellation_reason": "Test"})
		journal = Mock(docstatus=1)
		journal.cancel.side_effect = RuntimeError("reversal failed")
		with patch.object(frappe, "get_doc", return_value=journal):
			with self.assertRaisesRegex(RuntimeError, "reversal failed"):
				bordro.on_cancel()
			self.assertFalse(bordro.flags.ignore_links)
			self.assertIsNone(getattr(bordro, "ignore_linked_doctypes", None))
			journal.cancel.side_effect = None
			with (
				patch.object(frappe.db, "get_value", return_value=1),
				self.assertRaises(frappe.ValidationError),
			):
				bordro.on_cancel()
			self.assertFalse(bordro.flags.ignore_links)

	def test_employee_department_checked_even_without_personnel_company(self):
		personel = TRPersonel(
			{"doctype": "TR Personel", "employee": "TEST-EMP", "company": None, "departman": "Sales"}
		)
		employee = frappe._dict(company="Test Company", department="Finance")
		with (
			patch.object(frappe.db, "get_value", return_value=employee),
			self.assertRaises(frappe.ValidationError),
		):
			personel._validate_employee_company()
