# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Gumruk Beyani Doctype - Gumruk ve dis ticaret evrak takibi."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from erpnext.regional.turkey.gumruk_maliyet import calculate_allocated_costs


def validate_gumruk_document_links(islem_tipi, purchase_invoice, sales_invoice):
	if islem_tipi == "Ithalat" and not purchase_invoice:
		frappe.throw(_("İthalat işleminde alış faturası bağlantısı zorunludur."), frappe.ValidationError)
	if islem_tipi == "Ihracat" and not sales_invoice:
		frappe.throw(_("İhracat işleminde satış faturası bağlantısı zorunludur."), frappe.ValidationError)


class TRGumrukBeyani(Document):
	"""Gumruk beyannamesi kaydi."""

	def validate(self):
		validate_gumruk_document_links(self.islem_tipi, self.purchase_invoice, self.sales_invoice)
		self._hesapla_kalemler()
		self._hesapla_toplam()

	def _hesapla_kalemler(self):
		if not self.kalemler:
			return
		for item in self.kalemler:
			if flt(item.miktar) < 0 or flt(item.birim_fiyat) < 0 or flt(item.agirlik) < 0:
				frappe.throw(
					_("Gümrük kalemlerinde miktar, birim fiyat ve ağırlık negatif olamaz."),
					frappe.ValidationError,
				)
			item.mal_bedeli = flt(flt(item.miktar or 1) * flt(item.birim_fiyat), 2)
		allocated = calculate_allocated_costs(
			[
				{
					"mal_bedeli": item.mal_bedeli,
					"miktar": item.miktar,
					"agirlik": item.agirlik,
				}
				for item in self.kalemler
			],
			self.navlun,
			self.sigorta,
			self.ardiye,
			self.diger_masraflar,
			self.maliyet_dagitim_yontemi or "Esit",
		)
		for item, values in zip(self.kalemler, allocated, strict=True):
			for fieldname in (
				"mal_bedeli",
				"navlun_payi",
				"sigorta_payi",
				"ardiye_payi",
				"diger_masraflar_payi",
				"toplam_maliyet",
			):
				setattr(item, fieldname, values[fieldname])
		self.mal_bedeli = flt(sum(item.mal_bedeli for item in self.kalemler), 2)

	def _hesapla_toplam(self):
		"""CIF maliyet ve genel toplam hesapla."""
		cif = (
			flt(self.mal_bedeli)
			+ flt(self.navlun)
			+ flt(self.sigorta)
			+ flt(self.ardiye)
			+ flt(self.diger_masraflar)
		)
		self.toplam_maliyet = flt(cif, 2)
		self.genel_toplam = flt(cif + flt(self.kdv_tutari), 2)
