# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Mutabakat Kurali Doctype.

Otomatik banka mutabakati icin eslestirme kurallari.
Regex, anahtar kelime, IBAN veya tam tutar eslestirme destekler.
"""

from __future__ import annotations

import re
from itertools import combinations
from typing import TYPE_CHECKING

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, flt, getdate


def find_multi_transaction_match(
	target_amount: float, transactions: list[dict], tolerance: float = 0.01
) -> dict | None:
	"""Find a deterministic subset of bank transactions matching one invoice total.

	Only positive deposit amounts are considered. The bounded search prevents a rule from
	turning arbitrary statement rows into an automatic match; callers must still apply
	permissions and reconcile the returned transaction names through Frappe APIs.
	"""
	if target_amount <= 0 or tolerance < 0 or len(transactions) > 32:
		return None
	for size in range(2, min(len(transactions), 8) + 1):
		for subset in combinations(transactions, size):
			amount = sum(flt(row.get("deposit")) for row in subset)
			if abs(amount - target_amount) <= tolerance:
				return {
					"transaction_names": [row.get("name") for row in subset],
					"matched_amount": amount,
					"target_amount": target_amount,
					"match_type": "multi_transaction_amount",
				}
	return None


if TYPE_CHECKING:
	from frappe.types import DF


class TRMutabakatKurali(Document):
	"""Banka mutabakat kurali."""

	# begin: auto-generated types
	aciklama_desen: DF.SmallText
	aktif: DF.Check
	bank_account: DF.Link | None
	hedef_doctype: DF.Literal[
		"", "Sales Invoice", "Purchase Invoice", "Payment Entry", "Journal Entry", "Customer", "Supplier"
	]
	kural_adi: DF.Data
	kural_tipi: DF.Literal["regex", "keyword", "iban", "amount_exact"]
	olusturulmadiysa_olustur: DF.Check
	oncelik: DF.Int
	otomatik_eslestir: DF.Check
	tarih_tolerans_gun: DF.Int
	tutar_tolerans: DF.Float
	# end: auto-generated types

	def validate(self):
		"""Kural deseni dogrulama."""
		validate_rule_constraints(
			self.kural_tipi, self.aciklama_desen, self.tutar_tolerans, self.tarih_tolerans_gun
		)
		if self.kural_tipi == "iban":
			self.aciklama_desen = ""  # IBAN için desen gerekmez

	def match(self, bank_transaction: dict) -> dict | None:
		"""Banka işlemini bu kuralla eşleştirmeye çalış.

		Args:
		        bank_transaction: {
		                "description": str,
		                "amount": float,
		                "date": str,
		                "deposit": float,
		                "withdrawal": float,
		                "iban": str | None,
		                "bank_party_name": str | None,
		        }

		Returns:
		        Eşleşen belge bilgisi dict veya None
		"""
		aciklama = bank_transaction.get("description", "")
		if not aciklama:
			return None

		if self.kural_tipi == "regex":
			return self._match_regex(bank_transaction, aciklama)
		elif self.kural_tipi == "keyword":
			return self._match_keyword(bank_transaction, aciklama)
		elif self.kural_tipi == "iban":
			return self._match_iban(bank_transaction)
		elif self.kural_tipi == "amount_exact":
			return self._match_amount_exact(bank_transaction)

		return None

	def _match_regex(self, bt: dict, aciklama: str) -> dict | None:
		pattern = re.compile(self.aciklama_desen)
		match = pattern.search(aciklama)
		if not match:
			return None
		match_dict = match.groupdict()
		name = match_dict.get("name", match.group(1) if match.groups() else None)
		if not name:
			return None
		return self._find_document(name, bt)

	def _match_keyword(self, bt: dict, aciklama: str) -> dict | None:
		keywords = [k.strip().upper() for k in self.aciklama_desen.split(",") if k.strip()]
		aciklama_upper = aciklama.upper()
		for kw in keywords:
			if kw in aciklama_upper:
				if self.hedef_doctype:
					return self._find_by_party_amount(bt)
				return {"matched_keyword": kw, "description": aciklama}
		return None

	def _match_iban(self, bt: dict) -> dict | None:
		iban = bt.get("iban", "")
		if not iban:
			return None
		bank_account = frappe.db.get_value(
			"Bank Account", {"iban": iban}, ["party_type", "party", "name"], as_dict=True
		)
		if not bank_account:
			return None
		counterparty_doctype = bank_account.party_type
		counterparty_name = bank_account.party
		if counterparty_doctype not in ("Customer", "Supplier"):
			return None
		if not frappe.db.exists(counterparty_doctype, counterparty_name):
			return None
		counterparty = frappe.get_doc(counterparty_doctype, counterparty_name)
		if not validate_counterparty_permission(
			counterparty_doctype, counterparty_name, counterparty.has_permission("read")
		):
			return None
		counterparty_bank_account = frappe.get_doc("Bank Account", bank_account.name)
		if not counterparty_bank_account.has_permission("read"):
			return None
		return {"party_type": bank_account.party_type, "party": bank_account.party, "match_type": "iban"}
		return None

	def _match_amount_exact(self, bt: dict) -> dict | None:
		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if not amount:
			return None
		return self._find_by_party_amount(bt)

	def _find_document(self, name: str, bt: dict) -> dict | None:
		if not self.hedef_doctype or not frappe.db.exists(self.hedef_doctype, name):
			return None
		doc = frappe.get_doc(self.hedef_doctype, name)
		if not doc.has_permission("read") or doc.docstatus != 1:
			return None
		company = bt.get("company")
		if company and frappe.get_meta(self.hedef_doctype).has_field("company"):
			if getattr(doc, "company", None) != company:
				return None
		total = get_target_document_amount(
			self.hedef_doctype,
			{
				"grand_total": getattr(doc, "grand_total", 0),
				"paid_amount": getattr(doc, "paid_amount", 0),
				"base_paid_amount": getattr(doc, "base_paid_amount", 0),
				"total_debit": getattr(doc, "total_debit", 0),
			},
		)
		posting_date = getattr(doc, "posting_date", getattr(doc, "transaction_date", None))
		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if abs(total - abs(amount)) > (self.tutar_tolerans if self.tutar_tolerans > 0 else 0.01):
			return None
		if self.tarih_tolerans_gun > 0 and bt.get("date") and posting_date:
			if abs((getdate(posting_date) - getdate(bt["date"])).days) > self.tarih_tolerans_gun:
				return None
		return {"doctype": self.hedef_doctype, "name": doc.name, "grand_total": total, "match_type": "regex"}

	def _find_by_party_amount(self, bt: dict) -> dict | None:
		if not self.hedef_doctype:
			return {"match_type": "keyword"}
		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if not amount:
			return None
		filters = {"docstatus": 1}
		meta = frappe.get_meta(self.hedef_doctype)
		company = bt.get("company")
		if company and meta.has_field("company"):
			filters["company"] = company
		if self.hedef_doctype == "Payment Entry":
			amount_field = (
				"paid_amount_after_tax" if meta.has_field("paid_amount_after_tax") else "paid_amount"
			)
			filters[amount_field] = [
				"between",
				[abs(amount) - self.tutar_tolerans, abs(amount) + self.tutar_tolerans],
			]
		elif meta.has_field("grand_total"):
			filters["grand_total"] = [
				"between",
				[abs(amount) - self.tutar_tolerans, abs(amount) + self.tutar_tolerans],
			]
		elif meta.has_field("total_debit"):
			filters["total_debit"] = [
				"between",
				[abs(amount) - self.tutar_tolerans, abs(amount) + self.tutar_tolerans],
			]
		if self.tarih_tolerans_gun > 0 and bt.get("date") and meta.has_field("posting_date"):
			bt_date = getdate(bt["date"])
			filters["posting_date"] = [
				"between",
				[
					add_days(bt_date, -self.tarih_tolerans_gun).isoformat(),
					add_days(bt_date, self.tarih_tolerans_gun).isoformat(),
				],
			]
		docs = frappe.db.get_all(self.hedef_doctype, filters=filters, fields=["name"])
		permitted = []
		for row in docs:
			doc = frappe.get_doc(self.hedef_doctype, row.name)
			if doc.has_permission("read"):
				permitted.append(doc)
		if len(permitted) == 1:
			total = get_target_document_amount(
				self.hedef_doctype,
				{
					"grand_total": getattr(permitted[0], "grand_total", 0),
					"paid_amount_after_tax": getattr(permitted[0], "paid_amount_after_tax", 0),
					"paid_amount": getattr(permitted[0], "paid_amount", 0),
					"base_paid_amount": getattr(permitted[0], "base_paid_amount", 0),
					"total_debit": getattr(permitted[0], "total_debit", 0),
				},
			)
			return {
				"doctype": self.hedef_doctype,
				"name": permitted[0].name,
				"grand_total": total,
				"match_type": "keyword_amount",
			}
		return None


def validate_counterparty_permission(
	counterparty_doctype: str, counterparty_name: str, has_read_permission: bool
) -> bool:
	"""Return whether an IBAN counterparty can be disclosed."""
	return bool(
		counterparty_doctype in ("Customer", "Supplier") and counterparty_name and has_read_permission
	)


def get_target_document_amount(doctype: str, document: dict) -> float:
	"""Return the reconciliation amount field for supported target doctypes."""
	if doctype in ("Sales Invoice", "Purchase Invoice"):
		return flt(document.get("grand_total"))
	if doctype == "Payment Entry":
		return flt(
			document.get("paid_amount_after_tax")
			or document.get("paid_amount")
			or document.get("base_paid_amount")
		)
	if doctype == "Journal Entry":
		return flt(document.get("total_debit"))
	return 0.0


def validate_mutabakat_setup_permission(roles: list[str] | None = None) -> bool:
	"""Default bank setup may only run for a system administrator."""
	user_roles = set(roles if roles is not None else frappe.get_roles())
	return bool({"Administrator", "System Manager"} & user_roles)


def validate_mutabakat_account_scope(rule_bank_account: str | None, bank_account: str | None) -> bool:
	"""Return whether a rule may run for the transaction bank account."""
	if not rule_bank_account:
		return bool(bank_account)
	return bool(bank_account and rule_bank_account == bank_account)


def validate_target_document_permission(doctype: str, has_read_permission: bool) -> bool:
	"""Gate target document details behind Frappe read permission."""
	return bool(doctype and has_read_permission)


def validate_rule_constraints(
	rule_type: str, pattern: str | None, amount_tolerance: float, date_tolerance: int
) -> None:
	"""Validate untrusted rule inputs before they can reach matching logic."""
	if amount_tolerance < 0 or date_tolerance < 0:
		raise frappe.ValidationError(_("Tutar ve tarih toleransları negatif olamaz."))
	if rule_type == "regex":
		if len(pattern or "") > 256:
			raise frappe.ValidationError(_("Regex deseni 256 karakteri geçemez."))
		try:
			re.compile(pattern or "")
			dangerous_repetition = re.search(
				r"\([^)]*(?:[+*]|\{[0-9]+,?[0-9]*\})[^)]*\)(?:[+*]|\{[0-9]+,?[0-9]*\})", pattern or ""
			)
			brace_nested = re.search(
				r"[+*]?\([^)]*\{[0-9]+,?[0-9]*\}[^)]*\)(?:[+*]|\{[0-9]+,?[0-9]*\})", pattern or ""
			)
			if dangerous_repetition or brace_nested:
				raise frappe.ValidationError(_("Regex deseni tehlikeli tekrar kombinasyonu içeriyor."))
		except re.error as error:
			raise frappe.ValidationError(_("Geçersiz regex deseni: {0}").format(str(error))) from error

	def _match_regex(self, bt: dict, aciklama: str) -> dict | None:
		"""Regex ile belge numarası çıkar."""
		pattern = re.compile(self.aciklama_desen)
		match = pattern.search(aciklama)
		if not match:
			return None

		match_dict = match.groupdict()
		name = match_dict.get("name", match.group(1) if match.groups() else None)
		if not name:
			return None

		return self._find_document(name, bt)

	def _match_keyword(self, bt: dict, aciklama: str) -> dict | None:
		"""Anahtar kelime ile eşleştir."""
		keywords = [k.strip().upper() for k in self.aciklama_desen.split(",") if k.strip()]
		aciklama_upper = aciklama.upper()

		for kw in keywords:
			if kw in aciklama_upper:
				if self.hedef_doctype:
					return self._find_by_party_amount(bt)
				return {"matched_keyword": kw, "description": aciklama}

		return None

	def _match_iban(self, bt: dict) -> dict | None:
		"""IBAN ile karşı tarafı bul."""
		iban = bt.get("iban", "")
		if not iban:
			return None

		# Bank Account'tan IBAN'a göre karşı taraf bul
		bank_account = frappe.db.get_value("Bank Account", {"iban": iban}, ["party_type", "party"])
		if bank_account and bank_account[0]:
			return {
				"party_type": bank_account[0],
				"party": bank_account[1],
				"match_type": "iban",
			}
		return None

	def _match_amount_exact(self, bt: dict) -> dict | None:
		"""Tam tutar eşleştirme."""
		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if not amount:
			return None

		return self._find_by_party_amount(bt)

	def _find_document(self, name: str, bt: dict) -> dict | None:
		"""Belirtilen belgeyi permission ve tenant scope ile bul."""
		if not self.hedef_doctype:
			return {"matched_name": name}
		if not frappe.db.exists(self.hedef_doctype, name):
			return None

		doc = frappe.get_doc(self.hedef_doctype, name)
		if not doc.has_permission("read"):
			return None
		if doc.docstatus != 1:
			return None

		company = bt.get("company")
		if company and frappe.get_meta(self.hedef_doctype).has_field("company"):
			if getattr(doc, "company", None) != company:
				return None

		total = flt(getattr(doc, "grand_total", getattr(doc, "total_debit", 0)))
		posting_date = getattr(doc, "posting_date", getattr(doc, "transaction_date", None))
		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if self.tutar_tolerans > 0:
			if abs(total - abs(amount)) > self.tutar_tolerans:
				return None
		elif abs(total - abs(amount)) > 0.01:
			return None

		if self.tarih_tolerans_gun > 0 and bt.get("date") and posting_date:
			doc_date = getdate(posting_date)
			bt_date = getdate(bt["date"])
			if abs((doc_date - bt_date).days) > self.tarih_tolerans_gun:
				return None

		return {
			"doctype": self.hedef_doctype,
			"name": doc.name,
			"grand_total": total,
			"match_type": "regex",
		}

	def _find_by_party_amount(self, bt: dict) -> dict | None:
		"""Tutar ve tarihe göre kullanıcıya görünür belge ara."""
		if not self.hedef_doctype:
			return {"match_type": "keyword"}

		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if not amount:
			return None

		filters = {"docstatus": 1}
		meta = frappe.get_meta(self.hedef_doctype)
		company = bt.get("company")
		if company and meta.has_field("company"):
			filters["company"] = company

		if meta.has_field("grand_total"):
			filters["grand_total"] = [
				"between",
				[abs(amount) - self.tutar_tolerans, abs(amount) + self.tutar_tolerans],
			]
		elif meta.has_field("total_debit"):
			filters["total_debit"] = [
				"between",
				[abs(amount) - self.tutar_tolerans, abs(amount) + self.tutar_tolerans],
			]

		if self.tarih_tolerans_gun > 0 and bt.get("date"):
			bt_date = getdate(bt["date"])
			if meta.has_field("posting_date"):
				filters["posting_date"] = [
					"between",
					[
						add_days(bt_date, -self.tarih_tolerans_gun).isoformat(),
						add_days(bt_date, self.tarih_tolerans_gun).isoformat(),
					],
				]

		docs = frappe.db.get_all(self.hedef_doctype, filters=filters, fields=["name"], limit=5)
		permitted = []
		for row in docs:
			doc = frappe.get_doc(self.hedef_doctype, row.name)
			if doc.has_permission("read"):
				permitted.append(doc)

		if len(permitted) == 1:
			total = flt(getattr(permitted[0], "grand_total", getattr(permitted[0], "total_debit", 0)))
			return {
				"doctype": self.hedef_doctype,
				"name": permitted[0].name,
				"grand_total": total,
				"match_type": "keyword_amount",
			}

		return None


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def apply_matching_rules(docname: str) -> dict:
	"""Bank Transaction'a izinli aktif kuralları uygula.

	Args:
	        docname: Bank Transaction doküman adı

	Returns:
	        Eşleşme sonuçları dict
	"""
	bt = frappe.get_doc("Bank Transaction", docname)
	bt.check_permission("read")
	company = None
	if bt.bank_account:
		bank_account = frappe.get_doc("Bank Account", bt.bank_account)
		bank_account.check_permission("read")
		company = getattr(bank_account, "company", None)

	transaction = {
		"description": bt.description or "",
		"amount": flt(bt.deposit or -flt(bt.withdrawal)),
		"date": str(bt.date),
		"deposit": flt(bt.deposit),
		"withdrawal": flt(bt.withdrawal),
		"iban": bt.bank_party_iban or "",
		"bank_party_name": bt.bank_party_name or "",
		"company": company,
	}

	rules = frappe.db.get_all(
		"TR Mutabakat Kurali",
		filters={"aktif": 1},
		fields=["name", "kural_tipi", "oncelik"],
		order_by="oncelik ASC",
	)

	for rule_info in rules:
		rule = frappe.get_doc("TR Mutabakat Kurali", rule_info.name)
		if not validate_mutabakat_account_scope(rule.bank_account, bt.bank_account):
			continue
		result = rule.match(transaction)
		if result:
			return {
				"rule": rule.kural_adi,
				"rule_type": rule.kural_tipi,
				"match": result,
			}

	return {"rule": None, "match": None}


@frappe.whitelist()
def install_default_rules() -> int:
	"""Varsayılan mutabakat kurallarını yükle."""
	if not validate_mutabakat_setup_permission():
		frappe.throw(
			_("Varsayılan mutabakat kurallarını yalnızca System Manager yükleyebilir."),
			frappe.PermissionError,
		)
	defaults = [
		{
			"kural_adi": "Fatura No Regex",
			"kural_tipi": "regex",
			"aciklama_desen": r"(FAT|ALIS-FAT|ALIS-IADE|FAT-IADE)-(\d{4})-(\d+)",
			"hedef_doctype": "Sales Invoice",
			"tutar_tolerans": 10,
			"tarih_tolerans_gun": 7,
			"oncelik": 10,
			"otomatik_eslestir": 0,
		},
		{
			"kural_adi": "EFT Havale Gelen",
			"kural_tipi": "keyword",
			"aciklama_desen": "EFT,HAVALE,GELEN,TAHSİLAT",
			"hedef_doctype": "Payment Entry",
			"tutar_tolerans": 5,
			"tarih_tolerans_gun": 3,
			"oncelik": 20,
			"otomatik_eslestir": 0,
		},
		{
			"kural_adi": "EFT Havale Giden",
			"kural_tipi": "keyword",
			"aciklama_desen": "GİDEN,ÖDEME,GÖNDERİLEN",
			"hedef_doctype": "Payment Entry",
			"tutar_tolerans": 5,
			"tarih_tolerans_gun": 3,
			"oncelik": 30,
			"otomatik_eslestir": 0,
		},
		{
			"kural_adi": "IBAN Esleme",
			"kural_tipi": "iban",
			"aciklama_desen": "",
			"tutar_tolerans": 10,
			"tarih_tolerans_gun": 5,
			"oncelik": 50,
			"otomatik_eslestir": 0,
		},
		{
			"kural_adi": "Banka Masrafi",
			"kural_tipi": "keyword",
			"aciklama_desen": "MASRAF,KOMİSYON,ÜCRET,BSMV,KKDF",
			"hedef_doctype": "Journal Entry",
			"tutar_tolerans": 1,
			"tarih_tolerans_gun": 2,
			"oncelik": 100,
			"otomatik_eslestir": 1,
			"olusturulmadiysa_olustur": 1,
		},
	]

	count = 0
	for entry in defaults:
		if not frappe.db.exists("TR Mutabakat Kurali", entry["kural_adi"]):
			doc = frappe.get_doc({"doctype": "TR Mutabakat Kurali", **entry})
			doc.insert()
			frappe.db.commit()
			count += 1

	return count
