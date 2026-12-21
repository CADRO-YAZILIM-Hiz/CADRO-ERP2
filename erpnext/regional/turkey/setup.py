# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public v3. See license.txt
"""CADRO Turkish regional setup.

Called by erpnext.setup.doctype.company.company.install_country_fixtures when a
company with country "Türkiye" is created. The Turkish chart of accounts lives in
accounts/doctype/account/chart_of_accounts/verified/tr_chart_of_accounts.json and the
default KDV templates (%20, %10, %1) in setup/setup_wizard/data/country_wise_tax.json.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def setup(company=None, patch=True):
	"""Entry point called after company creation and on every patch run."""
	make_custom_fields()
	setup_naming_series()
	setup_turkish_roles()
	install_tax_calendar()
	install_banka_formatlari()
	install_mutabakat_kurallari()
	if company:
		set_payment_method_accounts(company)


# Ödeme yöntemi -> hesap planındaki yaprak hesap. Çek, vadesi gelene kadar 101.01 Alınan Çekler'de
# bekler; havale/EFT doğrudan banka hesabına girer, nakit TL kasaya.
PAYMENT_METHOD_ACCOUNTS = {
	"Cash": "100.01",
	"Cheque": "101.01",
	"Wire Transfer": "102.01",
	"Bank Draft": "102.01",
}

# Aynı türde birden çok yaprak hesap olduğunda ERPNext'in seçtiği hesap rastgeledir (TL, EUR ve USD
# kasalar; 153 ve 157 stok hesapları). Yeni Türkiye şirketinde varsayılanlar bilinçli seçilir.
COMPANY_DEFAULT_ACCOUNTS = {
	"default_cash_account": "100.01",
	"default_bank_account": "102.01",
	"default_receivable_account": "120.01",
	"default_payable_account": "320.01",
	"default_inventory_account": "153.01",
	# Kambiyo: gerçekleşen kâr 646.01, zarar 656.01; değerleme (realize olmamış) farkı ayrı hesapta.
	"exchange_gain_account": "646.01",
	"exchange_loss_account": "656.01",
	"exchange_gain_loss_account": "646.02",
	"unrealized_exchange_gain_loss_account": "646.02",
	"bank_charges_account": "653.01",
	"write_off_account": "659.01",
}


def set_company_defaults(doc, method=None):
	"""Company `on_update` kancası: yeni Türkiye şirketinin varsayılan kasa, stok, kambiyo, banka masrafı
	ve yazılan fark hesaplarını ayarla.

	ERPNext varsayılanları hesap türüne göre kendisi seçer ve seçim belirsiz kaldığında yanlış hesabı
	(örn. USD KASA) alır; bu kanca ERPNext'in kendi atamasından sonra çalışır.
	"""
	from erpnext.regional import get_country_package

	if not doc.flags.in_insert or get_country_package(doc.country or "") != "turkey":
		return
	for fieldname, number in COMPANY_DEFAULT_ACCOUNTS.items():
		account = frappe.db.get_value(
			"Account", {"company": doc.name, "account_number": number, "is_group": 0}, "name"
		)
		if account and doc.get(fieldname) != account:
			doc.db_set(fieldname, account)


def set_payment_method_accounts(company):
	"""Bağlı hesabı olmayan çek/havale ödeme yöntemlerini şirketin hesaplarına bağla.

	Bağlanmadığında bu yöntemlerle yapılan tahsilat ve ödemeler hesap bulamaz. Mevcut bir bağlantıya
	dokunulmaz.
	"""
	for mode, number in PAYMENT_METHOD_ACCOUNTS.items():
		if not frappe.db.exists("Mode of Payment", mode):
			continue
		account = frappe.db.get_value(
			"Account", {"company": company, "account_number": number, "is_group": 0}, "name"
		)
		if not account:
			continue
		if frappe.db.exists("Mode of Payment Account", {"parent": mode, "company": company}):
			continue
		mode_of_payment = frappe.get_doc("Mode of Payment", mode)
		mode_of_payment.append("accounts", {"company": company, "default_account": account})
		mode_of_payment.save(ignore_permissions=True)


def setup_naming_series():
	"""Add VUK-compliant naming series for Turkish invoices and journal entries."""
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	naming_map = {
		"Sales Invoice": "FAT-.YYYY.-\nFAT-IADE-.YYYY.-",
		"Purchase Invoice": "ALIS-FAT-.YYYY.-\nALIS-IADE-.YYYY.-",
		"Journal Entry": "YVM-.YYYY.-",
	}

	for doctype, series in naming_map.items():
		try:
			make_property_setter(
				doctype,
				"naming_series",
				"options",
				series,
				"Text",
				validate_fields_for_doctype=False,
			)
		except Exception:
			pass
		frappe.db.commit()


def setup_turkish_roles():
	"""Create 'Muhasebe Uzmanı' and 'Mali Müşavir' roles with Turkish permissions."""
	roles = [
		{
			"role_name": "Muhasebe Uzmanı",
			"desk_access": 1,
			"restrict_to_domain": "",
		},
		{
			"role_name": "Mali Müşavir",
			"desk_access": 1,
			"restrict_to_domain": "",
		},
	]
	for role in roles:
		if not frappe.db.exists("Role", role["role_name"]):
			frappe.get_doc({"doctype": "Role", **role}).insert(ignore_permissions=True)
			frappe.db.commit()


def install_tax_calendar():
	"""Install default Turkish tax calendar if not already present."""
	try:
		from erpnext.regional.turkey.doctype.tr_vergi_takvimi.tr_vergi_takvimi import (
			install_default_tax_calendar,
		)

		install_default_tax_calendar()
	except Exception:
		pass


def install_banka_formatlari():
	"""Install default Turkish bank CSV/XLSX format definitions."""
	try:
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
	except Exception:
		pass


def install_mutabakat_kurallari():
	"""Install default reconciliation rules."""
	try:
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()
	except Exception:
		pass


def make_custom_fields(update=True):
	fields = get_custom_fields()
	if fields:
		create_custom_fields(fields, ignore_validate=frappe.flags.in_patch, update=update)


def get_custom_fields():
	"""Turkish custom fields on Journal Entry and Company-level DocTypes.

	Adds yevmiye_numarasi and yevmiye_sira_no to Journal Entry for TDHP compliance.
	"""
	return {
		"Journal Entry": [
			{
				"fieldname": "yevmiye_numarasi",
				"fieldtype": "Data",
				"label": "Yevmiye Numarası",
				"insert_after": "naming_series",
				"read_only": 1,
				"no_copy": 1,
				"in_list_view": 1,
				"in_standard_filter": 1,
				"search_index": 1,
			},
			{
				"fieldname": "yevmiye_sira_no",
				"fieldtype": "Int",
				"label": "Yevmiye Sıra No",
				"insert_after": "yevmiye_numarasi",
				"read_only": 1,
				"no_copy": 1,
				"hidden": 1,
			},
		]
	}


def install_default_data_after_migrate():
	"""Load Turkish regional DocTypes and default data after every migrate.

	The Turkey-specific DocTypes live below ``regional/turkey/doctype`` while the
	module registry exposes the parent ``Regional`` module. Frappe's normal
	module walk therefore does not discover these files on a fresh site. Reload
	them explicitly so a new site gets the same metadata as an existing site.
	Every operation is idempotent and safe to repeat during migration.
	"""
	from frappe.modules.import_file import import_file_by_path

	for doctype in (
		"tr_personel",
		"tr_bordro",
		"tr_yevmiye_numarasi",
		"tr_izin",
		"tr_stopaj",
		"tr_bildirim",
		"tr_butce",
		"tr_butce_kalemi",
		"tr_denetim_iz_kaydi",
		"tr_doviz_takip",
		"tr_gumruk_beyani",
		"tr_gumruk_kalemi",
		"tr_vergi_takvimi",
		"tr_kdv_iade",
	):
		try:
			doctype_path = frappe.get_app_path(
				"erpnext", "regional", "turkey", "doctype", doctype, f"{doctype}.json"
			)
			import_file_by_path(doctype_path, force=True, ignore_version=True)
			frappe.db.commit()
		except Exception:
			frappe.log_error(
				frappe.get_traceback(),
				f"Türkiye DocType yüklenemedi: {doctype}",
			)
	try:
		from erpnext.regional.turkey.doctype.tr_bordro.tr_bordro import backfill_aktif_donem_anahtari

		backfill_aktif_donem_anahtari()
	except Exception:
		frappe.log_error(frappe.get_traceback(), "TR Bordro dönem anahtarı doldurulamadı")
	try:
		install_banka_formatlari()
	except Exception:
		pass
	try:
		install_mutabakat_kurallari()
	except Exception:
		pass
