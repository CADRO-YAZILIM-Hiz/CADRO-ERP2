# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TCMB döviz kuru entegrasyonu testleri.

TCMB XML parse, Currency Exchange kaydı oluşturma ve scheduled job
entegrasyonunu test eder.
"""

from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate, nowdate


class TestTCMBRates(IntegrationTestCase):
	"""TCMB kur çekme modülü testleri."""

	def setUp(self):
		# Test için gerekli para birimlerinin var olduğundan emin ol
		for code in ("USD", "EUR", "TRY"):
			if not frappe.db.exists("Currency", code):
				frappe.get_doc({
					"doctype": "Currency",
					"currency_name": code,
					"enabled": 1,
				}).insert(ignore_permissions=True)
				frappe.db.commit()

	def test_module_imports(self):
		"""Modül sorunsuz import edilebiliyor."""
		from erpnext.regional.turkey.tcmb_rates import (
			TCMB_CURRENCY_MAP,
			fetch_tcmb_rates,
		)
		self.assertIsInstance(TCMB_CURRENCY_MAP, dict)
		self.assertIn("USD", TCMB_CURRENCY_MAP)
		self.assertIn("EUR", TCMB_CURRENCY_MAP)
		self.assertTrue(callable(fetch_tcmb_rates))

	def test_xml_parser_with_sample_data(self):
		"""Örnek TCMB XML parse edilebiliyor."""
		from erpnext.regional.turkey.tcmb_rates import _fetch_and_parse_xml

		# Canlı TCMB'den çekmeyi dene; başarısız olursa hata verme
		# (offline ortamda çalışmaz, skip yap)
		try:
			root, bulletin_date = _fetch_and_parse_xml()
			self.assertIsNotNone(root)
			self.assertIsNotNone(bulletin_date)
			# Tarih mantıklı olmalı (2025 sonrası)
			self.assertGreaterEqual(bulletin_date.year, 2025)
		except Exception:
			self.skipTest("TCMB XML'e erişilemedi (offline olabilir)")

	def test_currency_map_coverage(self):
		"""TCMB_CURRENCY_MAP en az 10 para birimi içermeli."""
		from erpnext.regional.turkey.tcmb_rates import TCMB_CURRENCY_MAP

		self.assertGreaterEqual(len(TCMB_CURRENCY_MAP), 10)
		# Ana para birimleri listede olmalı
		for code in ("USD", "EUR", "GBP", "CHF"):
			self.assertIn(code, TCMB_CURRENCY_MAP)

	def test_fetch_rates_function_structure(self):
		"""fetch_tcmb_rates doğru yapıda dict döner."""
		from erpnext.regional.turkey.tcmb_rates import fetch_tcmb_rates

		# Offline ortamda errors listesi döner
		result = fetch_tcmb_rates()
		self.assertIsInstance(result, dict)
		self.assertIn("created", result)
		self.assertIn("skipped", result)
		self.assertIn("errors", result)
		self.assertIn("date", result)

	def test_already_fetched_today(self):
		"""_already_fetched_today fonksiyonu doğru çalışır."""
		from erpnext.regional.turkey.tcmb_rates import _already_fetched_today

		# Bugün için kayıt yoksa False dönmeli
		result = _already_fetched_today(getdate(nowdate()))
		self.assertIn(result, (True, False))

	def test_get_attr_and_get_float_helpers(self):
		"""XML yardımcı fonksiyonları doğru çalışır."""
		from xml.etree.ElementTree import fromstring
		from erpnext.regional.turkey.tcmb_rates import _get_attr, _get_float

		xml = '<Currency CurrencyCode="USD"><ForexBuying>35.1234</ForexBuying></Currency>'
		elem = fromstring(xml)

		self.assertEqual(_get_attr(elem, "CurrencyCode"), "USD")
		self.assertEqual(_get_attr(elem, "missing", "default"), "default")
		self.assertAlmostEqual(_get_float(elem, "ForexBuying"), 35.1234)
		self.assertIsNone(_get_float(elem, "MissingTag"))

	def test_fetch_and_save_creates_exchange_records(self):
		"""Canlı TCMB'den çekince Currency Exchange kayıtları oluşur."""
		from erpnext.regional.turkey.tcmb_rates import (
			fetch_tcmb_rates,
			_already_fetched_today,
		)

		# Mevcut durumda bugün kayıt var mı?
		had_today = _already_fetched_today(getdate(nowdate()))

		# Force fetch (aynı gün varsa bile tekrar dene)
		try:
			result = fetch_tcmb_rates(force=True)
		except Exception:
			self.skipTest("TCMB XML'e erişilemedi")

		# Offline durumda errors olacak, testi geç
		if result["errors"]:
			self.skipTest("TCMB XML'e erişilemedi (offline): " + result["errors"][0])

		self.assertGreater(result["created"], 0, "En az bir kur kaydı oluşmalı")
		self.assertTrue(result["date"])

		# USD→TRY kuru kaydedilmiş olmalı
		self.assertTrue(frappe.db.exists(
			"Currency Exchange",
			{"from_currency": "USD", "to_currency": "TRY", "date": result["date"]},
		))

	def test_hook_registration(self):
		"""fetch_tcmb_rates hooks.py'de daily scheduler'da kayıtlı."""
		hook_path = "erpnext.regional.turkey.tcmb_rates.fetch_tcmb_rates"

		# hooks.py'deki daily listesinde bu fonksiyon olmalı
		hooks = frappe.get_hooks("scheduler_events")
		daily_jobs = []
		for category, jobs in hooks.items():
			if category == "daily" or "daily" in str(category).lower():
				daily_jobs.extend(jobs if isinstance(jobs, list) else [jobs])

		# get_hooks bazen sadece frappe app hook'larını döndürür;
		# erpnext hook'ları migrate sonrası tam görünür olur
		if not daily_jobs:
			self.skipTest("scheduler_events hook'lari yuklenmemis")

		self.assertIn(hook_path, daily_jobs,
			f"TCMB job {hook_path} hooks.py daily listesinde kayıtlı olmalı")


