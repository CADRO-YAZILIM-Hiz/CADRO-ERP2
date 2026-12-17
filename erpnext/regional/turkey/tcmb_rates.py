# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TCMB (Türkiye Cumhuriyet Merkez Bankası) günlük döviz kuru entegrasyonu.

TCMB her iş günü saat 15:30'da https://www.tcmb.gov.tr/kurlar/today.xml adresinde
güncel döviz kurlarını XML formatında yayınlar. Bu modül:

1. TCMB XML'ini indirip parse eder
2. TRY karşısındaki döviz kurlarını Currency Exchange tablosuna yazar
3. Hafta sonu ve resmi tatillerde son iş gününün kurlarını kullanır (TCMB o gün
   XML yayınlamaz; today.xml her zaman son yayınlanan kurları döner)

Kullanım:
    from erpnext.regional.turkey.tcmb_rates import fetch_tcmb_rates
    fetch_tcmb_rates()  # Tüm kurları çekip Currency Exchange'e yaz

    # Scheduled job olarak:
    # hooks.py → scheduler_events → daily → ekle:
    # "erpnext.regional.turkey.tcmb_rates.fetch_tcmb_rates"
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime
from xml.etree import ElementTree  # nosec B408 - mitigated by Python 3.11+ XML vulnerability fixes

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

logger = logging.getLogger(__name__)

# TCMB günlük kur XML adresi
TCMB_TODAY_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"

# TCMB XML'inde bulunan ve bizim ilgilendiğimiz para birimleri.
# TCMB kodu → ERPNext Currency name eşlemesi. Listede olmayan para birimleri
# (SDR, XDR gibi) atlanır.
TCMB_CURRENCY_MAP = {
	"USD": "USD",
	"EUR": "EUR",
	"GBP": "GBP",
	"CHF": "CHF",
	"JPY": "JPY",
	"CAD": "CAD",
	"AUD": "AUD",
	"CNY": "CNY",
	"RUB": "RUB",
	"SAR": "SAR",
	"QAR": "QAR",
	"KWD": "KWD",
	"BHD": "BHD",
	"OMR": "OMR",
	"RON": "RON",
	"BGN": "BGN",
	"NOK": "NOK",
	"SEK": "SEK",
	"DKK": "DKK",
	"PLN": "PLN",
	"CZK": "CZK",
	"HUF": "HUF",
	"ILS": "ILS",
	"IRR": "IRR",
	"PKR": "PKR",
	"AZN": "AZN",
	"GEL": "GEL",
	"KZT": "KZT",
	"UAH": "UAH",
	"BRL": "BRL",
	"ZAR": "ZAR",
	"INR": "INR",
	"KRW": "KRW",
	"MXN": "MXN",
	"EGP": "EGP",
	"LYD": "LYD",
	"TND": "TND",
	"MAD": "MAD",
	"DZD": "DZD",
	"AED": "AED",
}


@frappe.whitelist()
def fetch_tcmb_rates(force: bool = False) -> dict:
	"""TCMB günlük kurlarını çekip Currency Exchange tablosuna yaz.

	Args:
	        force: True ise aynı gün zaten kaydedilmiş olsa bile tekrar yazar.

	Returns:
	        {"created": int, "skipped": int, "errors": [str], "date": str}
	"""
	result: dict = {"created": 0, "skipped": 0, "errors": [], "date": ""}

	# 1. XML'i indir ve parse et
	try:
		root, bulletin_date = _fetch_and_parse_xml()
	except Exception as e:
		msg = _("TCMB XML indirilemedi veya parse edilemedi: {0}").format(str(e))
		logger.error(msg)
		result["errors"].append(msg)
		return result

	if not bulletin_date:
		result["errors"].append(_("TCMB XML'inde Tarih bulunamadı."))
		return result

	result["date"] = bulletin_date.isoformat()

	# 2. Bugün zaten çekilmiş mi kontrol et
	if not force and _already_fetched_today(bulletin_date):
		result["skipped"] = len(TCMB_CURRENCY_MAP)
		logger.info("TCMB kurları %s için zaten kaydedilmiş, atlanıyor.", bulletin_date)
		return result

	# 3. Her para birimi için Currency Exchange kaydı oluştur
	bulten_no = _get_attr(root, "Bulten_No", "")

	for currency_elem in root.findall("Currency"):
		code = _get_attr(currency_elem, "CurrencyCode", "")
		if code not in TCMB_CURRENCY_MAP:
			continue

		erpnext_currency = TCMB_CURRENCY_MAP[code]
		if not frappe.db.exists("Currency", erpnext_currency):
			logger.debug("Currency %s ERP sisteminde tanımlı değil, atlanıyor.", erpnext_currency)
			continue

		try:
			_save_exchange_rates(currency_elem, erpnext_currency, bulletin_date, bulten_no)
			result["created"] += 1
		except Exception as e:
			msg = _("{0} kuru kaydedilemedi: {1}").format(code, str(e))
			logger.warning(msg)
			result["errors"].append(msg)

	# 4. Cache temizle (ERPNext'in get_exchange_rate cache'i)
	frappe.cache.delete_keys("currency_exchange_rate_")

	logger.info(
		"TCMB kurları %s: %d oluşturuldu, %d hata.",
		bulletin_date,
		result["created"],
		len(result["errors"]),
	)
	return result


def _fetch_and_parse_xml() -> tuple[ElementTree.Element, date | None]:
	"""TCMB XML'ini indirip parse et. (bugün, son_gun) tuple döner.

	Returns:
	        (root_element, bulletin_date)
	"""
	xml_bytes = fetch_tcmb_xml_bytes()

	return parse_tcmb_xml(xml_bytes)


