# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Doviz Takip Doctype - Dovizli islem takibi.

Doviz alim/satim, kur farki faturasi, doviz pozisyon raporu.
TCMB efektif kur referansi ile calisir (manuel giris).
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, formatdate, getdate

from erpnext.regional.turkey.doviz_degerleme import calculate_exchange_difference


class TRDovizTakip(Document):
	"""Dovizli islem kaydi."""

	def validate(self):
		self._hesapla_tl_karsiligi()
		self._kontrol_kur()
		self._hesapla_kur_farki()
		self._kontrol_hesaplar()

	def _hesapla_tl_karsiligi(self):
		"""Doviz tutari * kur = TL karsiligi."""
		self.tl_karsiligi = flt(self.doviz_tutari) * flt(self.doviz_kuru)

	def _kontrol_kur(self):
		"""Kur sifir veya negatif olamaz."""
		if flt(self.doviz_kuru) <= 0:
			frappe.throw(_("Döviz kuru 0'dan büyük olmalıdır."))
		if flt(self.doviz_tutari) <= 0:
			frappe.throw(_("Döviz tutarı 0'dan büyük olmalıdır."))

	def _hesapla_kur_farki(self):
		"""Calculate valuation difference when a valuation rate is supplied."""
		degerleme_kuru = flt(self.get("degerleme_kuru"))
		if not degerleme_kuru:
			return
		result = calculate_exchange_difference(self.doviz_tutari, self.doviz_kuru, degerleme_kuru)
		self.kur_farki = result["difference"]

	def _kontrol_hesaplar(self):
		"""Hesaplar islem sirketine ait olmali; pozisyon hesabi bilanco hesabi olmali."""
		for fieldname in ("gider_hesabi", "gelir_hesabi", "pozisyon_hesabi"):
			account = self.get(fieldname)
			if not account:
				continue
			details = frappe.db.get_value("Account", account, ["company", "root_type"], as_dict=True) or {}
			if details.get("company") != self.company:
				frappe.throw(_("{0} hesabı {1} şirketine ait değil.").format(account, self.company))
			if fieldname == "pozisyon_hesabi" and details.get("root_type") not in ("Asset", "Liability"):
				frappe.throw(_("Döviz pozisyon hesabı bir varlık veya kaynak (bilanço) hesabı olmalıdır."))
		if self.pozisyon_hesabi and self.pozisyon_hesabi in (self.gider_hesabi, self.gelir_hesabi):
			frappe.throw(_("Döviz pozisyon hesabı kur farkı gelir/gider hesabından farklı olmalıdır."))

	def on_submit(self):
		from erpnext.regional.turkey.doviz_degerleme import validate_exchange_submit_permission

		if not validate_exchange_submit_permission():
			frappe.throw(
				_("Döviz değerleme onayı için Mali Müşavir veya System Manager rolü gereklidir."),
				frappe.PermissionError,
			)
		if self.journal_entry:
			frappe.throw(_("Bu döviz işlemi için zaten muhasebe kaydı var."))
		if not flt(self.kur_farki):
			return
		gain_account = self.gelir_hesabi if self.kur_farki > 0 else None
		loss_account = self.gider_hesabi if self.kur_farki < 0 else None
		from erpnext.regional.turkey.doviz_degerleme import build_exchange_journal_entry

		je = build_exchange_journal_entry(
			company=self.company,
			valuation={"difference": self.kur_farki},
			gain_account=gain_account,
			loss_account=loss_account,
			position_account=self.pozisyon_hesabi,
			posting_date=self.islem_tarihi,
		)
		je.insert(ignore_permissions=True)
		je.submit()
		self.db_set("journal_entry", je.name)

	def on_cancel(self):
		if self.journal_entry:
			je = frappe.get_doc("Journal Entry", self.journal_entry)
			if je.docstatus == 1:
				je.cancel()


def validate_doviz_report_permission(has_read_permission: bool | None = None) -> bool:
	"""Return whether the current actor may read the exchange report."""
	allowed = (
		frappe.has_permission("TR Doviz Takip", "read")
		if has_read_permission is None
		else has_read_permission
	)
	return bool(allowed)


@frappe.whitelist()
def get_doviz_pozisyonu(doviz_cinsi: str | None = None) -> dict:
	"""Doviz pozisyon raporu.

	Returns:
	        {
	                "doviz_bazinda": [{"cins": "USD", "alim": ..., "satim": ..., "net": ...}],
	                "toplam_tl_karsilik": ...
	        }
	"""
	if not validate_doviz_report_permission():
		frappe.throw(_("Döviz pozisyon raporuna erişmeye yetkiniz yok."), frappe.PermissionError)
	filters = "WHERE docstatus < 2"
	params = []

	if doviz_cinsi:
		filters += " AND doviz_cinsi = %s"
		params.append(doviz_cinsi)

	data = frappe.db.sql(
		f"""
		SELECT
			doviz_cinsi,
			SUM(CASE WHEN islem_turu IN ('Doviz Alim', 'Dovizli Tahsilat') THEN doviz_tutari ELSE 0 END) as alim,
			SUM(CASE WHEN islem_turu IN ('Doviz Satim', 'Dovizli Odeme') THEN doviz_tutari ELSE 0 END) as satim,
			SUM(tl_karsiligi) as tl_toplam
		FROM `tabTR Doviz Takip`
		{filters}
		GROUP BY doviz_cinsi
		ORDER BY tl_toplam DESC
		""",
		params,
		as_dict=True,
	)

	result = []
	for d in data:
		net = flt(d.alim) - flt(d.satim)
		result.append(
			{
				"doviz_cinsi": d.doviz_cinsi,
				"alim": flt(d.alim, 2),
				"satim": flt(d.satim, 2),
				"net_pozisyon": flt(net, 2),
				"tl_karsilik": flt(d.tl_toplam, 2),
			}
		)

	return {
		"doviz_bazinda": result,
		"toplam_tl_karsilik": sum(d["tl_karsilik"] for d in result),
	}