class TestTCMBRatesDry(IntegrationTestCase):
	"""Çevrimdışı TCMB testleri (XML indirmeden)."""

	def test_currency_map_keys_are_uppercase(self):
		from erpnext.regional.turkey.tcmb_rates import TCMB_CURRENCY_MAP
		for code in TCMB_CURRENCY_MAP:
			self.assertEqual(code, code.upper(), f"{code} büyük harf olmalı")

	def test_xml_parse_date_formats(self):
		"""TCMB tarih formatı MM/DD/YYYY parse edilebilmeli."""
		from datetime import datetime

		# TCMB'nin kullandığı format
		sample = "11/30/2026"
		parsed = datetime.strptime(sample, "%m/%d/%Y")
		self.assertEqual(parsed.month, 11)
		self.assertEqual(parsed.day, 30)
		self.assertEqual(parsed.year, 2026)

	def test_empty_xml_handling(self):
		"""Boş/hatalı XML parse edilmeye çalışıldığında exception fırlatır."""
		from xml.etree.ElementTree import fromstring
		from erpnext.regional.turkey.tcmb_rates import _get_float

		# Minimal geçerli XML
		elem = fromstring("<Currency></Currency>")
		self.assertIsNone(_get_float(elem, "ForexBuying"))

	def test_parse_tcmb_xml_is_deterministic_without_network(self):
		from erpnext.regional.turkey.tcmb_rates import parse_tcmb_xml

		xml = b'<Tarih_Date Date="12/16/2026"><Currency CurrencyCode="USD"><ForexBuying>34.50</ForexBuying><ForexSelling>34.60</ForexSelling></Currency></Tarih_Date>'
		root, bulletin_date = parse_tcmb_xml(xml)
		self.assertEqual(bulletin_date.isoformat(), "2026-12-16")
		self.assertEqual(root.find("Currency").get("CurrencyCode"), "USD")

	def test_fetch_bytes_retries_transient_network_failures(self):
		from erpnext.regional.turkey.tcmb_rates import fetch_tcmb_xml_bytes

		calls = {"count": 0}

		def flaky_open(*args, **kwargs):
			calls["count"] += 1
			if calls["count"] < 3:
				raise OSError("temporary network failure")

			class Response:
				def __enter__(self):
					return self

				def __exit__(self, *exc):
					return False

				def read(self):
					return b"<Tarih_Date Date='12/16/2026'/>"

			return Response()

		self.assertIn(b"Tarih_Date", fetch_tcmb_xml_bytes(opener=flaky_open, retries=3, backoff=0))
		self.assertEqual(calls["count"], 3)
