"""Tests for foreign exchange valuation calculations."""

from __future__ import annotations

import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate

from erpnext.accounts.utils import get_fiscal_years

COMPANY = "_Test CADRO FX TRY"
OTHER_COMPANY = "_Test CADRO FX Other"


def acc(number):
	name = frappe.db.get_value("Account", {"company": COMPANY, "account_number": number}, "name")
	if not name:
		raise AssertionError(f"Missing FX test account: {number}")
	return name


class TestDovizDegerleme(unittest.TestCase):
	def test_exchange_submit_requires_accounting_role(self):
		from erpnext.regional.turkey.doviz_degerleme import validate_exchange_submit_permission

		self.assertTrue(validate_exchange_submit_permission(["Mali Müşavir"]))
		self.assertTrue(validate_exchange_submit_permission(["System Manager"]))
		self.assertFalse(validate_exchange_submit_permission(["Muhasebe Uzmanı"]))

	def test_positive_rate_difference_is_gain(self):
		from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

		result = calculate_exchange_difference(1000, 30, 32)
		self.assertEqual(result["historical_tl"], 30000)
		self.assertEqual(result["valued_tl"], 32000)
		self.assertEqual(result["difference"], 2000)
		self.assertEqual(result["direction"], "gain")

	def test_negative_rate_difference_is_loss(self):
		from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

		result = calculate_exchange_difference(1000, 32, 30)
		self.assertEqual(result["difference"], -2000)
		self.assertEqual(result["direction"], "loss")

	def test_rate_precision_is_preserved_until_tl_rounding(self):
		from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

		result = calculate_exchange_difference(1000, 30.0040, 30.0049)
		self.assertEqual(result["historical_tl"], 30004.00)
		self.assertEqual(result["valued_tl"], 30004.90)
		self.assertEqual(result["difference"], 0.90)

	def test_fractional_foreign_amount_is_not_rounded_as_tl(self):
		from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference

		result = calculate_exchange_difference(1.004, 30, 32)
		self.assertEqual(result["historical_tl"], 30.12)
		self.assertEqual(result["valued_tl"], 32.13)
		self.assertEqual(result["difference"], 2.01)

	def test_invalid_currency_amount_or_rate_is_rejected(self):
		from erpnext.regional.turkey.doviz_degerleme import DovizDegerlemeError, calculate_exchange_difference

		with self.assertRaises(DovizDegerlemeError):
			calculate_exchange_difference(0, 30, 32)

	def test_exchange_journal_builder_requires_accounts(self):
		from erpnext.regional.turkey.doviz_degerleme import DovizDegerlemeError, build_exchange_journal_entry

		with self.assertRaises(DovizDegerlemeError):
			build_exchange_journal_entry(
				company="Faz 9 Bordro Company",
				valuation={"difference": 2000, "direction": "gain"},
				gain_account=None,
				loss_account=None,
				position_account=None,
			)

	def test_gain_exchange_journal_has_balanced_debit_credit_rows(self):
		from erpnext.regional.turkey.doviz_degerleme import build_exchange_journal_entry

		je = build_exchange_journal_entry(
			company="Faz 9 Bordro Company",
			valuation={"difference": 2000, "direction": "gain"},
			gain_account="Exchange Gain - F9BC",
			loss_account="Exchange Loss - F9BC",
			position_account="Cash - F9BC",
		)
		self.assertEqual(sum(row.debit_in_account_currency or 0 for row in je.accounts), 2000)
		self.assertEqual(sum(row.credit_in_account_currency or 0 for row in je.accounts), 2000)

	def test_loss_exchange_journal_has_balanced_debit_credit_rows(self):
		from erpnext.regional.turkey.doviz_degerleme import build_exchange_journal_entry

		je = build_exchange_journal_entry(
			company="Faz 9 Bordro Company",
			valuation={"difference": -2000, "direction": "loss"},
			gain_account="Exchange Gain - F9BC",
			loss_account="Exchange Loss - F9BC",
			position_account="Cash - F9BC",
		)
		self.assertEqual(sum(row.debit_in_account_currency or 0 for row in je.accounts), 2000)
		self.assertEqual(sum(row.credit_in_account_currency or 0 for row in je.accounts), 2000)

	def test_zero_exchange_difference_does_not_create_journal_entry(self):
		from erpnext.regional.turkey.doviz_degerleme import DovizDegerlemeError, build_exchange_journal_entry

		with self.assertRaises(DovizDegerlemeError):
			build_exchange_journal_entry(
				company="Faz 9 Bordro Company",
				valuation={"difference": 0, "direction": "none"},
				gain_account="Exchange Gain - F9BC",
				loss_account="Exchange Loss - F9BC",
				position_account="Cash - F9BC",
			)


