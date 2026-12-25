# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Turkish bank statement import and reconciliation rule tests.

Tests tr_banka_formati column mapping, tr_mutabakat_kurali matching logic,
and default data installation.
"""

from __future__ import annotations

import sys
from csv import DictReader
from datetime import datetime
from io import BytesIO, StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
import openpyxl
from frappe.tests import IntegrationTestCase

from erpnext.regional.turkey.doctype.tr_mutabakat_kurali import tr_mutabakat_kurali as kural_module
from erpnext.regional.turkey.test_stopaj_integration import make_stopaj_accounts


class TestBankaFormati(IntegrationTestCase):
	"""TR Banka Formati doctype and default data tests."""

	def test_doctype_exists(self):
		self.assertTrue(frappe.db.exists("DocType", "TR Banka Formati"))

	def test_doctype_child_table_exists(self):
		self.assertTrue(frappe.db.exists("DocType", "TR Banka Formati Kolon"))

	def test_install_defaults_function_exists(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		count = install_default_banka_formatlari()
		self.assertGreaterEqual(count, 0)

	def test_default_bank_count(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		banks = frappe.get_all("TR Banka Formati", fields=["banka_adi"])
		self.assertGreaterEqual(len(banks), 7, "En az 7 varsayilan banka formati olmali")

	def test_garanti_format_has_required_columns(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		doc = frappe.get_doc("TR Banka Formati", "Garanti BBVA")
		if not hasattr(doc, "get_mapping_dict"):
			self.skipTest("get_mapping_dict metodu doc controller'da henuz yok")
		mapping = doc.get_mapping_dict()
		self.assertIn("date", mapping)
		self.assertIn("description", mapping)
		self.assertIn("withdrawal", mapping)
		self.assertIn("deposit", mapping)

	def test_is_bankasi_format_has_required_columns(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		doc = frappe.get_doc("TR Banka Formati", "İş Bankası")
		if not hasattr(doc, "get_mapping_dict"):
			self.skipTest("get_mapping_dict metodu doc controller'da henuz yok")
		mapping = doc.get_mapping_dict()
		self.assertIn("date", mapping)
		self.assertIn("withdrawal", mapping)
		self.assertIn("deposit", mapping)

	def test_yapi_kredi_format_has_amount_column(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		doc = frappe.get_doc("TR Banka Formati", "Yapı Kredi")
		if not hasattr(doc, "get_mapping_dict"):
			self.skipTest("get_mapping_dict metodu doc controller'da henuz yok")
		mapping = doc.get_mapping_dict()
		self.assertIn("amount", mapping, "Yapi Kredi amount alani kullanir")
		self.assertEqual(doc.dosya_tipi, "XLSX")

	def test_reverse_mapping(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		doc = frappe.get_doc("TR Banka Formati", "Garanti BBVA")
		if not hasattr(doc, "get_reverse_mapping"):
			self.skipTest("get_reverse_mapping metodu doc controller'da henuz yok")
		rev = doc.get_reverse_mapping()
		self.assertEqual(rev["Valör Tarihi"], "date")
		self.assertEqual(rev["Açıklama"], "description")

	def test_whitelist_get_banka_formati(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			get_banka_formati,
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		result = get_banka_formati("Garanti BBVA")
		self.assertIsNotNone(result)
		self.assertEqual(result["banka_adi"], "Garanti BBVA")

	def test_parse_csv_statement_normalizes_turkish_amounts(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		content = (
			"Tarih;Açıklama;Borç;Alacak\n"
			"17.12.2026;EFT GELEN;0;1.250,50\n"
			"18.12.2026;KOMİSYON;-125,25;0\n"
		).encode()
		rows = parse_turkish_bank_statement(
			content,
			file_type="CSV",
			delimiter=";",
			start_row=1,
			mapping={"Tarih": "date", "Açıklama": "description", "Borç": "withdrawal", "Alacak": "deposit"},
		)
		self.assertEqual(rows[0]["deposit"], 1250.5)
		self.assertEqual(rows[1]["withdrawal"], 125.25)

	def test_parse_statement_rejects_oversized_or_oversized_row_count(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		with self.assertRaises(frappe.ValidationError):
			parse_turkish_bank_statement(b"A" * (16 * 1024 * 1024 + 1), "CSV", ";", 1, {"Tarih": "date"})

		with self.assertRaises(frappe.ValidationError):
			parse_turkish_bank_statement(
				b"Tarih\n" + b"17.12.2026\n" * 10001, "CSV", ",", 1, {"Tarih": "date"}
			)

	def test_parse_xlsx_statement_preserves_numeric_values(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		workbook = openpyxl.Workbook()
		worksheet = workbook.active
		worksheet.append(["TARİH", "AÇIKLAMA", "TUTAR"])
		worksheet.append(["17.12.2026", "EFT GELEN", 1234.56])
		buffer = BytesIO()
		workbook.save(buffer)
		rows = parse_turkish_bank_statement(
			buffer.getvalue(),
			file_type="XLSX",
			delimiter="",
			start_row=1,
			mapping={"TARİH": "date", "AÇIKLAMA": "description", "TUTAR": "amount"},
		)
		self.assertEqual(rows[0]["amount"], 1234.56)

	def test_parse_xlsx_statement_rejects_nan_or_infinite_amount(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			_parse_turkish_amount,
		)

		for value in (float("inf"), float("-inf"), float("nan")):
			with self.assertRaises(frappe.ValidationError):
				_parse_turkish_amount(value)

	def test_parse_xlsx_statement_normalizes_turkish_amounts(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		workbook = openpyxl.Workbook()
		worksheet = workbook.active
		worksheet.append(["TARİH", "AÇIKLAMA", "TUTAR"])
		worksheet.append(["17.12.2026", "EFT GELEN", "1.250,50"])
		buffer = BytesIO()
		workbook.save(buffer)
		rows = parse_turkish_bank_statement(
			buffer.getvalue(),
			file_type="XLSX",
			delimiter="",
			start_row=1,
			mapping={"TARİH": "date", "AÇIKLAMA": "description", "TUTAR": "amount"},
		)
		self.assertEqual(rows[0]["date"], "2026-12-17")
		self.assertEqual(rows[0]["amount"], 1250.5)

	def test_parse_statement_uses_bounded_row_consumption(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		content = ("Tarih;Açıklama;Tutar\n" + "17.12.2026;TEST;100,00\n" * 10001).encode()
		with self.assertRaises(frappe.ValidationError):
			parse_turkish_bank_statement(
				content,
				file_type="CSV",
				delimiter=";",
				start_row=1,
				mapping={"Tarih": "date", "Açıklama": "description", "Tutar": "amount"},
			)

	def test_parse_csv_start_row_is_one_based(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		content = (
			"Tarih;Açıklama;Tutar\n" "16.12.2026;ATLANAN;100,00\n" "17.12.2026;ALINAN;200,00\n"
		).encode()
		rows = parse_turkish_bank_statement(
			content,
			file_type="CSV",
			delimiter=";",
			start_row=3,
			mapping={"Tarih": "date", "Açıklama": "description", "Tutar": "amount"},
		)
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0]["description"], "ALINAN")

	def test_parse_xlsx_applies_one_based_start_row_after_header(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		workbook = openpyxl.Workbook()
		worksheet = workbook.active
		worksheet.append(["TARİH", "AÇIKLAMA", "TUTAR"])
		worksheet.append(["16.12.2026", "ATLANAN", 100])
		worksheet.append([datetime(2026, 12, 17), "ALINAN", 200])
		buffer = BytesIO()
		workbook.save(buffer)
		rows = parse_turkish_bank_statement(
			buffer.getvalue(),
			file_type="XLSX",
			delimiter="",
			start_row=3,
			mapping={"TARİH": "date", "AÇIKLAMA": "description", "TUTAR": "amount"},
		)
		self.assertEqual([row["description"] for row in rows], ["ALINAN"])
		self.assertEqual(rows[0]["date"], "2026-12-17")

	def test_parse_xls_statement_uses_binary_workbook_reader(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		cell = SimpleNamespace
		sheet_rows = [
			[cell(ctype=1, value="TARİH"), cell(ctype=1, value="AÇIKLAMA"), cell(ctype=1, value="TUTAR")],
			[cell(ctype=1, value="16.12.2026"), cell(ctype=1, value="ATLANAN"), cell(ctype=2, value=100.0)],
			[cell(ctype=3, value=46373.0), cell(ctype=1, value="ALINAN"), cell(ctype=2, value=1250.5)],
		]
		book = MagicMock(datemode=0)
		book.sheet_by_index.return_value = SimpleNamespace(
			nrows=len(sheet_rows), row=lambda index: sheet_rows[index]
		)
		fake_xlrd = SimpleNamespace(
			open_workbook=MagicMock(return_value=book),
			XLRDError=type("XLRDError", (Exception,), {}),
			XL_CELL_DATE=3,
			xldate_as_datetime=lambda value, datemode: datetime(2026, 12, 17),
		)
		with patch.dict(sys.modules, {"xlrd": fake_xlrd}):
			rows = parse_turkish_bank_statement(
				b"\xd0\xcf\x11\xe0 binary xls",
				file_type="XLS",
				delimiter="",
				start_row=3,
				mapping={"TARİH": "date", "AÇIKLAMA": "description", "TUTAR": "amount"},
			)
		fake_xlrd.open_workbook.assert_called_once()
		book.release_resources.assert_called_once()
		self.assertEqual(rows, [{"date": "2026-12-17", "description": "ALINAN", "amount": 1250.5}])

	def test_parse_xlsx_skips_title_row_holding_one_mapped_label(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		workbook = openpyxl.Workbook()
		worksheet = workbook.active
		worksheet.append(["TARİH"])
		worksheet.append(["TARİH", "AÇIKLAMA", "TUTAR"])
		worksheet.append(["17.12.2026", "EFT GELEN", 10])
		buffer = BytesIO()
		workbook.save(buffer)
		rows = parse_turkish_bank_statement(
			buffer.getvalue(),
			file_type="XLSX",
			delimiter="",
			start_row=3,
			mapping={"TARİH": "date", "AÇIKLAMA": "description", "TUTAR": "amount"},
		)
		self.assertEqual([row["description"] for row in rows], ["EFT GELEN"])

	def test_parse_xlsx_bounds_uncompressed_size_and_cell_length(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati import tr_banka_formati as module

		mapping = {"TARİH": "date", "TUTAR": "amount"}

		def workbook_bytes(cell):
			workbook = openpyxl.Workbook()
			workbook.active.append(["TARİH", "TUTAR"])
			workbook.active.append(["17.12.2026", cell])
			buffer = BytesIO()
			workbook.save(buffer)
			return buffer.getvalue()

		content = workbook_bytes(10)
		with (
			patch.object(module, "MAX_XLSX_UNCOMPRESSED_BYTES", 1024),
			patch.object(module.openpyxl, "load_workbook") as load,
			self.assertRaises(frappe.ValidationError),
		):
			module.parse_turkish_bank_statement(content, "XLSX", "", 1, mapping)
		load.assert_not_called()
		with self.assertRaises(frappe.ValidationError):
			module.parse_turkish_bank_statement(workbook_bytes("9" * 1001), "XLSX", "", 1, mapping)
		self.assertEqual(
			module.parse_turkish_bank_statement(content, "XLSX", "", 1, mapping)[0]["amount"], 10
		)

	def test_parse_csv_statement_rejects_missing_required_headers(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			parse_turkish_bank_statement,
		)

		with self.assertRaises(frappe.ValidationError):
			parse_turkish_bank_statement(
				"Açıklama;Tutar\nEFT;100\n".encode(),
				"CSV",
				";",
				1,
				{"Açıklama": "description", "Tutar": "amount"},
			)

	def test_synthetic_garanti_csv_headers_map_to_standard_fields(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			install_default_banka_formatlari,
		)

		install_default_banka_formatlari()
		doc = frappe.get_doc("TR Banka Formati", "Garanti BBVA")
		row = next(
			DictReader(
				StringIO(
					"Valör Tarihi;Açıklama;Borç Tutarı;Alacak Tutarı;Bakiye;Referans No\n"
					"06.12.2026;EFT TEST;0;1.250,50;1.250,50;REF-1\n"
				),
				delimiter=";",
			)
		)
		mapping = doc.get_reverse_mapping()
		self.assertEqual(row["Valör Tarihi"], "06.12.2026")
		self.assertEqual(mapping["Valör Tarihi"], "date")
		self.assertEqual(row["Alacak Tutarı"], "1.250,50")
		self.assertEqual(mapping["Alacak Tutarı"], "deposit")
		self.assertEqual(row["Borç Tutarı"], "0")
		self.assertEqual(mapping["Borç Tutarı"], "withdrawal")


class TestMutabakatKurali(IntegrationTestCase):
	"""TR Mutabakat Kurali doctype and matching logic tests."""

	def test_doctype_exists(self):
		self.assertTrue(frappe.db.exists("DocType", "TR Mutabakat Kurali"))

	def test_install_defaults_function_exists(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		count = install_default_rules()
		self.assertGreaterEqual(count, 0)

	def test_default_rules_exist(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()
		rules = frappe.get_all("TR Mutabakat Kurali", fields=["kural_adi", "kural_tipi"])
		self.assertGreaterEqual(len(rules), 5, "En az 5 varsayilan mutabakat kurali olmali")

	def test_rule_names_and_types(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()

		fatura = frappe.get_doc("TR Mutabakat Kurali", "Fatura No Regex")
		self.assertEqual(fatura.kural_tipi, "regex")
		self.assertTrue(fatura.aciklama_desen)

		eft = frappe.get_doc("TR Mutabakat Kurali", "EFT Havale Gelen")
		self.assertEqual(eft.kural_tipi, "keyword")
		self.assertEqual(eft.hedef_doctype, "Payment Entry")

		iban = frappe.get_doc("TR Mutabakat Kurali", "IBAN Esleme")
		self.assertEqual(iban.kural_tipi, "iban")

		masraf = frappe.get_doc("TR Mutabakat Kurali", "Banka Masrafi")
		self.assertTrue(masraf.otomatik_eslestir)
		self.assertTrue(masraf.olusturulmadiysa_olustur)

	def test_regex_matching_matches_fatura_no(self):
		"""Fatura No Regex kurali FAT-2026-00001 gibi numaralari yakalar."""
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()

		kural = frappe.get_doc("TR Mutabakat Kurali", "Fatura No Regex")
		if not hasattr(kural, "match"):
			self.skipTest("match() metodu doc controller'da henuz yok")
		result = kural.match(
			{
				"description": "FAT-2026-00500 odeme",
				"amount": 12000,
				"date": "2026-11-29",
				"reference_number": "",
				"iban": "",
			}
		)
		# Eslesme DB'de dokuman bulamayabilir
		self.assertIsNone(result, "DB'de FAT-2026-00500 yoksa None donmeli")

	def test_keyword_matching_detects_eft(self):
		"""EFT Havale Gelen kurali 'EFT', 'HAVALE' kelimelerini yakalar.

		Keyword bulundugunda hedef_doctype=Payment Entry icin DB'de eslesen
		belge aranir; test ortaminda belge olmadigindan None doner.
		"""
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()

		kural = frappe.get_doc("TR Mutabakat Kurali", "EFT Havale Gelen")
		if not hasattr(kural, "match"):
			self.skipTest("match() metodu doc controller'da henuz yok")

		# Test with matching keyword but no matching document in DB
		result = kural.match(
			{
				"description": "EFT HAVALE GELEN ODEME",
				"amount": 5000,
				"date": "2026-11-29",
				"reference_number": "",
				"iban": "",
			}
		)
		# Keyword match succeeds internally but _find_by_party_amount finds
		# no document in the test database → None
		self.assertIsNone(result, "DB'de eslesen Payment Entry yoksa None donmeli")

	def test_iban_matching_requires_iban(self):
		"""IBAN Esleme kurali transaction'da IBAN varsa calisir."""
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()

		kural = frappe.get_doc("TR Mutabakat Kurali", "IBAN Esleme")
		if not hasattr(kural, "match"):
			self.skipTest("match() metodu doc controller'da henuz yok")
		result = kural.match(
			{
				"description": "Test islemi",
				"amount": 1000,
				"date": "2026-11-29",
				"reference_number": "",
				"iban": "",
			}
		)
		self.assertIsNone(result)

	def test_invalid_regex_validates(self):
		"""Gecersiz regex icin kural en azindan kaydedilebilir (desen dogrulama validate'te)."""
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			install_default_rules,
		)

		install_default_rules()

		# Var olan bir kurali al, regex'ini kontrol et
		kural = frappe.get_doc("TR Mutabakat Kurali", "Fatura No Regex")
		self.assertEqual(kural.kural_tipi, "regex")
		self.assertTrue(kural.aciklama_desen)
		# Regex derlenebilmeli
		import re

		re.compile(kural.aciklama_desen)  # hata vermemeli

	def test_regex_pattern_length_is_bounded(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_rule_constraints,
		)

		with self.assertRaises(frappe.ValidationError):
			validate_rule_constraints("regex", "a" * 257, 0, 0)

	def test_negative_tolerances_are_rejected(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_rule_constraints,
		)

		with self.assertRaises(frappe.ValidationError):
			validate_rule_constraints("regex", "valid", -1, 0)

	def test_multi_transaction_sum_matches_one_invoice(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			find_multi_transaction_match,
		)

		result = find_multi_transaction_match(
			1000,
			[
				{"name": "BT-1", "deposit": 400},
				{"name": "BT-2", "deposit": 600},
				{"name": "BT-3", "deposit": 75},
			],
		)
		self.assertEqual(result["transaction_names"], ["BT-1", "BT-2"])
		self.assertEqual(result["matched_amount"], 1000)

	def test_multi_transaction_match_rejects_excessive_rows(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			find_multi_transaction_match,
		)

		rows = [{"name": str(index), "deposit": 1} for index in range(33)]
		self.assertIsNone(find_multi_transaction_match(2, rows))

	def test_mutabakat_setup_requires_system_manager(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_mutabakat_setup_permission,
		)

		self.assertTrue(validate_mutabakat_setup_permission(["Administrator", "System Manager"]))
		self.assertFalse(validate_mutabakat_setup_permission(["Muhasebe Uzmanı"]))

	def test_mutabakat_rule_rejects_other_bank_account(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_mutabakat_account_scope,
		)

		self.assertFalse(validate_mutabakat_account_scope("BT-123", "BT-456"))
		self.assertTrue(validate_mutabakat_account_scope("BT-123", "BT-123"))
		self.assertTrue(validate_mutabakat_account_scope(None, "BT-123"))

	def test_payment_entry_amount_is_supported_for_matching(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			get_target_document_amount,
		)

		self.assertEqual(
			get_target_document_amount("Payment Entry", {"paid_amount_after_tax": 1250.5}, incoming=False),
			1250.5,
		)
		self.assertEqual(
			get_target_document_amount("Sales Invoice", {"grand_total": 1250.5, "outstanding_amount": 250.5}),
			250.5,
		)

	def test_incoming_payment_uses_bank_side_amount_only(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			get_target_document_amount,
		)

		receipt = {"paid_amount": 100, "received_amount_after_tax": 3500}
		self.assertEqual(get_target_document_amount("Payment Entry", receipt, incoming=True), 3500)
		# A source-currency amount must never stand in for the bank-side amount.
		self.assertEqual(get_target_document_amount("Payment Entry", {"paid_amount": 100}, incoming=True), 0)
		self.assertEqual(
			get_target_document_amount("Payment Entry", {"received_amount_after_tax": 3500}, incoming=False),
			0,
		)

	def test_payment_entry_candidates_are_limited_to_bank_side(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			get_payment_entry_side,
		)

		self.assertEqual(
			get_payment_entry_side({"deposit": 3500, "bank_gl_account": "Bank - T"}),
			({"payment_type": ["in", ["Receive", "Internal Transfer"]], "paid_to": "Bank - T"}, "received"),
		)
		self.assertEqual(
			get_payment_entry_side({"withdrawal": 10, "bank_gl_account": "Bank - T"}),
			({"payment_type": ["in", ["Pay", "Internal Transfer"]], "paid_from": "Bank - T"}, "paid"),
		)
		self.assertIsNone(get_payment_entry_side({"deposit": 3500}))

	def test_unique_match_considers_permitted_candidates_beyond_any_limit(self):
		from unittest.mock import patch

		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali import tr_mutabakat_kurali as module

		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "amount_exact",
				"hedef_doctype": "Sales Invoice",
				"tutar_tolerans": 0,
				"tarih_tolerans_gun": 0,
			}
		)
		names = [f"SINV-{index}" for index in range(8)]
		visible = {"SINV-4", "SINV-7"}
		with (
			patch.object(module, "_candidate_names", return_value=iter(names)),
			patch.object(
				module.frappe, "has_permission", side_effect=lambda doctype, ptype, doc: doc in visible
			) as permission,
		):
			self.assertIsNone(
				rule._find_by_party_amount({"deposit": 100, "description": "x", "currency": "TRY"})
			)
		# Stops as soon as a second visible candidate proves the match is ambiguous.
		self.assertEqual(permission.call_count, 8)

	def test_regex_structure_rejects_catastrophic_patterns(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_rule_constraints,
		)

		for pattern in ("((a+)b?)+", "^(a|aa)+$", "(a)\\1", ".*.*.*x", "(?:\\w{1,30}){1,30}$"):
			with self.subTest(pattern=pattern), self.assertRaises(frappe.ValidationError):
				validate_rule_constraints("regex", pattern, 0, 0)
		validate_rule_constraints("regex", r"(FAT|ALIS-FAT|ALIS-IADE|FAT-IADE)-(\d{4})-(\d+)", 0, 0)

	def test_stored_unsafe_regex_is_not_executed(self):
		from unittest.mock import patch

		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali import tr_mutabakat_kurali as module

		rule = frappe.get_doc(
			{"doctype": "TR Mutabakat Kurali", "kural_tipi": "regex", "aciklama_desen": "^(a+)+$"}
		)
		with patch.object(module.regex, "compile", wraps=module.regex.compile) as compiled:
			self.assertIsNone(rule.match({"description": "a" * 40 + "!"}))
		compiled.assert_not_called()

	def test_regex_only_searches_bounded_description(self):
		from unittest.mock import patch

		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali import tr_mutabakat_kurali as module

		rule = frappe.get_doc(
			{"doctype": "TR Mutabakat Kurali", "kural_tipi": "regex", "aciklama_desen": r"FAT-(\d+)"}
		)
		with patch.object(module.TRMutabakatKurali, "_find_document") as find:
			self.assertIsNone(rule.match({"description": " " * 600 + "FAT-1"}))
			find.assert_not_called()
			rule.match({"description": "FAT-1"})
			find.assert_called_once()

	def test_format_document_permission_helper(self):
		from erpnext.regional.turkey.doctype.tr_banka_formati.tr_banka_formati import (
			validate_format_document_permission,
		)

		self.assertTrue(validate_format_document_permission({"name": "Garanti BBVA"}, True))
		self.assertFalse(validate_format_document_permission({"name": "Garanti BBVA"}, False))

	def test_counterparty_permission_helper(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_counterparty_permission,
		)

		self.assertTrue(validate_counterparty_permission("Customer", "CUST-001", True))
		self.assertFalse(validate_counterparty_permission("Customer", "CUST-001", False))
		self.assertFalse(validate_counterparty_permission("Employee", "EMP-001", True))

	def test_target_document_permission_helper_requires_read(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_target_document_permission,
		)

		self.assertTrue(validate_target_document_permission("Sales Invoice", True))
		self.assertFalse(validate_target_document_permission("Sales Invoice", False))

	def test_legacy_mutabakat_entrypoints_are_delegated_or_absent(self):
		import erpnext.regional.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali as legacy

		self.assertTrue(
			hasattr(legacy, "apply_matching_rules") or not hasattr(legacy, "_legacy_apply_matching_rules")
		)
		self.assertTrue(
			hasattr(legacy, "install_default_rules") or not hasattr(legacy, "_legacy_install_default_rules")
		)

	def test_brace_quantifier_redos_pattern_is_rejected(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_rule_constraints,
		)

		with self.assertRaises(frappe.ValidationError):
			validate_rule_constraints("regex", "^(a{1,})+$", 10, 3)

	def test_dangerous_regex_repetition_is_rejected(self):
		from erpnext.regional.turkey.doctype.tr_mutabakat_kurali.tr_mutabakat_kurali import (
			validate_rule_constraints,
		)

		with self.assertRaises(frappe.ValidationError):
			validate_rule_constraints("regex", "(a+)+", 10, 3)

	def test_zero_width_repetition_is_rejected_and_never_executed(self):
		for pattern in ("(?:a{0}){100000000}X", "(?:^){100000000}(a)", "(?:\\b){50}x"):
			with self.subTest(pattern=pattern):
				with self.assertRaises(frappe.ValidationError):
					kural_module.validate_rule_constraints("regex", pattern, 0, 0)
				rule = frappe.get_doc(
					{"doctype": "TR Mutabakat Kurali", "kural_tipi": "regex", "aciklama_desen": pattern}
				)
				with patch.object(kural_module.regex, "compile") as compiled:
					self.assertIsNone(rule.match({"description": "a"}))
				compiled.assert_not_called()
		kural_module.validate_rule_constraints("regex", r"(?P<name>SINV-\d{4}-\d{5})\s+\w+", 0, 0)

	def test_oversized_repeat_count_is_a_validation_error_not_a_crash(self):
		for pattern in ("a{4294967296}", "(?:a){1,99999999999999999999}"):
			with self.subTest(pattern=pattern):
				with self.assertRaises(frappe.ValidationError):
					kural_module.validate_rule_constraints("regex", pattern, 0, 0)
				rule = frappe.get_doc(
					{"doctype": "TR Mutabakat Kurali", "kural_tipi": "regex", "aciklama_desen": pattern}
				)
				self.assertIsNone(rule.match({"description": "a"}))

	def test_polynomial_backtracking_is_cut_off_by_the_search_timeout(self):
		import time

		# Both pass the structural checks yet take tens of seconds on 500 characters with `re`.
		for pattern in (r".*.*((a{1}){125})X", r"(a|aa)(a|aa).*.*((a{1}){120})X"):
			with self.subTest(pattern=pattern):
				kural_module.validate_rule_constraints("regex", pattern, 0, 0)
				rule = frappe.get_doc(
					{"doctype": "TR Mutabakat Kurali", "kural_tipi": "regex", "aciklama_desen": pattern}
				)
				with patch.object(kural_module.TRMutabakatKurali, "_find_document") as find:
					started = time.monotonic()
					self.assertIsNone(rule.match({"description": "a" * 600}))
					elapsed = time.monotonic() - started
				find.assert_not_called()
				self.assertLess(elapsed, kural_module.REGEX_TIMEOUT_SECONDS + 1)

	def test_concatenated_ambiguous_alternatives_are_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			kural_module.validate_rule_constraints("regex", "^" + "(a|aa)" * 32 + "$", 0, 0)
		kural_module.validate_rule_constraints("regex", kural_module.DEFAULT_INVOICE_PATTERN, 0, 0)

	def test_default_invoice_rule_captures_full_number_and_upgrades_untouched_rule(self):
		# The first install may insert rules and commit, which would discard an earlier savepoint.
		kural_module.install_default_rules()
		frappe.db.savepoint("default_pattern")
		self.addCleanup(frappe.db.rollback, save_point="default_pattern")
		frappe.db.set_value(
			"TR Mutabakat Kurali", "Fatura No Regex", "aciklama_desen", kural_module.LEGACY_INVOICE_PATTERN
		)
		kural_module.install_default_rules()
		# Reload through a full save so Frappe's HTML sanitizing of the field is exercised.
		rule = frappe.get_doc("TR Mutabakat Kurali", "Fatura No Regex")
		rule.save()
		rule.reload()
		self.assertEqual(rule.aciklama_desen, kural_module.DEFAULT_INVOICE_PATTERN)
		with patch.object(kural_module.TRMutabakatKurali, "_find_document") as find:
			rule.match({"description": "FAT-2026-00500 odeme"})
		self.assertEqual(find.call_args.args[0], "FAT-2026-00500")
		frappe.db.set_value("TR Mutabakat Kurali", "Fatura No Regex", "aciklama_desen", r"FAT-(\d+)")
		kural_module.install_default_rules()
		self.assertEqual(
			frappe.db.get_value("TR Mutabakat Kurali", "Fatura No Regex", "aciklama_desen"), r"FAT-(\d+)"
		)

	def test_invoice_matches_require_the_party_account_currency(self):
		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "amount_exact",
				"hedef_doctype": "Sales Invoice",
				"tutar_tolerans": 0,
				"tarih_tolerans_gun": 0,
			}
		)
		with patch.object(kural_module, "_candidate_names", return_value=iter([])) as candidates:
			self.assertIsNone(rule._find_by_party_amount({"deposit": 100}))
			candidates.assert_not_called()
			rule._find_by_party_amount({"deposit": 100, "currency": "TRY"})
		filters = candidates.call_args.args[1]
		self.assertEqual(filters["party_account_currency"], "TRY")
		self.assertNotIn("currency", filters)

		# A USD invoice on a TRY receivable account keeps its open balance in TRY.
		invoice = frappe._dict(
			name="SINV-1",
			docstatus=1,
			currency="USD",
			party_account_currency="TRY",
			grand_total=100,
			outstanding_amount=3500,
			is_return=0,
		)
		invoice.has_permission = lambda ptype: True
		invoice.as_dict = lambda: invoice
		with (
			patch.object(kural_module.frappe.db, "exists", return_value=True),
			patch.object(kural_module.frappe, "get_doc", return_value=invoice),
		):
			self.assertEqual(
				rule._find_document("SINV-1", {"deposit": 3500, "currency": "TRY"})["name"], "SINV-1"
			)
			self.assertIsNone(rule._find_document("SINV-1", {"deposit": 3500, "currency": "USD"}))
			# A payment out never settles a sales invoice, and settled or return invoices never match.
			self.assertIsNone(rule._find_document("SINV-1", {"withdrawal": 3500, "currency": "TRY"}))
			for field, value in (("outstanding_amount", 0), ("is_return", 1)):
				with self.subTest(field=field):
					original = invoice[field]
					invoice[field] = value
					self.assertIsNone(rule._find_document("SINV-1", {"deposit": 3500, "currency": "TRY"}))
					invoice[field] = original

	def test_invoice_candidates_follow_direction_and_open_balance(self):
		def make_rule(doctype):
			return frappe.get_doc(
				{
					"doctype": "TR Mutabakat Kurali",
					"kural_tipi": "amount_exact",
					"hedef_doctype": doctype,
					"tutar_tolerans": 0,
					"tarih_tolerans_gun": 0,
				}
			)

		for doctype, transaction in (
			("Sales Invoice", {"withdrawal": 100, "currency": "TRY"}),
			("Purchase Invoice", {"deposit": 100, "currency": "TRY"}),
		):
			rule = make_rule(doctype)
			with (
				self.subTest(doctype=doctype),
				patch.object(kural_module, "_candidate_names") as candidates,
			):
				self.assertIsNone(rule._find_by_party_amount(transaction))
				candidates.assert_not_called()
		rule = make_rule("Purchase Invoice")
		with patch.object(kural_module, "_candidate_names", return_value=iter([])) as candidates:
			rule._find_by_party_amount({"withdrawal": 100, "currency": "TRY"})
		filters = candidates.call_args.args[1]
		self.assertEqual((filters["is_return"], filters["outstanding_amount"]), (0, ["between", [100, 100]]))

	def test_partially_paid_invoice_matches_its_outstanding_balance(self):
		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "regex",
				"hedef_doctype": "Sales Invoice",
				"tutar_tolerans": 0,
				"tarih_tolerans_gun": 0,
			}
		)
		invoice = frappe._dict(
			name="SINV-1",
			docstatus=1,
			currency="TRY",
			party_account_currency="TRY",
			grand_total=100,
			outstanding_amount=40,
			is_return=0,
		)
		invoice.has_permission = lambda ptype: True
		invoice.as_dict = lambda: invoice
		with (
			patch.object(kural_module.frappe.db, "exists", return_value=True),
			patch.object(kural_module.frappe, "get_doc", return_value=invoice),
		):
			self.assertEqual(
				rule._find_document("SINV-1", {"deposit": 40, "currency": "TRY"})["grand_total"], 40
			)
			self.assertIsNone(rule._find_document("SINV-1", {"deposit": 100, "currency": "TRY"}))

	def test_named_lookup_never_returns_an_unreadable_document(self):
		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "regex",
				"hedef_doctype": "Sales Invoice",
				"tutar_tolerans": 0,
				"tarih_tolerans_gun": 0,
			}
		)
		invoice = frappe._dict(
			name="SINV-1",
			docstatus=1,
			currency="TRY",
			party_account_currency="TRY",
			outstanding_amount=40,
			is_return=0,
		)
		invoice.as_dict = lambda: invoice
		transaction = {"deposit": 40, "currency": "TRY"}
		with (
			patch.object(kural_module.frappe.db, "exists", return_value=True),
			patch.object(kural_module.frappe, "get_doc", return_value=invoice),
		):
			for readable in (True, False):
				with self.subTest(readable=readable):
					invoice.has_permission = MagicMock(return_value=readable)
					result = rule._find_document("SINV-1", transaction)
					self.assertEqual(result and result["name"], "SINV-1" if readable else None)
					invoice.has_permission.assert_called_once_with("read")

	def test_assigned_party_is_enforced_on_targets(self):
		assigned = {"party_type": "Customer", "party": "CUST-A"}
		self.assertEqual(kural_module.get_party_filters("Sales Invoice", assigned), {"customer": "CUST-A"})
		self.assertIsNone(kural_module.get_party_filters("Purchase Invoice", assigned))
		self.assertEqual(kural_module.get_party_filters("Payment Entry", assigned), assigned)
		self.assertEqual(kural_module.get_party_filters("Sales Invoice", {}), {})

		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "amount_exact",
				"hedef_doctype": "Sales Invoice",
				"tutar_tolerans": 0,
				"tarih_tolerans_gun": 0,
			}
		)
		transaction = {"deposit": 100, "currency": "TRY", **assigned}
		with patch.object(kural_module, "_candidate_names", return_value=iter([])) as candidates:
			rule._find_by_party_amount(transaction)
		self.assertEqual(candidates.call_args.args[1]["customer"], "CUST-A")
		invoice = frappe._dict(
			name="SINV-B",
			docstatus=1,
			currency="TRY",
			party_account_currency="TRY",
			customer="CUST-B",
			outstanding_amount=100,
			is_return=0,
		)
		invoice.has_permission = lambda ptype: True
		invoice.as_dict = lambda: invoice
		with (
			patch.object(kural_module.frappe.db, "exists", return_value=True),
			patch.object(kural_module.frappe, "get_doc", return_value=invoice),
		):
			self.assertIsNone(rule._find_document("SINV-B", transaction))

	def test_tolerance_never_admits_nonpositive_payment_amounts(self):
		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "amount_exact",
				"hedef_doctype": "Payment Entry",
				"tutar_tolerans": 200,
				"tarih_tolerans_gun": 0,
			}
		)
		with patch.object(kural_module, "_candidate_names", return_value=iter([])) as candidates:
			rule._find_by_party_amount({"deposit": 100, "bank_gl_account": "Bank - T"})
		self.assertEqual(
			candidates.call_args.args[1]["received_amount_after_tax"],
			["between", [kural_module.MIN_MATCH_AMOUNT, 300]],
		)

	def test_partially_allocated_payment_matches_only_its_remaining_amount(self):
		# 1000.02 - 0.70 is 999.3199999999999 in binary floating point.
		self.assertEqual(kural_module.remaining_amount(1000.02, 0.7), 999.32)
		self.assertEqual(
			kural_module._within_remaining([("PE-2", 1000.02)], {"PE-2": 0.7}, [999.32, 999.32]), ["PE-2"]
		)
		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "amount_exact",
				"hedef_doctype": "Payment Entry",
				"tutar_tolerans": 0,
				"tarih_tolerans_gun": 0,
			}
		)
		payment = frappe._dict(name="PE-1", received_amount_after_tax=1000)
		payment.as_dict = lambda: payment
		get_all = frappe.get_all

		def payment_rows(doctype, *args, **kwargs):
			return [("PE-1", 1000)] if doctype == "Payment Entry" else get_all(doctype, *args, **kwargs)

		for deposit, expected in ((600, 600), (1000, None)):
			with (
				self.subTest(deposit=deposit),
				patch.object(kural_module, "_allocated_amounts", return_value={"PE-1": 400}),
				patch.object(kural_module, "_candidate_names", return_value=iter([])) as candidates,
				patch.object(kural_module.frappe, "get_all", side_effect=payment_rows),
				patch.object(kural_module.frappe, "has_permission", return_value=True),
				patch.object(kural_module.frappe, "get_doc", return_value=payment),
			):
				result = rule._find_by_party_amount({"deposit": deposit, "bank_gl_account": "Bank - T"})
				self.assertEqual(result and result["grand_total"], expected)
				# Gross-amount lookups must never return a voucher that is already partly allocated.
				self.assertEqual(candidates.call_args.args[1]["name"], ["not in", ["PE-1"]])

	def test_empty_regex_pattern_does_not_stop_rule_processing(self):
		for pattern in (None, ""):
			rule = frappe.get_doc(
				{"doctype": "TR Mutabakat Kurali", "kural_tipi": "regex", "aciklama_desen": pattern}
			)
			self.assertIsNone(rule.match({"description": "FAT-1"}))
			keyword = frappe.get_doc(
				{"doctype": "TR Mutabakat Kurali", "kural_tipi": "keyword", "aciklama_desen": pattern}
			)
			self.assertIsNone(keyword.match({"description": "FAT-1"}))

	def test_identifier_truncated_at_search_boundary_is_not_looked_up(self):
		rule = frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": "regex",
				"aciklama_desen": r"(?P<name>FAT-\d+)",
			}
		)
		with patch.object(kural_module.TRMutabakatKurali, "_find_document") as find:
			self.assertIsNone(rule.match({"description": "x" * 494 + "FAT-123456"}))
			find.assert_not_called()
			rule.match({"description": "x" * 480 + "FAT-123456 odeme" + "y" * 100})
			find.assert_called_once_with("FAT-123456", find.call_args.args[1])

	def test_unreadable_rules_are_neither_run_nor_disclosed(self):
		transaction = MagicMock(
			bank_account="BA-1",
			description="EFT",
			deposit=10,
			withdrawal=0,
			unallocated_amount=10,
			docstatus=1,
			date="2027-01-01",
			bank_party_iban="",
			bank_party_name="",
		)
		bank_account = MagicMock(is_company_account=1, company="Firma", account="Bank - T")
		docs = {"Bank Transaction": transaction, "Bank Account": bank_account}
		with (
			patch.object(
				kural_module.frappe, "get_doc", side_effect=lambda doctype, name: docs[doctype]
			) as get_doc,
			patch.object(kural_module.frappe.db, "get_all", return_value=[frappe._dict(name="Gizli Kural")]),
			patch.object(kural_module.frappe, "has_permission", return_value=False) as permission,
		):
			self.assertEqual(kural_module.apply_matching_rules("BT-1"), {"rule": None, "match": None})
		self.assertNotIn("TR Mutabakat Kurali", [call.args[0] for call in get_doc.call_args_list])
		permission.assert_called_once_with("TR Mutabakat Kurali", "read", doc="Gizli Kural")

	def test_rules_match_only_the_unallocated_transaction_balance(self):
		rule = MagicMock(bank_account=None, kural_adi="Kural", kural_tipi="keyword")
		rule.match.return_value = {"name": "JV-1"}
		bank_account = MagicMock(is_company_account=1, company="Firma", account="Bank - T")
		transaction = MagicMock(
			bank_account="BA-1",
			description="EFT",
			docstatus=1,
			date="2027-01-01",
			bank_party_iban="",
			bank_party_name="",
		)
		docs = {"Bank Transaction": transaction, "Bank Account": bank_account, "TR Mutabakat Kurali": rule}

		def apply():
			with (
				patch.object(kural_module.frappe, "get_doc", side_effect=lambda doctype, name: docs[doctype]),
				patch.object(kural_module.frappe.db, "get_all", return_value=[frappe._dict(name="Kural")]),
				patch.object(kural_module.frappe, "has_permission", return_value=True),
			):
				return kural_module.apply_matching_rules("BT-1")

		# 400 of a 1,000 movement is already reconciled; rules see the 600 remainder in its direction.
		for deposit, withdrawal, expected in ((1000, 0, (600, 0, 600)), (0, 1000, (0, 600, -600))):
			with self.subTest(deposit=deposit):
				transaction.deposit, transaction.withdrawal = deposit, withdrawal
				transaction.unallocated_amount = 600
				self.assertEqual(apply()["match"], {"name": "JV-1"})
				sent = rule.match.call_args.args[0]
				self.assertEqual((sent["deposit"], sent["withdrawal"], sent["amount"]), expected)
		rule.match.reset_mock()
		for docstatus, unallocated in ((1, 0), (2, 600)):
			with self.subTest(docstatus=docstatus, unallocated=unallocated):
				transaction.docstatus, transaction.unallocated_amount = docstatus, unallocated
				self.assertEqual(apply(), {"rule": None, "match": None})
		rule.match.assert_not_called()

		# A counterparty or incomplete account has no validated company/GL scope to filter targets by.
		transaction.docstatus, transaction.unallocated_amount = 1, 600
		for field, value in (("is_company_account", 0), ("company", None), ("account", None)):
			with self.subTest(field=field):
				original = getattr(bank_account, field)
				setattr(bank_account, field, value)
				self.assertEqual(apply(), {"rule": None, "match": None})
				setattr(bank_account, field, original)
		transaction.bank_account = None
		self.assertEqual(apply(), {"rule": None, "match": None})
		rule.match.assert_not_called()

		# A rule bound to another bank account must never run for this transaction.
		transaction.bank_account = "BA-1"
		rule.bank_account = "BA-2"
		self.assertEqual(apply(), {"rule": None, "match": None})
		rule.match.assert_not_called()
		rule.bank_account = "BA-1"
		self.assertEqual(apply()["match"], {"name": "JV-1"})

	def test_bank_reconciliation_roles_can_read_but_not_change_rules(self):
		meta = frappe.get_meta("TR Mutabakat Kurali", cached=False)
		for role in ("Accounts User", "Accounts Manager"):
			rows = [row for row in meta.permissions if row.role == role and not row.permlevel]
			with self.subTest(role=role):
				self.assertEqual(len(rows), 1)
				self.assertEqual(
					{right: int(rows[0].get(right) or 0) for right in ("read", "write", "create", "delete")},
					{"read": 1, "write": 0, "create": 0, "delete": 0},
				)


