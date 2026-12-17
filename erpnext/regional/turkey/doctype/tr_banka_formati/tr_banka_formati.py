# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Turk Banka Formati Doctype.

Turk bankalarinin hesap hareketi (CSV/XLSX) format tanimlarini saklar.
Banka ekstresi iceri aktarirken otomatik kolon esleme icin kullanilir.
"""

from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe import _


class TRBankaFormati(Document):
	"""Banka format tanimi."""

	def validate(self):
		"""Kolon eslemelerini dogrula."""
		if not self.kolon_esleme:
			frappe.throw(_("En az bir kolon eşlemesi tanımlanmalıdır."))

		required_fields = {"date", "amount"}
		mapped_fields = {row.standart_alan for row in self.kolon_esleme}

		# amount veya deposit+withdrawal kombinasyonu olmali
		has_amount = "amount" in mapped_fields
		has_combined = "deposit" in mapped_fields and "withdrawal" in mapped_fields

		if not has_amount and not has_combined:
			frappe.throw(
				_("'amount' alanı veya 'deposit'+'withdrawal' alanları eşlenmelidir.")
			)

		if "date" not in mapped_fields:
			frappe.throw(_("'date' (tarih) alanı eşlenmelidir."))

	def get_mapping_dict(self) -> dict[str, str]:
		"""Standart alan -> dosya kolon adi mapping dondur."""
		return {row.standart_alan: row.dosya_kolon_adi for row in self.kolon_esleme}

	def get_reverse_mapping(self) -> dict[str, str]:
		"""Dosya kolon adi -> standart alan mapping dondur."""
		return {row.dosya_kolon_adi: row.standart_alan for row in self.kolon_esleme}


@frappe.whitelist()
def get_banka_formati(banka_adi: str) -> dict | None:
	"""Banka adina gore format tanimini dondur.

	Args:
		banka_adi: Banka adi (ornek: 'Garanti BBVA', 'Yapi Kredi')

	Returns:
		Format bilgisi dict veya None
	"""
	if not frappe.has_permission("TR Banka Formati", "read"):
		frappe.throw(_("Banka formatlarını görüntüleme yetkiniz yok."), frappe.PermissionError)

	format_name = frappe.db.get_value(
		"TR Banka Formati",
		{"banka_adi": ["like", f"%{banka_adi}%"], "aktif": 1},
		"name",
	)
	if not format_name:
		# Tam eşleşme bulunamazsa ilk aktif formatı döndür
		format_name = frappe.db.get_value(
			"TR Banka Formati",
			{"aktif": 1, "banka_adi": ["like", f"%{banka_adi.split()[0]}%"]},
			"name",
		)

	if format_name:
		doc = frappe.get_doc("TR Banka Formati", format_name)
		result = {
			"banka_adi": doc.banka_adi,
			"dosya_tipi": doc.dosya_tipi,
			"ayrac": doc.ayrac,
			"baslangic_satiri": doc.baslangic_satiri,
		}
		if hasattr(doc, "get_mapping_dict"):
			result["kolon_esleme"] = doc.get_mapping_dict()
		if hasattr(doc, "get_reverse_mapping"):
			result["reverse_mapping"] = doc.get_reverse_mapping()
		return result
	return None


@frappe.whitelist()
def install_default_banka_formatlari():
	"""Sisteme varsayilan Turk banka formatlarini yukle."""
	from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import validate_mutabakat_setup_permission
	if not validate_mutabakat_setup_permission():
		frappe.throw(_("Varsayılan banka formatlarını yalnızca System Manager yükleyebilir."), frappe.PermissionError)
	defaults = [
		{
			"banka_adi": "Garanti BBVA",
			"dosya_tipi": "CSV",
			"ayrac": ";",
			"baslangic_satiri": 2,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "Valör Tarihi"},
				{"standart_alan": "description", "dosya_kolon_adi": "Açıklama"},
				{"standart_alan": "withdrawal", "dosya_kolon_adi": "Borç Tutarı"},
				{"standart_alan": "deposit", "dosya_kolon_adi": "Alacak Tutarı"},
				{"standart_alan": "balance", "dosya_kolon_adi": "Bakiye"},
				{"standart_alan": "reference", "dosya_kolon_adi": "Referans No"},
			],
		},
		{
			"banka_adi": "İş Bankası",
			"dosya_tipi": "CSV",
			"ayrac": ";",
			"baslangic_satiri": 2,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "İşlem Tarihi"},
				{"standart_alan": "description", "dosya_kolon_adi": "Açıklama"},
				{"standart_alan": "withdrawal", "dosya_kolon_adi": "Borç"},
				{"standart_alan": "deposit", "dosya_kolon_adi": "Alacak"},
				{"standart_alan": "balance", "dosya_kolon_adi": "Bakiye"},
				{"standart_alan": "reference", "dosya_kolon_adi": "Dekont No"},
			],
		},
		{
			"banka_adi": "Yapı Kredi",
			"dosya_tipi": "XLSX",
			"ayrac": "",
			"baslangic_satiri": 7,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "TARİH"},
				{"standart_alan": "description", "dosya_kolon_adi": "AÇIKLAMA"},
				{"standart_alan": "amount", "dosya_kolon_adi": "TUTAR"},
				{"standart_alan": "balance", "dosya_kolon_adi": "BAKİYE"},
				{"standart_alan": "reference", "dosya_kolon_adi": "REFERANS"},
			],
		},
		{
			"banka_adi": "Ziraat Bankası",
			"dosya_tipi": "CSV",
			"ayrac": ",",
			"baslangic_satiri": 2,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "Tarih"},
				{"standart_alan": "description", "dosya_kolon_adi": "İşlem Açıklaması"},
				{"standart_alan": "withdrawal", "dosya_kolon_adi": "Borç (Çıkış)"},
				{"standart_alan": "deposit", "dosya_kolon_adi": "Alacak (Giriş)"},
				{"standart_alan": "balance", "dosya_kolon_adi": "Bakiye"},
				{"standart_alan": "reference", "dosya_kolon_adi": "İşlem No"},
			],
		},
		{
			"banka_adi": "Akbank",
			"dosya_tipi": "CSV",
			"ayrac": ";",
			"baslangic_satiri": 2,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "Tarih"},
				{"standart_alan": "description", "dosya_kolon_adi": "Açıklama"},
				{"standart_alan": "amount", "dosya_kolon_adi": "Tutar"},
				{"standart_alan": "transaction_type", "dosya_kolon_adi": "İşlem Türü"},
				{"standart_alan": "balance", "dosya_kolon_adi": "Bakiye"},
				{"standart_alan": "reference", "dosya_kolon_adi": "Referans"},
			],
		},
		{
			"banka_adi": "Vakıfbank",
			"dosya_tipi": "CSV",
			"ayrac": ";",
			"baslangic_satiri": 2,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "İşlem Tarihi"},
				{"standart_alan": "description", "dosya_kolon_adi": "Açıklama"},
				{"standart_alan": "withdrawal", "dosya_kolon_adi": "Borç"},
				{"standart_alan": "deposit", "dosya_kolon_adi": "Alacak"},
				{"standart_alan": "balance", "dosya_kolon_adi": "Bakiye"},
			],
		},
		{
			"banka_adi": "Halkbank",
			"dosya_tipi": "CSV",
			"ayrac": ";",
			"baslangic_satiri": 2,
			"kolon_esleme": [
				{"standart_alan": "date", "dosya_kolon_adi": "Tarih"},
				{"standart_alan": "description", "dosya_kolon_adi": "Açıklama"},
				{"standart_alan": "withdrawal", "dosya_kolon_adi": "Giden"},
				{"standart_alan": "deposit", "dosya_kolon_adi": "Gelen"},
				{"standart_alan": "balance", "dosya_kolon_adi": "Bakiye"},
				{"standart_alan": "reference", "dosya_kolon_adi": "Referans No"},
			],
		},
	]

	count = 0
	for entry in defaults:
		if not frappe.db.exists("TR Banka Formati", entry["banka_adi"]):
			doc = frappe.get_doc({"doctype": "TR Banka Formati", **entry})
			doc.insert()
			frappe.db.commit()
			count += 1

	return count
