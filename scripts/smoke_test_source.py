# Smoke Test - CADRO ERP2
import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, nowdate

COMPANY = "CADRO Smoke Test A.S."
ABBR = "SMK"
SUPPLIER = "SMK Tedarikci"
CUSTOMER = "SMK Musteri"
ITEM = "SMK-MAL-001"
TODAY = str(nowdate())
TOMORROW = str(add_days(TODAY, 1))
WAREHOUSE = f"Stores - {ABBR}"


def _acc(n):
	return frappe.db.get_value("Account", {"company": COMPANY, "account_number": n}, "name") or ""


def _gl(n):
	return flt(
		frappe.db.sql(
			"SELECT COALESCE(SUM(debit-credit),0) FROM `tabGL Entry` WHERE company=%s AND account=%s AND is_cancelled=0",
			(COMPANY, _acc(n)),
		)[0][0],
		2,
	)


def _stock():
	r = frappe.db.get_value("Bin", {"item_code": ITEM, "warehouse": WAREHOUSE}, ["actual_qty", "stock_value"])
	return (flt(r[0]), flt(r[1], 2)) if r else (0, 0)


def _out(d, n):
	return flt(frappe.db.get_value(d, n, "outstanding_amount"), 2)


class SmokeTestFull(IntegrationTestCase):
	def test_full_smoke(self):
		print("\n" + "=" * 60)
		print("  CADRO-ERP2 SMOKE TEST BASLIYOR")
		print("=" * 60)
		self._altyapi()
		self._sirket()
		self._kartlar()
		self._muhasebe()
		self._yevmiye_no()
		self._alim()
		self._satis()
		self._odeme()
		self._bilanco()
		self._raporlar()
		self._kdv()
		print("\n" + "=" * 60)
		print("  TUM SMOKE TESTLER BASARIYLA GECTI!")
		print("=" * 60)

	def _altyapi(self):
		print("\n-- SMOKE-01: ALTYAPI --")
		self.assertGreater(frappe.db.count("DocType"), 10)
		self.assertTrue(
			frappe.db.exists(
				"Fiscal Year",
				{"disabled": 0, "year_start_date": ["<=", TODAY], "year_end_date": [">=", TODAY]},
			)
		)
		apps = frappe.get_installed_apps()
		self.assertIn("frappe", apps)
		self.assertIn("erpnext", apps)
		print("  OK Altyapi (DB, Fiscal Year, Apps)")

	def _sirket(self):
		print("\n-- SMOKE-02: SIRKET & TDHP --")
		if not frappe.db.exists("Company", COMPANY):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": COMPANY,
					"abbr": ABBR,
					"default_currency": "TRY",
					"country": "T\u00fcrkiye",
					"create_chart_of_accounts_based_on": "Standard Template",
					"chart_of_accounts": "Turkey - Chart of Accounts",
					"enable_perpetual_inventory": 1,
				}
			).insert(ignore_permissions=True)
			frappe.db.commit()
		self.assertTrue(frappe.db.exists("Company", COMPANY))
		for n in [
			"100.01",
			"102.01",
			"120.01",
			"153.01",
			"191.01.04",
			"320.01",
			"391.01.04",
			"500.01",
			"600.01",
			"621.01",
		]:
			self.assertIsNotNone(_acc(n), f"Eksik TDHP hesabi: {n}")
		print("  OK Sirket + 10 TDHP hesabi hazir")

	def _kartlar(self):
		print("\n-- SMOKE-03: TEMEL KARTLAR --")
		if not frappe.db.exists("Supplier", SUPPLIER):
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": SUPPLIER,
					"supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}),
				}
			).insert(ignore_permissions=True)
		if not frappe.db.exists("Customer", CUSTOMER):
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": CUSTOMER,
					"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
					"territory": frappe.db.get_value("Territory", {"is_group": 0}),
				}
			).insert(ignore_permissions=True)
		if not frappe.db.exists("Item", ITEM):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": ITEM,
					"item_name": "Smoke Test Mali",
					"item_group": frappe.db.get_value("Item Group", {"is_group": 0}),
					"stock_uom": "Nos",
					"is_stock_item": 1,
					"item_defaults": [{"company": COMPANY, "default_warehouse": WAREHOUSE}],
				}
			).insert(ignore_permissions=True)
		frappe.db.commit()
		self.assertTrue(frappe.db.exists("Supplier", SUPPLIER))
		self.assertTrue(frappe.db.exists("Customer", CUSTOMER))
		self.assertTrue(frappe.db.exists("Item", ITEM))
		print("  OK Tedarikci, Musteri, Urun kartlari")

	def _muhasebe(self):
		print("\n-- SMOKE-04: MUHASEBE --")
		je = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"voucher_type": "Journal Entry",
				"company": COMPANY,
				"posting_date": TODAY,
				"accounts": [
					{"account": _acc("102.01"), "debit_in_account_currency": 20000},
					{"account": _acc("500.01"), "credit_in_account_currency": 20000},
				],
			}
		).insert(ignore_permissions=True)
		je.submit()
		self.assertEqual(flt(je.total_debit), flt(je.total_credit))
		self.assertEqual(_gl("102.01"), 20000)
		self.assertEqual(_gl("500.01"), -20000)
		print(f"  OK JE: Borc=Alacak={je.total_debit:,.0f} TL, Banka=20.000, Sermaye=20.000")

	def _yevmiye_no(self):
		print("\n-- SMOKE-05: YEVMIYE NUMARASI --")
		from erpnext.regional.turkey.doctype.tr_yevmiye_numarasi.tr_yevmiye_numarasi import (
			format_yevmiye_number,
			get_next_yevmiye_number,
		)

		self.assertTrue(frappe.db.exists("DocType", "TR Yevmiye Numarasi"))
		for fld in ["yevmiye_numarasi", "yevmiye_sira_no"]:
			self.assertTrue(frappe.db.exists("Custom Field", f"Journal Entry-{fld}"))
		n = get_next_yevmiye_number(COMPANY, TODAY)
		fmt = format_yevmiye_number(COMPANY, n, TODAY)
		self.assertIn("YVM-", fmt)
		print(f"  OK Yevmiye No: {fmt}")

	def _alim(self):
		print("\n-- SMOKE-06: SATIN ALMA --")
		from erpnext.accounts.services.taxes import _get_taxes_and_charges
		from erpnext.buying.doctype.purchase_order.mapper import make_purchase_receipt
		from erpnext.stock.doctype.purchase_receipt.mapper import make_purchase_invoice

		po = frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"company": COMPANY,
				"supplier": SUPPLIER,
				"currency": "TRY",
				"transaction_date": TODAY,
				"schedule_date": TODAY,
				"set_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": ITEM,
						"qty": 100,
						"rate": 50,
						"schedule_date": TODAY,
						"warehouse": WAREHOUSE,
					}
				],
			}
		)
		for row in _get_taxes_and_charges("Purchase Taxes and Charges Template", f"KDV %20 - {ABBR}"):
			po.append("taxes", row)
		po.insert(ignore_permissions=True)
		po.submit()
		self.assertEqual(flt(po.grand_total, 2), 6000)
		pr = make_purchase_receipt(po.name)
		pr.insert(ignore_permissions=True)
		pr.submit()
		q, v = _stock()
		self.assertEqual(q, 100)
		self.assertAlmostEqual(v, 5000, delta=0.01)
		pi = make_purchase_invoice(pr.name)
		pi.bill_no = "SMK-001"
		pi.bill_date = TODAY
		pi.insert(ignore_permissions=True)
		pi.submit()
		self.assertEqual(_gl("191.01.04"), 1000)
		print(f"  OK PO+PR+PI: Stok={q:.0f} adet, KDV=1.000 TL")

	def _satis(self):
		print("\n-- SMOKE-07: SATIS --")
		from erpnext.accounts.services.taxes import _get_taxes_and_charges
		from erpnext.selling.doctype.sales_order.mapper import make_delivery_note
		from erpnext.stock.doctype.delivery_note.mapper import make_sales_invoice

		so = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"company": COMPANY,
				"customer": CUSTOMER,
				"currency": "TRY",
				"transaction_date": TOMORROW,
				"delivery_date": TOMORROW,
				"set_warehouse": WAREHOUSE,
				"items": [
					{
						"item_code": ITEM,
						"qty": 40,
						"rate": 80,
						"delivery_date": TOMORROW,
						"warehouse": WAREHOUSE,
					}
				],
			}
		)
		for row in _get_taxes_and_charges("Sales Taxes and Charges Template", f"KDV %20 - {ABBR}"):
			so.append("taxes", row)
		so.insert(ignore_permissions=True)
		so.submit()
		dn = make_delivery_note(so.name)
		dn.insert(ignore_permissions=True)
		dn.submit()
		q, v = _stock()
		self.assertEqual(q, 60, f"Depoda 60 adet kalmali, {q:.0f} var")
		si = make_sales_invoice(dn.name)
		si.insert(ignore_permissions=True)
		si.submit()
		self.assertAlmostEqual(_gl("391.01.04"), -640, delta=0.01)
		print(f"  OK SO+DN+SI: Kalan={q:.0f} adet, Hesaplanan KDV=640 TL")

	def _odeme(self):
		print("\n-- SMOKE-08: ODEME & TAHSILAT --")
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		pi = frappe.db.get_value("Purchase Invoice", {"company": COMPANY}, "name")
		pe = get_payment_entry("Purchase Invoice", pi, bank_account=_acc("102.01"))
		pe.mode_of_payment = "Wire Transfer"
		pe.reference_no = "SMK-ODM-1"
		pe.reference_date = TOMORROW
		pe.insert(ignore_permissions=True)
		pe.submit()
		self.assertEqual(_out("Purchase Invoice", pi), 0)
		si = frappe.db.get_value("Sales Invoice", {"company": COMPANY}, "name")
		pe2 = get_payment_entry("Sales Invoice", si, bank_account=_acc("100.01"))
		pe2.mode_of_payment = "Cash"
		pe2.insert(ignore_permissions=True)
		pe2.submit()
		self.assertEqual(_out("Sales Invoice", si), 0)
		print("  OK Tedarikci odendi + Musteri tahsil edildi")

	def _bilanco(self):
		print("\n-- SMOKE-09: BILANCO --")
		aktif = _gl("100.01") + _gl("102.01") + _gl("120.01") + _gl("153.01") + _gl("191.01.04")
		pasif = abs(_gl("320.01") + _gl("391.01.04") + _gl("500.01") + _gl("600.01") + _gl("621.01"))
		q, v = _stock()
		self.assertAlmostEqual(
			_gl("153.01"),
			v,
			delta=0.01,
			msg=f"STOK-GL MUTABAKATSIZ! GL={_gl('153.01'):,.0f} != Fiziki={v:,.0f}",
		)
		self.assertAlmostEqual(
			aktif, pasif, delta=0.02, msg=f"BILANCO DENGESIZ! Aktif={aktif:,.0f} != Pasif={pasif:,.0f}"
		)
		print(f"  OK Aktif={aktif:,.0f} = Pasif={pasif:,.0f} | Stok-GL mutabik ({q:.0f} adet x 50 TL)")

	def _raporlar(self):
		print("\n-- SMOKE-10: RAPORLAR & E-BELGE --")
		reports = [
			"TR Yevmiye Defteri",
			"TR Defter-i Kebir",
			"TR KDV Beyannamesi",
			"TR BA Formu",
			"TR BS Formu",
			"TR Ayrintili Bilanco",
			"TR Gelir Tablosu",
			"TR Kesin Mizan",
			"TR KDV Tevkifati",
			"TR Kur Degerleme VUK280",
			"TR Damga Vergisi",
			"TR Nakit Akis",
		]
		missing = [r for r in reports if not frappe.db.exists("Report", r)]
		self.assertEqual(len(missing), 0, f"Eksik raporlar: {missing}")
		for dt in ["CADRO EDocument Log", "GIB EBelge Settings"]:
			self.assertTrue(frappe.db.exists("DocType", dt), f"Eksik doctype: {dt}")
		from erpnext.regional.turkey.e_document_contract import can_transition

		self.assertTrue(can_transition("draft", "queued"))
		self.assertFalse(can_transition("draft", "accepted"))
		print(f"  OK {len(reports)} TDHP raporu + E-Belge altyapisi")

	def _kdv(self):
		print("\n-- SMOKE-11: VERGI / KDV --")
		self.assertAlmostEqual(_gl("191.01.04"), 1000, delta=0.01, msg="Indirilecek KDV 1.000 TL olmali")
		self.assertAlmostEqual(abs(_gl("391.01.04")), 640, delta=0.01, msg="Hesaplanan KDV 640 TL olmali")
		print("  OK KDV: Indirilecek=1.000, Hesaplanan=640, Devreden=360 TL")