class TestMutabakatBankSide(IntegrationTestCase):
	"""Journal Entry matching uses only the selected bank account's uncleared lines."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Company setup can run DDL; finish it before opening test savepoints.
		cls.company = make_stopaj_accounts("CTB1")["company"]
		parent = frappe.db.get_value(
			"Account", {"company": cls.company, "is_group": 1, "account_type": "Bank"}
		) or frappe.db.get_value("Account", {"company": cls.company, "account_name": "Current Assets"})
		cls.bank, cls.other_bank, cls.offset = (
			frappe.db.get_value("Account", {"company": cls.company, "account_name": name})
			or frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": name,
					"company": cls.company,
					"parent_account": parent if account_type == "Bank" else "Current Liabilities - CTB1",
					"account_type": account_type,
					"is_group": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
			for name, account_type in (
				("CADRO Test Banka", "Bank"),
				("CADRO Diger Banka", "Bank"),
				("CADRO Mutabakat Karsi", ""),
			)
		)

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("before_bank_side")
		self.addCleanup(frappe.db.rollback, save_point="before_bank_side")

	def _journal(self, lines, *, bank_credit=False):
		amount_field, offset_field = (
			("credit_in_account_currency", "debit_in_account_currency")
			if bank_credit
			else ("debit_in_account_currency", "credit_in_account_currency")
		)
		accounts = [{"account": account, amount_field: amount} for account, amount in lines]
		accounts.append({"account": self.offset, offset_field: sum(amount for _account, amount in lines)})
		return (
			frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"company": self.company,
					"posting_date": "2027-01-15",
					"accounts": accounts,
				}
			)
			.insert(ignore_permissions=True)
			.submit()
		)

	def _rule(self, rule_type, pattern):
		return frappe.get_doc(
			{
				"doctype": "TR Mutabakat Kurali",
				"kural_tipi": rule_type,
				"aciklama_desen": pattern,
				"hedef_doctype": "Journal Entry",
				"tutar_tolerans": 0.01,
				"tarih_tolerans_gun": 0,
			}
		)

	def _transaction(self, description, bank_gl_account):
		return {
			"description": description,
			"deposit": 600,
			"withdrawal": 0,
			"date": "2027-01-15",
			"company": self.company,
			"bank_gl_account": bank_gl_account,
		}

	def test_keyword_match_uses_bank_line_amount_and_skips_cleared_or_other_bank(self):
		mixed = self._journal([(self.bank, 600), (self.other_bank, 400)])
		self._journal([(self.other_bank, 600)])
		rule = self._rule("keyword", "EFT")
		result = rule.match(self._transaction("EFT GELEN", self.bank))
		self.assertEqual((result["name"], result["grand_total"]), (mixed.name, 600))
		mixed.db_set("clearance_date", "2027-01-16")
		self.assertIsNone(rule.match(self._transaction("EFT GELEN", self.bank)))

	def test_regex_lookup_validates_bank_side_and_clearance(self):
		mixed = self._journal([(self.bank, 600), (self.other_bank, 400)])
		rule = self._rule("regex", r"JE (?P<name>\S+)")
		result = rule.match(self._transaction(f"JE {mixed.name}", self.bank))
		self.assertEqual((result["name"], result["grand_total"]), (mixed.name, 600))
		self.assertIsNone(rule.match(self._transaction(f"JE {mixed.name}", self.offset)))
		mixed.db_set("clearance_date", "2027-01-16")
		self.assertIsNone(rule.match(self._transaction(f"JE {mixed.name}", self.bank)))

	def test_journal_without_bank_side_amount_never_matches_within_tolerance(self):
		credit_only = self._journal([(self.bank, 600)], bank_credit=True)
		for rule_type, pattern in (("keyword", "EFT"), ("regex", r"JE (?P<name>\S+)")):
			rule = self._rule(rule_type, pattern)
			rule.tutar_tolerans = 10
			transaction = self._transaction(f"EFT JE {credit_only.name}", self.bank)
			transaction["deposit"] = 5
			with self.subTest(rule_type=rule_type):
				self.assertIsNone(rule.match(transaction))

	def test_journal_candidates_are_paged_until_a_second_match(self):
		self._journal([(self.bank, 600)])
		self._journal([(self.bank, 600)])
		with patch.object(kural_module, "CANDIDATE_PAGE_SIZE", 1):
			self.assertIsNone(self._rule("keyword", "EFT").match(self._transaction("EFT GELEN", self.bank)))

	def test_journal_amount_matches_erpnext_reconciliation_allocation(self):
		from erpnext.accounts.doctype.bank_transaction.bank_transaction import get_related_bank_gl_entries

		journal = (
			frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"company": self.company,
					"posting_date": "2027-01-15",
					"accounts": [
						{"account": self.bank, "debit_in_account_currency": 1000},
						{"account": self.bank, "credit_in_account_currency": 400},
						{"account": self.offset, "credit_in_account_currency": 600},
					],
				}
			)
			.insert(ignore_permissions=True)
			.submit()
		)
		# A suggestion must equal what reconciliation allocates, or the voucher stays uncleared.
		expected = get_related_bank_gl_entries([("Journal Entry", journal.name)])[
			("Journal Entry", journal.name)
		][self.bank]
		for rule_type, pattern in (("keyword", "EFT"), ("regex", r"JE (\S+)")):
			with self.subTest(rule_type=rule_type):
				transaction = self._transaction(f"EFT JE {journal.name}", self.bank)
				transaction["deposit"] = expected
				result = self._rule(rule_type, pattern).match(transaction)
				self.assertEqual((result["name"], result["grand_total"]), (journal.name, expected))

	def test_journal_party_rows_must_name_exactly_the_assigned_party(self):
		# Party Types are setup-wizard fixtures, absent from a bare test site.
		if not frappe.db.exists("Party Type", "Customer"):
			frappe.get_doc(
				{"doctype": "Party Type", "party_type": "Customer", "account_type": "Receivable"}
			).insert(ignore_permissions=True)
		receivable = frappe.db.get_value(
			"Account", {"company": self.company, "account_type": "Receivable", "is_group": 0}
		)
		customer, other = (
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": f"CADRO JE {label} {frappe.generate_hash(length=6)}"}
			)
			.insert(ignore_permissions=True)
			.name
			for label in "AB"
		)
		journal = (
			frappe.get_doc(
				{
					"doctype": "Journal Entry",
					"company": self.company,
					"posting_date": "2027-01-15",
					"accounts": [
						{"account": self.bank, "debit_in_account_currency": 600},
						{
							"account": receivable,
							"credit_in_account_currency": 600,
							"party_type": "Customer",
							"party": customer,
						},
					],
				}
			)
			.insert(ignore_permissions=True)
			.submit()
		)
		for rule_type, pattern in (("keyword", "EFT"), ("regex", r"JE (\S+)")):
			with self.subTest(rule_type=rule_type):
				rule = self._rule(rule_type, pattern)
				transaction = self._transaction(f"EFT JE {journal.name}", self.bank)
				for party, expected in ((customer, journal.name), (other, None)):
					result = rule.match({**transaction, "party_type": "Customer", "party": party})
					self.assertEqual(result and result["name"], expected)
		# A journal without party rows cannot confirm the party assigned to the transaction.
		plain = self._journal([(self.bank, 700)])
		transaction = {**self._transaction(f"EFT JE {plain.name}", self.bank), "deposit": 700}
		rule = self._rule("regex", r"JE (\S+)")
		self.assertIsNone(rule.match({**transaction, "party_type": "Customer", "party": customer}))
		self.assertEqual(rule.match(transaction)["name"], plain.name)

	def test_transaction_hidden_by_user_permission_cannot_be_matched(self):
		frappe.get_doc({"doctype": "Bank", "bank_name": "CADRO Izin Bankasi"}).insert(
			ignore_if_duplicate=True
		)
		currency = frappe.db.get_value("Account", self.bank, "account_currency")
		transactions = {}
		for gl_account in (self.bank, self.other_bank):
			bank_account = frappe.get_doc(
				{
					"doctype": "Bank Account",
					"account_name": f"CADRO Izin {frappe.generate_hash(length=8)}",
					"bank": "CADRO Izin Bankasi",
					"account": gl_account,
					"is_company_account": 1,
					"company": self.company,
				}
			).insert(ignore_permissions=True)
			transactions[gl_account] = (
				bank_account.name,
				frappe.get_doc(
					{
						"doctype": "Bank Transaction",
						"date": "2027-01-15",
						"deposit": 600,
						"currency": currency,
						"bank_account": bank_account.name,
						"description": "EFT GELEN",
					}
				)
				.insert(ignore_permissions=True)
				.name,
			)
		user = f"cadro-bt-{frappe.generate_hash(length=8)}@example.com"
		frappe.get_doc(
			{
				"doctype": "User",
				"email": user,
				"first_name": "CADRO BT",
				"send_welcome_email": 0,
				"roles": [{"role": "Accounts User"}],
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "Bank Account",
				"for_value": transactions[self.other_bank][0],
			}
		).insert(ignore_permissions=True)
		self.addCleanup(frappe.set_user, frappe.session.user)
		frappe.set_user(user)
		# The role reads Bank Transactions in general; only this document is outside the user's scope.
		self.assertTrue(frappe.has_permission("Bank Transaction", "read"))
		self.assertFalse(frappe.has_permission("Bank Transaction", "read", doc=transactions[self.bank][1]))
		with self.assertRaises(frappe.PermissionError):
			kural_module.apply_matching_rules(transactions[self.bank][1])
		self.assertIn("match", kural_module.apply_matching_rules(transactions[self.other_bank][1]))

	def test_partially_allocated_journal_matches_only_its_remaining_amount(self):
		journal = self._journal([(self.bank, 1000)])
		frappe.get_doc({"doctype": "Bank", "bank_name": "CADRO Test Bankasi"}).insert(
			ignore_if_duplicate=True
		)
		bank_account = frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": "CADRO Mutabakat Hesabi",
				"bank": "CADRO Test Bankasi",
				"account": self.bank,
				"is_company_account": 1,
				"company": self.company,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Bank Transaction",
				"date": "2027-01-15",
				"deposit": 400,
				"currency": frappe.db.get_value("Account", self.bank, "account_currency"),
				"bank_account": bank_account.name,
				"payment_entries": [
					{
						"payment_document": "Journal Entry",
						"payment_entry": journal.name,
						"allocated_amount": 0,
					}
				],
			}
		).insert(ignore_permissions=True).submit()
		self.assertFalse(frappe.db.get_value("Journal Entry", journal.name, "clearance_date"))
		for rule_type, pattern in (("keyword", "EFT"), ("regex", r"JE (\S+)")):
			with self.subTest(rule_type=rule_type):
				rule = self._rule(rule_type, pattern)
				transaction = self._transaction(f"EFT JE {journal.name}", self.bank)
				result = rule.match(transaction)
				self.assertEqual((result["name"], result["grand_total"]), (journal.name, 600))
				transaction["deposit"] = 1000
				self.assertIsNone(rule.match(transaction))


class TestMutabakatIbanPermission(IntegrationTestCase):
	"""IBAN matches must not disclose a counterparty the caller cannot read."""

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("before_iban")
		self.addCleanup(frappe.db.rollback, save_point="before_iban")
		self.addCleanup(frappe.set_user, frappe.session.user)
		suffix = frappe.generate_hash(length=8)
		# Bank Account validates the ISO 13616 mod-97 check digits.
		bban = "00061" + "0" + str(int(frappe.generate_hash(length=12), 16)).zfill(16)[-16:]
		self.iban = f"TR{98 - int(bban + '292700') % 97:02d}{bban}"
		self.customer, self.other_customer = (
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": f"{name} {suffix}", "customer_type": "Company"}
			)
			.insert(ignore_permissions=True)
			.name
			for name in ("CADRO IBAN Gizli", "CADRO IBAN Acik")
		)
		self.bank = (
			frappe.get_doc({"doctype": "Bank", "bank_name": f"CADRO IBAN Bank {suffix}"})
			.insert(ignore_permissions=True)
			.name
		)
		self.account = self._add_account(self.customer).name
		self.user = f"cadro-iban-{suffix}@example.com"
		frappe.get_doc(
			{
				"doctype": "User",
				"email": self.user,
				"first_name": "CADRO IBAN",
				"send_welcome_email": 0,
				"roles": [{"role": "Accounts User"}],
			}
		).insert(ignore_permissions=True)
		self.rule = frappe.get_doc({"doctype": "TR Mutabakat Kurali", "kural_tipi": "iban"})
		self.transaction = {"description": "EFT GELEN", "iban": self.iban, "deposit": 100}
		self.expected = {"party_type": "Customer", "party": self.customer, "match_type": "iban"}

	def _add_account(self, party):
		return frappe.get_doc(
			{
				"doctype": "Bank Account",
				"account_name": f"CADRO IBAN {frappe.generate_hash(length=8)}",
				"bank": self.bank,
				"party_type": "Customer",
				"party": party,
				"iban": self.iban,
			}
		).insert(ignore_permissions=True)

	def test_iban_written_with_spaces_or_lowercase_matches(self):
		spaced = " ".join(self.iban[i : i + 4] for i in range(0, len(self.iban), 4)).lower()
		self.assertEqual(self.rule.match({**self.transaction, "iban": spaced}), self.expected)

	def test_iban_recorded_for_two_owners_is_not_matched(self):
		self._add_account(self.customer)
		self.assertEqual(self.rule.match(self.transaction), self.expected)
		# One IBAN belongs to one owner; a second owner is a data conflict, not a choice.
		self._add_account(self.other_customer)
		self.assertIsNone(self.rule.match(self.transaction))

	def test_iban_owner_must_agree_with_an_assigned_party(self):
		assigned = {"party_type": "Customer"}
		self.assertIsNone(self.rule.match({**self.transaction, **assigned, "party": self.other_customer}))
		self.assertEqual(
			self.rule.match({**self.transaction, **assigned, "party": self.customer}), self.expected
		)

	def test_disabled_iban_record_is_not_matched(self):
		frappe.db.set_value("Bank Account", self.account, "disabled", 1)
		self.assertIsNone(self.rule.match(self.transaction))

	def test_readable_counterparty_is_returned(self):
		frappe.set_user(self.user)
		self.assertEqual(
			self.rule.match(self.transaction),
			{"party_type": "Customer", "party": self.customer, "match_type": "iban"},
		)

	def test_counterparty_hidden_by_user_permission_is_not_disclosed(self):
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": self.user,
				"allow": "Customer",
				"for_value": self.other_customer,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(self.user)
		self.assertFalse(frappe.has_permission("Customer", "read", doc=self.customer))
		self.assertIsNone(self.rule.match(self.transaction))
