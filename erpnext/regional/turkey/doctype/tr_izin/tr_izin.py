# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Izin Doctype - Personel izin takibi.

4857 sayili Is Kanunu'na gore yillik izin hak edis:
- 1-5 yil: 14 gun
- 5-15 yil: 20 gun
- 15+ yil: 26 gun
- 18 yas alti / 50 yas ustu: en az 20 gun
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, add_years, date_diff, flt, getdate, today


class TRIzin(Document):
	"""Personel izin kaydi."""

	def validate(self):
		self._hesapla_gun_sayisi()
		self._hak_edilen_hesapla()
		self._tarih_kontrol()
		self._izin_kontrol()

	def _hesapla_gun_sayisi(self):
		"""Baslangic ve bitis tarihinden izin gun sayisini hesapla."""
		bas = getdate(self.baslangic_tarihi)
		bit = getdate(self.bitis_tarihi)
		self.izin_gun_sayisi = date_diff(bit, bas) + 1

	def _tarih_kontrol(self):
		if getdate(self.baslangic_tarihi) > getdate(self.bitis_tarihi):
			frappe.throw(_("Başlangıç tarihi bitiş tarihinden sonra olamaz."))
		if getdate(self.baslangic_tarihi) < getdate(today()):
			frappe.throw(_("Geçmiş tarihli izin kaydı oluşturamazsınız."))

	def _hak_edilen_hesapla(self):
		"""Personelin yillik izin hak edisini hesapla."""
		if not self.personel or self.izin_tipi != "Yillik Izin":
			return

		personel = frappe.get_doc("TR Personel", self.personel)
		if not personel.ise_giris_tarihi:
			self.hak_edilen_izin = 0
			self._calculate_used_remaining()
			return

		ise_giris = getdate(personel.ise_giris_tarihi)
		bugun = getdate(self.baslangic_tarihi)
		calisma_yili = int((bugun - ise_giris).days / 365)

		# 4857 sayili Is Kanunu hak edis
		if calisma_yili < 1:
			self.hak_edilen_izin = 0
		elif calisma_yili <= 5:
			self.hak_edilen_izin = 14
		elif calisma_yili <= 15:
			self.hak_edilen_izin = 20
		else:
			self.hak_edilen_izin = 26

		# Yas kontrolu
		if personel.dogum_tarihi:
			dogum = getdate(personel.dogum_tarihi)
			yas = int((bugun - dogum).days / 365)
			if yas < 18 or yas >= 50:
				self.hak_edilen_izin = max(self.hak_edilen_izin, 20)

		self._calculate_used_remaining()

	def _calculate_used_remaining(self):
		"""Yil icinde kullanilan ve kalan izinleri hesapla."""
		if not self.personel:
			return
		yil_basi = str(self.baslangic_tarihi)[:4] + "-01-01"
		yil_sonu = str(self.baslangic_tarihi)[:4] + "-12-31"

		kullanilan = (
			frappe.db.sql(
				"""
			SELECT COALESCE(SUM(izin_gun_sayisi), 0)
			FROM `tabTR Izin`
			WHERE personel = %s
				AND izin_tipi = 'Yillik Izin'
				AND durum IN ('Onaylandı', 'Kullanıldı')
				AND baslangic_tarihi BETWEEN %s AND %s
				AND name != %s
				AND docstatus < 2
			""",
				(self.personel, yil_basi, yil_sonu, self.name or ""),
			)[0][0]
			or 0
		)

		self.kullanilan_izin = int(kullanilan)
		self.kalan_izin = max(self.hak_edilen_izin - self.kullanilan_izin, 0)

	def _izin_kontrol(self):
		"""Yeterli izin hakki var mi?"""
		if self.izin_tipi == "Yillik Izin" and self.kalan_izin <= 0:
			frappe.throw(
				_("Bu personelin kalan yıllık izni yok. Hak edilen: {0}, Kullanılan: {1}").format(
					self.hak_edilen_izin, self.kullanilan_izin
				)
			)
		if self.izin_tipi == "Yillik Izin" and self.izin_gun_sayisi > self.kalan_izin:
			frappe.throw(
				_("Talep edilen izin ({0} gün), kalan izinden ({1} gün) fazla.").format(
					self.izin_gun_sayisi, self.kalan_izin
				)
			)