def fetch_tcmb_xml_bytes(opener=None, retries: int = 3, backoff: float = 1.0) -> bytes:
	"""Fetch TCMB XML bytes with bounded retry/backoff behavior."""
	import urllib.request

	open_url = opener or urllib.request.urlopen
	last_error = None
	for attempt in range(max(1, retries)):
		try:
			with open_url(TCMB_TODAY_URL, timeout=15) as response:
				return response.read()
		except (OSError, TimeoutError) as error:
			last_error = error
			if attempt + 1 < max(1, retries) and backoff > 0:
				time.sleep(backoff * (2**attempt))
	if last_error:
		raise last_error
	raise OSError("TCMB XML alınamadı.")


def parse_tcmb_xml(xml_bytes: bytes) -> tuple[ElementTree.Element, date | None]:
	"""Parse TCMB XML bytes without performing network I/O."""
	# TCMB XML'i ISO-8859-9 (Türkçe) karakter kodlaması kullanır
	try:
		xml_text = xml_bytes.decode("iso-8859-9")
	except UnicodeDecodeError:
		xml_text = xml_bytes.decode("utf-8")

	# Safe fromstring - uses defusedxml when available, else stdlib (Python 3.11+ is safe)
	try:
		from defusedxml.ElementTree import fromstring as safe_fromstring
	except ImportError:
		# Python 3.11+ has XXE fixed in stdlib
		safe_fromstring = ElementTree.fromstring

	root = safe_fromstring(xml_text)

	# Bülten tarihini al: TCMB'nin yeni XML formatında tarih kök elementte
	# <Tarih_Date Tarih="27.11.2026" Date="11/27/2026" Bulten_No="2026/224">
	# Date niteliğini kullan (MM/DD/YYYY), Tarih yedek olarak (DD.MM.YYYY)
	date_str = _get_attr(root, "Date", "")
	if not date_str:
		# Eski formatta <TarihSayi Date="..."> olabilir
		tarih_elem = root.find("TarihSayi")
		if tarih_elem is not None:
			date_str = _get_attr(tarih_elem, "Date", "")

	bulletin_date = None
	if date_str:
		try:
			parsed = datetime.strptime(date_str, "%m/%d/%Y")
			bulletin_date = parsed.date()
		except ValueError:
			# DD.MM.YYYY formatını dene (Türkçe Tarih niteliği)
			try:
				parsed = datetime.strptime(date_str, "%d.%m.%Y")
				bulletin_date = parsed.date()
			except ValueError:
				logger.warning("TCMB tarih parse edilemedi: %s", date_str)

	return root, bulletin_date


def _save_exchange_rates(
	currency_elem: ElementTree.Element,
	erpnext_currency: str,
	bulletin_date: date,
	bulten_no: str,
) -> None:
	"""Bir TCMB Currency elementi için alış/satış kurlarını kaydet.

	TCMB'de 4 kur tipi vardır:
	- ForexBuying / ForexSelling: Döviz (elektronik) alış/satış
	- BanknoteBuying / BanknoteSelling: Efektif (nakit) alış/satış

	ERPNext'te for_buying=1 / for_selling=1 olarak iki kayıt oluştururuz.
	Forex kurlarını kullanırız (efektif değil).
	"""
	forex_buying = _get_float(currency_elem, "ForexBuying")
	forex_selling = _get_float(currency_elem, "ForexSelling")

	if not forex_buying and not forex_selling:
		logger.debug("%s için ForexBuying ve ForexSelling boş, atlanıyor.", erpnext_currency)
		return

	# Önce aynı günün aynı kur kaydını sil (upsert)
	_existing = frappe.db.get_all(
		"Currency Exchange",
		filters={
			"date": bulletin_date,
			"from_currency": erpnext_currency,
			"to_currency": "TRY",
		},
		pluck="name",
	)
	for name in _existing:
		frappe.delete_doc("Currency Exchange", name, ignore_permissions=True)
		frappe.db.commit()

	# Alış kuru (for_buying=1): Döviz alırken kullanılan kur
	if forex_buying:
		doc = frappe.get_doc(
			{
				"doctype": "Currency Exchange",
				"date": bulletin_date,
				"from_currency": erpnext_currency,
				"to_currency": "TRY",
				"exchange_rate": round(forex_buying, 6),
				"for_buying": 1,
				"for_selling": 0,
			}
		)
		doc.insert(ignore_permissions=True)
		frappe.db.commit()

	# Satış kuru (for_selling=1): Döviz satarken kullanılan kur
	if forex_selling:
		doc = frappe.get_doc(
			{
				"doctype": "Currency Exchange",
				"date": bulletin_date,
				"from_currency": erpnext_currency,
				"to_currency": "TRY",
				"exchange_rate": round(forex_selling, 6),
				"for_buying": 0,
				"for_selling": 1,
			}
		)
		doc.insert(ignore_permissions=True)
		frappe.db.commit()


def _get_attr(elem: ElementTree.Element, attr: str, default: str = "") -> str:
	"""XML elementinden nitelik oku, yoksa default döndür."""
	val = elem.get(attr)
	return val.strip() if val else default


def _get_float(elem: ElementTree.Element, tag: str) -> float | None:
	"""XML elementinin alt tag'ini float olarak oku."""
	child = elem.find(tag)
	if child is not None and child.text:
		try:
			return float(child.text.strip())
		except (ValueError, TypeError):
			return None
	return None


def _already_fetched_today(bulletin_date: date) -> bool:
	"""Aynı bülten tarihinde en az bir kur kaydedilmiş mi?"""
	return bool(
		frappe.db.exists(
			"Currency Exchange",
			{"date": bulletin_date, "from_currency": "USD", "to_currency": "TRY"},
		)
	)