class TestDovizTakip(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		year = str(getdate().year)
		if not get_fiscal_years(getdate(), raise_on_missing=False):
			frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": year,
					"year_start_date": f"{year}-01-01",
					"year_end_date": f"{year}-12-31",
				}
			).insert()
		if not frappe.db.exists("Warehouse Type", "Transit"):
			frappe.get_doc({"doctype": "Warehouse Type", "name": "Transit"}).insert()
		for company, abbr in ((COMPANY, "CFX1"), (OTHER_COMPANY, "CFX2")):
			if frappe.db.exists("Company", company):
				continue
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": company,
					"abbr": abbr,
					"country": "Türkiye",
					"default_currency": "TRY",
					"create_chart_of_accounts_based_on": "Standard Template",
					"chart_of_accounts": "Turkey - Chart of Accounts",
				}
			).insert()

	def make_transaction(self, rate=30.0049):
		today = getdate()
		return frappe.get_doc(
			{
				"doctype": "TR Doviz Takip",
				"company": COMPANY,
				"islem_tarihi": add_days(today, -1 if today.day > 1 else 1),
				"islem_turu": "Doviz Alim",
				"doviz_cinsi": "USD",
				"doviz_tutari": 1000,
				"doviz_kuru": 30.004,
				"degerleme_kuru": rate,
				"pozisyon_hesabi": acc("100.01"),
				"gelir_hesabi": acc("646.01"),
				"gider_hesabi": acc("656.01"),
			}
		)

	def test_rejects_another_companys_accounts(self):
		doc = self.make_transaction()
		doc.company = OTHER_COMPANY
		with self.assertRaises(frappe.ValidationError) as error:
			doc.run_method("validate")
		self.assertIn(OTHER_COMPANY, str(error.exception))

	def test_position_cannot_double_as_loss_account(self):
		doc = self.make_transaction(30.0031)
		doc.gider_hesabi = doc.pozisyon_hesabi
		with self.assertRaises(frappe.ValidationError):
			doc.run_method("validate")

	def test_clearing_valuation_rate_prevents_stale_posting(self):
		doc = self.make_transaction().insert()
		self.assertEqual(doc.kur_farki, 0.90)
		doc.degerleme_kuru = None
		doc.submit()
		doc.reload()
		self.assertEqual(doc.kur_farki, 0)
		self.assertFalse(doc.journal_entry)

	def test_gain_and_loss_post_and_cancel_on_transaction_date(self):
		for rate, difference, debit, credit in (
			(30.0049, 0.90, "100.01", "646.01"),
			(30.0031, -0.90, "656.01", "100.01"),
		):
			with self.subTest(rate=rate):
				doc = self.make_transaction(rate).insert()
				doc.reload()
				doc.submit()
				doc.reload()
				self.assertEqual(doc.kur_farki, difference)
				self.assertTrue(doc.journal_entry)
				je = frappe.get_doc("Journal Entry", doc.journal_entry)
				self.assertEqual(je.docstatus, 1)
				self.assertEqual(je.company, COMPANY)
				self.assertEqual(getdate(je.posting_date), getdate(doc.islem_tarihi))
				self.assertCountEqual(
					[(row.account, row.debit, row.credit) for row in je.accounts],
					[(acc(debit), 0.90, 0), (acc(credit), 0, 0.90)],
				)
				doc.cancel()
				je.reload()
				self.assertEqual(je.docstatus, 2)
