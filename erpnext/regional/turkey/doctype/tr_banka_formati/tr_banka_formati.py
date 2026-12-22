# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Turk Banka Formati Doctype.

Turk bankalarinin hesap hareketi (CSV/XLSX) format tanimlarini saklar.
Banka ekstresi iceri aktarirken otomatik kolon esleme icin kullanilir.
"""

from __future__ import annotations

import csv
import io
import math
import zipfile
from datetime import date, datetime

import frappe
import openpyxl
from frappe import _
from frappe.model.document import Document

MAX_STATEMENT_BYTES = 16 * 1024 * 1024
MAX_STATEMENT_ROWS = 10000
MAX_STATEMENT_COLUMNS = 64
MAX_CELL_CHARS = 1000
# Compressed size alone does not bound what openpyxl inflates (worksheets, shared strings).
MAX_XLSX_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_XLSX_MEMBERS = 256


def _validate_xlsx_archive(content: bytes) -> None:
	try:
		archive = zipfile.ZipFile(io.BytesIO(content))
	except zipfile.BadZipFile:
		frappe.throw(_("Geçersiz XLSX banka ekstresi."), frappe.ValidationError)
	with archive:
		members = archive.infolist()
		# zipfile never inflates a member beyond its declared size, so declared sizes are a hard bound.
		if (
			len(members) > MAX_XLSX_MEMBERS
			or sum(member.file_size for member in members) > MAX_XLSX_UNCOMPRESSED_BYTES
		):
			frappe.throw(_("XLSX banka ekstresi açılmış boyut sınırını aşıyor."), frappe.ValidationError)


def _bounded_row(row) -> list[object]:
	cells = list(row[:MAX_STATEMENT_COLUMNS])
	if any(isinstance(value, str) and len(value) > MAX_CELL_CHARS for value in cells):
		frappe.throw(
			_("Banka ekstresi hücresi {0} karakter sınırını aşıyor.").format(MAX_CELL_CHARS),
			frappe.ValidationError,
		)
	return cells


def validate_format_document_permission(document, has_read_permission: bool) -> bool:
	"""Ensure a format result is visible only to a permitted document reader."""
	return bool(document and has_read_permission)


def _parse_turkish_amount(value: object) -> float:
	if isinstance(value, int | float):
		amount = float(value)
		if not math.isfinite(amount):
			frappe.throw(_("Geçersiz banka tutarı: sonlu sayı beklenir."), frappe.ValidationError)
		return amount
	text = str(value or "").strip()
	if not text:
		return 0.0
	negative = text.startswith("-") or text.startswith("(")
	text = text.strip("()-+").replace(" ", "")
	text = text.replace(".", "").replace(",", ".")
	try:
		amount = float(text)
	except (TypeError, ValueError):
		frappe.throw(_("Geçersiz banka tutarı: {0}").format(str(value)), frappe.ValidationError)
	if not math.isfinite(amount):
		frappe.throw(_("Geçersiz banka tutarı: sonlu sayı beklenir."), frappe.ValidationError)
	return -amount if negative else amount


def _parse_turkish_date(value: object) -> str:
	if isinstance(value, datetime):
		return value.date().isoformat()
	if isinstance(value, date):
		return value.isoformat()
	text = str(value or "").strip()
	for date_format in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d"):
		try:
			return datetime.strptime(text, date_format).date().isoformat()
		except ValueError:
			continue
	frappe.throw(_("Geçersiz banka tarihi: {0}").format(text), frappe.ValidationError)


def _read_xls_rows(content: bytes) -> list[list[object]]:
	"""Read the first sheet of a binary (BIFF) workbook; openpyxl only reads XLSX."""
	import xlrd

	try:
		book = xlrd.open_workbook(file_contents=content, on_demand=True)
	except xlrd.XLRDError as error:
		frappe.throw(_("Geçersiz XLS banka ekstresi: {0}").format(str(error)), frappe.ValidationError)
	try:
		sheet = book.sheet_by_index(0)
		if sheet.nrows > MAX_STATEMENT_ROWS:
			frappe.throw(_("Banka ekstresi 10.000 satır sınırını aşıyor."), frappe.ValidationError)
		return [
			_bounded_row(
				[
					xlrd.xldate_as_datetime(cell.value, book.datemode)
					if cell.ctype == xlrd.XL_CELL_DATE
					else cell.value
					for cell in sheet.row(index)[:MAX_STATEMENT_COLUMNS]
				]
			)
			for index in range(sheet.nrows)
		]
	finally:
		book.release_resources()


def parse_turkish_bank_statement(
	content: bytes, file_type: str, delimiter: str, start_row: int, mapping: dict[str, str]
) -> list[dict]:
	"""Parse bounded CSV/XLSX statement content into standard bank transaction fields."""
	if not content or len(content) > MAX_STATEMENT_BYTES:
		frappe.throw(_("Banka ekstresi boş veya 16 MB sınırını aşıyor."), frappe.ValidationError)
	if not mapping:
		frappe.throw(_("Banka kolon eşlemesi bulunamadı."), frappe.ValidationError)
	required = {"date"}
	if "amount" not in mapping.values() and not {"deposit", "withdrawal"}.issubset(set(mapping.values())):
		frappe.throw(
			_("Ekstrede amount veya deposit+withdrawal eşleşmesi bulunmalıdır."), frappe.ValidationError
		)
	if not required.issubset(set(mapping.values())):
		frappe.throw(_("Ekstrede date eşleşmesi bulunmalıdır."), frappe.ValidationError)

	rows: list[list[object]] = []
	workbook = None
	if file_type.upper() == "CSV":
		text = content.decode("utf-8-sig", errors="strict")
		reader = csv.reader(io.StringIO(text), delimiter=delimiter or ",")
		for row_number, row in enumerate(reader):
			if row_number >= MAX_STATEMENT_ROWS:
				frappe.throw(_("Banka ekstresi 10.000 satır sınırını aşıyor."), frappe.ValidationError)
			rows.append(_bounded_row(row))
	elif file_type.upper() == "XLSX":
		_validate_xlsx_archive(content)
		try:
			workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
			worksheet = workbook.active
			for row_number, row in enumerate(
				worksheet.iter_rows(values_only=True, max_col=MAX_STATEMENT_COLUMNS)
			):
				if row_number >= MAX_STATEMENT_ROWS:
					frappe.throw(_("Banka ekstresi 10.000 satır sınırını aşıyor."), frappe.ValidationError)
				rows.append(_bounded_row(row))
		finally:
			if workbook:
				workbook.close()
	elif file_type.upper() == "XLS":
		rows = _read_xls_rows(content)
	else:
		frappe.throw(_("Desteklenmeyen banka ekstresi türü: {0}").format(file_type), frappe.ValidationError)

	if len(rows) > MAX_STATEMENT_ROWS:
		frappe.throw(_("Banka ekstresi 10.000 satır sınırını aşıyor."), frappe.ValidationError)
	if len(rows) < 2:
		frappe.throw(_("Banka ekstresinde veri satırı bulunamadı."), frappe.ValidationError)

	header_index = 0
	if file_type.upper() in ("XLSX", "XLS"):
		search_limit = min(len(rows), max(start_row, 1))
		for index in range(search_limit):
			header_row = [str(value).strip() if value is not None else "" for value in rows[index]]
			if set(mapping).issubset(header_row):
				header_index = index
				break
	headers = [str(value).strip() if value is not None else "" for value in rows[header_index]]
	missing_headers = [source for source in mapping if source not in headers]
	if missing_headers:
		frappe.throw(
			_("Eksik banka kolonları: {0}").format(", ".join(missing_headers)), frappe.ValidationError
		)

	data_start = max(start_row - 1, 1)
	if file_type.upper() in ("XLSX", "XLS"):
		data_start = max(header_index + 1, data_start)
	parsed: list[dict] = []
	for row in rows[data_start:]:
		if not row or all(value is None or str(value).strip() == "" for value in row):
			continue
		record: dict = {}
		for column_index, header in enumerate(headers):
			standard = mapping.get(header)
			if not standard:
				continue
			value = row[column_index] if column_index < len(row) else None
			if standard == "date":
				record[standard] = _parse_turkish_date(value)
			elif standard in ("amount", "balance"):
				record[standard] = _parse_turkish_amount(value)
			elif standard == "deposit":
				record[standard] = abs(_parse_turkish_amount(value))
			elif standard == "withdrawal":
				record[standard] = abs(_parse_turkish_amount(value))
			else:
				record[standard] = str(value).strip() if value is not None else ""
		parsed.append(record)
	return parsed


class TRBankaFormati(Document):
	"""Banka format tanimi."""

	def validate(self):
		"""Kolon eslemelerini dogrula."""
		if not self.kolon_esleme:
			frappe.throw(_("En az bir kolon eşlemesi tanımlanmalıdır."))

		mapped_fields = {row.standart_alan for row in self.kolon_esleme}

		# amount veya deposit+withdrawal kombinasyonu olmali
		has_amount = "amount" in mapped_fields
		has_combined = "deposit" in mapped_fields and "withdrawal" in mapped_fields

		if not has_amount and not has_combined:
			frappe.throw(_("'amount' alanı veya 'deposit'+'withdrawal' alanları eşlenmelidir."))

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
		if not validate_format_document_permission(doc, doc.has_permission("read")):
			frappe.throw(_("Bu banka formatını görüntüleme yetkiniz yok."), frappe.PermissionError)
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
	from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
		validate_mutabakat_setup_permission,
	)

	if not validate_mutabakat_setup_permission():
		frappe.throw(
			_("Varsayılan banka formatlarını yalnızca System Manager yükleyebilir."), frappe.PermissionError
		)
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
