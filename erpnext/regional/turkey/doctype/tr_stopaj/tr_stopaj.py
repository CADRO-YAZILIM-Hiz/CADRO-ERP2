# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Stopaj Doctype - Turk vergi kesintisi (stopaj) takibi.

GVK 94. madde kapsaminda stopaj kesintileri:
- Kira stopaji %20
- Serbest meslek stopaji %20
- Gider pusulasi stopaji % (degisken)
- Temettu stopaji %15
- Faiz stopaji %10
- Telif stopaji %20

Otomatik stopaj hesaplama ve muhtasar donemi takibi.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, getdate

# Varsayilan stopaj oranlari (GVK 94)
DEFAULT_ORANLAR = {
	"Kira Stopajı": 20,
	"Serbest Meslek Stopajı": 20,
	"Gider Pusulası Stopajı": 10,
	"Temettü Stopajı": 15,
	"Faiz Stopajı": 10,
	"Telif Stopajı": 20,
	"Diğer": 10,
}


def validate_stopaj_submit_permission(roles: list[str] | None = None) -> bool:
	roles = roles or frappe.get_roles(frappe.session.user)
	return bool({"Mali Müşavir", "System Manager"}.intersection(roles))


def validate_stopaj_amounts(odeme_tutari: float, stopaj_orani: float) -> None:
	"""Validate gross payment and withholding rate before calculation."""
	if flt(odeme_tutari) < 0:
		frappe.throw(_("Brüt ödeme tutarı negatif olamaz."), frappe.ValidationError)
	if flt(stopaj_orani) < 0 or flt(stopaj_orani) > 100:
		frappe.throw(_("Stopaj oranı 0 ile 100 arasında olmalıdır."), frappe.ValidationError)


def validate_stopaj_duplicate(
	stopaj_tarihi: str, stopaj_turu: str, belge_no: str | None, current_name: str | None = None
) -> None:
	"""Reject duplicate non-cancelled withholding records for one source document."""
	if not belge_no:
		return
	existing = frappe.db.exists(
		"TR Stopaj",
		{
			"stopaj_tarihi": stopaj_tarihi,
			"stopaj_turu": stopaj_turu,
			"belge_no": belge_no,
			"docstatus": ["!=", 2],
			"name": ["!=", current_name or ""],
		},
	)
	if existing:
		frappe.throw(
			_("Bu belge için zaten bir stopaj kaydı var: {0}").format(existing), frappe.ValidationError
		)


class TRStopaj(Document):
	"""Turk stopaj kaydi."""

	def validate(self):
		if not self.company:
			frappe.throw(_("Stopaj için şirket gereklidir."))
		validate_stopaj_amounts(self.odeme_tutari, self.stopaj_orani)
		validate_stopaj_duplicate(self.stopaj_tarihi, self.stopaj_turu, self.belge_no, self.name)
		self._validate_account_company()
		self._hesapla_stopaj()
		if not self.muhtasar_donemi:
			self._set_muhtasar_donemi()

	def _validate_account_company(self):
		"""Selected accounts must belong to the stopaj Company."""
		for fieldname in ("gider_hesabi", "stopaj_hesabi"):
			account = self.get(fieldname)
			if not account:
				continue
			if not self.company:
				frappe.throw(
					_("Muhasebe hesabı seçildiğinde şirket alanı zorunludur."), frappe.ValidationError
				)
			account_company = frappe.db.get_value("Account", account, "company")
			if account_company != self.company:
				frappe.throw(
					_("{0} hesabı {1} şirketine ait değil.").format(account, self.company),
					frappe.ValidationError,
				)

	def _hesapla_stopaj(self):
		"""Brut uzerinden stopaj hesapla."""
		brut = flt(self.odeme_tutari)
		oran = flt(self.stopaj_orani) / 100.0
		self.stopaj_tutari = flt(brut * oran, 2)
		self.net_odeme = flt(brut - self.stopaj_tutari, 2)

	def _set_muhtasar_donemi(self):
		"""Muhtasar donemi: YYYY/AA formatinda."""
		if self.stopaj_tarihi:
			d = getdate(self.stopaj_tarihi)
			self.muhtasar_donemi = f"{d.year}/{d.month:02d}"
			self.donem = f"{d.year}-{d.month:02d}-01"

	def before_insert(self):
		if self.stopaj_turu in DEFAULT_ORANLAR and not self.stopaj_orani:
			self.stopaj_orani = DEFAULT_ORANLAR[self.stopaj_turu]

	def on_submit(self):
		if not validate_stopaj_submit_permission():
			frappe.throw(
				_("Stopaj onayı için Mali Müşavir veya System Manager rolü gereklidir."),
				frappe.PermissionError,
			)
		if self.journal_entry:
			frappe.throw(_("Bu stopaj için zaten muhasebe kaydı var."))
		je = build_stopaj_journal_entry(self)
		je.insert(ignore_permissions=True)
		je.submit()
		self.db_set("journal_entry", je.name)

	def on_cancel(self):
		if self.journal_entry:
			je = frappe.get_doc("Journal Entry", self.journal_entry)
			if je.docstatus == 1:
				je.cancel()


def build_stopaj_journal_entry(stopaj: dict | Document):
	"""Build a balanced Journal Entry for a withholding record."""
	company = stopaj.get("company") if hasattr(stopaj, "get") else None
	gider_hesabi = stopaj.get("gider_hesabi") if hasattr(stopaj, "get") else None
	stopaj_hesabi = stopaj.get("stopaj_hesabi") if hasattr(stopaj, "get") else None
	tutar = flt(stopaj.get("stopaj_tutari") if hasattr(stopaj, "get") else 0, 2)
	if not company or not gider_hesabi or not stopaj_hesabi or tutar <= 0:
		frappe.throw(
			_("Stopaj muhasebesi için şirket, hesaplar ve pozitif tutar gereklidir."), frappe.ValidationError
		)
	for account in (gider_hesabi, stopaj_hesabi):
		account_company = frappe.db.get_value("Account", account, "company")
		if account_company != company:
			frappe.throw(_("Muhasebe hesabı belge şirketiyle aynı olmalıdır."), frappe.ValidationError)
	je = frappe.new_doc("Journal Entry")
	je.company = company
	je.posting_date = stopaj.get("stopaj_tarihi") or frappe.utils.today()
	je.user_remark = _("Stopaj muhasebesi: {0}").format(stopaj.get("name") or "")
	je.append("accounts", {"account": gider_hesabi, "debit_in_account_currency": tutar})
	je.append("accounts", {"account": stopaj_hesabi, "credit_in_account_currency": tutar})
	return je


@frappe.whitelist()
def get_muhtasar_ozeti(donem: str) -> dict:
	"""Belirli bir muhtasar donemi icin stopaj ozeti.

	Args:
	        donem: "2026/01" formatinda muhtasar donemi

	Returns:
	        Stopaj turune gore toplamlar
	"""
	data = frappe.db.sql(
		"""
		SELECT stopaj_turu, COUNT(*) as adet, SUM(stopaj_tutari) as toplam
		FROM `tabTR Stopaj`
		WHERE muhtasar_donemi = %s AND durum != 'İptal' AND docstatus < 2
		GROUP BY stopaj_turu
		ORDER BY toplam DESC
		""",
		donem,
		as_dict=True,
	)

	genel_toplam = sum(d.toplam for d in data)

	return {
		"donem": donem,
		"kalemler": [
			{"stopaj_turu": d.stopaj_turu, "adet": d.adet, "toplam": flt(d.toplam, 2)} for d in data
		],
		"genel_toplam": flt(genel_toplam, 2),
	}