@frappe.whitelist()
def get_personel_izin_ozeti(personel: str) -> dict:
	"""Personelin izin ozetini dondur."""
	if not frappe.has_permission("TR Personel", "read", doc=personel):
		frappe.throw(_("Bu personelin izin özetini okumaya yetkiniz yok."), frappe.PermissionError)
	yil_basi = str(today())[:4] + "-01-01"
	yil_sonu = str(today())[:4] + "-12-31"

	# Yillik izin kullanim
	yillik = (
		frappe.db.sql(
			"""
		SELECT COALESCE(SUM(izin_gun_sayisi), 0)
		FROM `tabTR Izin`
		WHERE personel = %s
			AND izin_tipi = 'Yillik Izin'
			AND durum IN ('Onaylandı', 'Kullanıldı')
			AND baslangic_tarihi BETWEEN %s AND %s
			AND docstatus < 2
		""",
			(personel, yil_basi, yil_sonu),
		)[0][0]
		or 0
	)

	# Diger izinler
	diger = frappe.db.sql(
		"""
		SELECT izin_tipi,
			COALESCE(SUM(
				DATEDIFF(
					LEAST(bitis_tarihi, %s),
					GREATEST(baslangic_tarihi, %s)
				) + 1
			), 0) as gun
		FROM `tabTR Izin`
		WHERE personel = %s
			AND izin_tipi != 'Yillik Izin'
			AND durum IN ('Onaylandı', 'Kullanıldı')
			AND baslangic_tarihi <= %s
			AND bitis_tarihi >= %s
			AND docstatus < 2
		GROUP BY izin_tipi
		""",
		(yil_sonu, yil_basi, personel, yil_sonu, yil_basi),
		as_dict=True,
	)

	return {
		"yillik_kullanilan": int(yillik),
		"diger_izinler": [{"tip": d.izin_tipi, "gun": int(d.gun)} for d in diger],
	}


def get_approved_leave_days(personel: str, period_start: str, period_end: str) -> int:
	"""Return approved leave days intersecting a payroll period."""
	rows = frappe.db.sql(
		"""
		SELECT baslangic_tarihi, bitis_tarihi
		FROM `tabTR Izin`
		WHERE personel = %s
			AND durum IN ('Onaylandı', 'Kullanıldı')
			AND docstatus < 2
			AND baslangic_tarihi <= %s
			AND bitis_tarihi >= %s
		""",
		(personel, period_end, period_start),
		as_dict=True,
	)
	return _count_unique_leave_days(rows, period_start, period_end)


def get_approved_unpaid_leave_days(personel: str, period_start: str, period_end: str) -> int:
	"""Return approved unpaid leave days intersecting a payroll period."""
	rows = frappe.db.sql(
		"""
		SELECT baslangic_tarihi, bitis_tarihi
		FROM `tabTR Izin`
		WHERE personel = %s
			AND izin_tipi = 'Ucretsiz Izin'
			AND durum IN ('Onaylandı', 'Kullanıldı')
			AND docstatus < 2
			AND baslangic_tarihi <= %s
			AND bitis_tarihi >= %s
		""",
		(personel, period_end, period_start),
		as_dict=True,
	)
	return _count_unique_leave_days(rows, period_start, period_end)


def _count_unique_leave_days(rows, period_start: str, period_end: str) -> int:
	"""Count distinct leave dates intersecting the period, so overlapping records are not double counted."""
	start = getdate(period_start)
	end = getdate(period_end)
	days = set()
	for row in rows:
		row_start = max(getdate(row.baslangic_tarihi), start)
		row_end = min(getdate(row.bitis_tarihi), end)
		for offset in range(date_diff(row_end, row_start) + 1):
			days.add(add_days(row_start, offset))
	return len(days)
