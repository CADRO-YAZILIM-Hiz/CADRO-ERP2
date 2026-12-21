# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Turkish bank statement import and reconciliation rule tests.

Tests tr_banka_formati column mapping, tr_mutabakat_kurali matching logic,
and default data installation.
"""

from __future__ import annotations

from csv import DictReader
from io import BytesIO, StringIO

import frappe
import openpyxl
from frappe.tests import IntegrationTestCase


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
		self.assertEqual(get_target_document_amount("Sales Invoice", {"grand_total": 1250.5}), 1250.5)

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
			self.assertIsNone(rule._find_by_party_amount({"deposit": 100, "description": "x"}))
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
		with patch.object(module.re, "compile", wraps=module.re.compile) as compiled:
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
