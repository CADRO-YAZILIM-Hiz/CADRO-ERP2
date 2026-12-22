# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""TR Mutabakat Kurali Doctype.

Otomatik banka mutabakati icin eslestirme kurallari.
Regex, anahtar kelime, IBAN veya tam tutar eslestirme destekler.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import chain, combinations
from typing import TYPE_CHECKING

import frappe
import regex
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Abs, Replace, Sum, Upper
from frappe.utils import add_days, flt, getdate

try:
	from re import _constants as sre_constants
	from re import _parser as sre_parse
except ImportError:  # Python < 3.11
	import sre_constants
	import sre_parse

MAX_REGEX_LENGTH = 256
MAX_REGEX_INPUT = 500
# Structural checks cannot bound polynomial backtracking; every rule search is also time-limited.
REGEX_TIMEOUT_SECONDS = 0.2
MAX_VARIABLE_REPEATS = 2
MAX_ALTERNATIONS = 2
CANDIDATE_PAGE_SIZE = 100
MIN_MATCH_AMOUNT = 0.01
# Currency columns are stored as decimal(21, 9).
STORED_AMOUNT_PRECISION = 9
INVOICE_DOCTYPES = ("Sales Invoice", "Purchase Invoice")
# Vouchers Bank Transactions allocate against; ERPNext subtracts earlier allocations before matching.
VOUCHER_DOCTYPES = ("Payment Entry", "Journal Entry")
# Group 1 is the document name; `(?P<name>...)` cannot be stored because Frappe strips `<name>` as HTML.
DEFAULT_INVOICE_PATTERN = r"((?:FAT|ALIS-FAT|ALIS-IADE|FAT-IADE)-\d{4}-\d+)"
# Shipped earlier; group 1 captured only the prefix as the document name.
LEGACY_INVOICE_PATTERN = r"(FAT|ALIS-FAT|ALIS-IADE|FAT-IADE)-(\d{4})-(\d+)"
_REPEAT_OPS = {
	sre_constants.MAX_REPEAT,
	sre_constants.MIN_REPEAT,
	*filter(None, [getattr(sre_constants, "POSSESSIVE_REPEAT", None)]),
}
_FORBIDDEN_OPS = {
	sre_constants.GROUPREF,
	sre_constants.GROUPREF_EXISTS,
	sre_constants.ASSERT,
	sre_constants.ASSERT_NOT,
}
# Python 3.11+ only; None never equals a parser opcode.
_ATOMIC_GROUP = getattr(sre_constants, "ATOMIC_GROUP", None)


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
		# Rules saved before structural validation must not reach the backtracking engine.
		if not self.aciklama_desen or unsafe_regex_reason(self.aciklama_desen):
			return None
		try:
			match = regex.compile(self.aciklama_desen).search(
				aciklama, 0, MAX_REGEX_INPUT, timeout=REGEX_TIMEOUT_SECONDS
			)
		except (regex.error, TimeoutError):
			return None
		if not match:
			return None
		# A match ending at the artificial cut-off may hold a truncated document number.
		if match.end() >= MAX_REGEX_INPUT and len(aciklama) > MAX_REGEX_INPUT:
			return None
		match_dict = match.groupdict()
		name = match_dict.get("name", match.group(1) if match.groups() else None)
		if not name:
			return None
		return self._find_document(name, bt)

	def _match_keyword(self, bt: dict, aciklama: str) -> dict | None:
		keywords = [k.strip().upper() for k in (self.aciklama_desen or "").split(",") if k.strip()]
		aciklama_upper = aciklama.upper()
		for kw in keywords:
			if kw in aciklama_upper:
				if self.hedef_doctype:
					return self._find_by_party_amount(bt)
				return {"matched_keyword": kw, "description": aciklama}
		return None

	def _match_iban(self, bt: dict) -> dict | None:
		iban = normalize_iban(bt.get("iban"))
		if not iban:
			return None
		ba = frappe.qb.DocType("Bank Account")
		accounts = (
			frappe.qb.from_(ba)
			.select(ba.name, ba.party_type, ba.party, ba.is_company_account, ba.disabled)
			.where(Replace(Upper(ba.iban), " ", "") == iban)
			.run(as_dict=True)
		)
		# An IBAN has a single owner: records naming different owners, or the company itself, are a
		# data conflict that must not be resolved by picking one of them.
		owners = {(row.party_type, row.party) for row in accounts}
		if len(owners) != 1 or any(row.is_company_account for row in accounts):
			return None
		if all(row.disabled for row in accounts):
			return None
		counterparty_doctype, counterparty_name = owners.pop()
		if counterparty_doctype not in ("Customer", "Supplier") or not counterparty_name:
			return None
		assigned = (bt.get("party_type"), bt.get("party"))
		if all(assigned) and assigned != (counterparty_doctype, counterparty_name):
			return None
		if not frappe.db.exists(counterparty_doctype, counterparty_name):
			return None
		counterparty = frappe.get_doc(counterparty_doctype, counterparty_name)
		if not validate_counterparty_permission(
			counterparty_doctype, counterparty_name, counterparty.has_permission("read")
		):
			return None
		if not all(frappe.has_permission("Bank Account", "read", doc=row.name) for row in accounts):
			return None
		return {"party_type": counterparty_doctype, "party": counterparty_name, "match_type": "iban"}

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
		if doc.get("clearance_date"):
			return None
		party = get_party_filters(self.hedef_doctype, bt)
		if party is None or any(doc.get(field) != value for field, value in party.items()):
			return None
		# outstanding_amount is held in the party account currency, not the invoice currency.
		if self.hedef_doctype in INVOICE_DOCTYPES and (
			not bt.get("currency")
			or doc.get("party_account_currency") != bt["currency"]
			or not invoice_matches_direction(self.hedef_doctype, bt)
			or doc.get("is_return")
			or flt(doc.get("outstanding_amount")) <= 0
		):
			return None
		incoming = None
		if self.hedef_doctype == "Payment Entry":
			side = get_payment_entry_side(bt)
			if not side or any(
				(doc.get(field) not in value[1]) if isinstance(value, list) else doc.get(field) != value
				for field, value in side[0].items()
			):
				return None
			incoming = side[1] == "received"
		if self.hedef_doctype == "Journal Entry":
			je_side = get_journal_entry_side(bt)
			if not je_side or doc.voucher_type == "Opening Entry":
				return None
			assigned = get_assigned_party(bt)
			if assigned and {(row.party_type, row.party) for row in doc.accounts if row.party} != {assigned}:
				return None
			total = get_journal_bank_amount(doc.name, je_side)
		else:
			total = get_target_document_amount(self.hedef_doctype, doc.as_dict(), incoming=incoming)
		if self.hedef_doctype in VOUCHER_DOCTYPES:
			allocated = _allocated_amounts(self.hedef_doctype, bt["bank_gl_account"], [doc.name])
			total = remaining_amount(total, allocated.get(doc.name, 0))
		posting_date = getattr(doc, "posting_date", getattr(doc, "transaction_date", None))
		amount = flt(bt.get("deposit", 0) or -flt(bt.get("withdrawal", 0)))
		if total <= 0 or abs(total - abs(amount)) > (
			self.tutar_tolerans if self.tutar_tolerans > 0 else 0.01
		):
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
		party = get_party_filters(self.hedef_doctype, bt)
		if party is None:
			return None
		filters.update(party)
		# A tolerance wider than the amount must not admit zero or negative movements.
		amount_range = [
			"between",
			[max(abs(amount) - self.tutar_tolerans, MIN_MATCH_AMOUNT), abs(amount) + self.tutar_tolerans],
		]
		date_range = None
		if self.tarih_tolerans_gun > 0 and bt.get("date") and meta.has_field("posting_date"):
			bt_date = getdate(bt["date"])
			date_range = [
				add_days(bt_date, -self.tarih_tolerans_gun).isoformat(),
				add_days(bt_date, self.tarih_tolerans_gun).isoformat(),
			]
			filters["posting_date"] = ["between", date_range]
		incoming = None
		je_side = None
		allocated = {}
		if self.hedef_doctype == "Payment Entry":
			side = get_payment_entry_side(bt)
			if not side:
				return None
			filters.update(side[0])
			filters["clearance_date"] = ["is", "not set"]
			incoming = side[1] == "received"
			amount_field = f"{side[1]}_amount_after_tax"
			allocated = _allocated_amounts(self.hedef_doctype, bt["bank_gl_account"])
			unallocated = {**filters, amount_field: amount_range}
			if allocated:
				unallocated["name"] = ["not in", list(allocated)]
			candidates = chain(
				_candidate_names(self.hedef_doctype, unallocated),
				_partially_allocated_payments(filters, amount_field, allocated, amount_range[1]),
			)
		elif self.hedef_doctype == "Journal Entry":
			je_side = get_journal_entry_side(bt)
			if not je_side:
				return None
			allocated = _allocated_amounts(self.hedef_doctype, je_side[0])
			candidates = _journal_entry_candidates(
				je_side,
				amount_range[1],
				filters.get("company"),
				date_range,
				allocated,
				get_assigned_party(bt),
			)
		else:
			if self.hedef_doctype in INVOICE_DOCTYPES:
				if not bt.get("currency") or not invoice_matches_direction(self.hedef_doctype, bt):
					return None
				filters["party_account_currency"] = bt["currency"]
				filters["is_return"] = 0
				filters["outstanding_amount"] = amount_range
			elif meta.has_field("grand_total"):
				filters["grand_total"] = amount_range
			elif meta.has_field("total_debit"):
				filters["total_debit"] = amount_range
			candidates = _candidate_names(self.hedef_doctype, filters)
		match = None
		for name in candidates:
			if not frappe.has_permission(self.hedef_doctype, "read", doc=name):
				continue
			if match:
				return None
			match = name
		if not match:
			return None
		doc = frappe.get_doc(self.hedef_doctype, match)
		if je_side:
			total = get_journal_bank_amount(doc.name, je_side)
		else:
			total = get_target_document_amount(self.hedef_doctype, doc.as_dict(), incoming=incoming)
		total = remaining_amount(total, allocated.get(doc.name, 0))
		return {
			"doctype": self.hedef_doctype,
			"name": doc.name,
			"grand_total": total,
			"match_type": "keyword_amount",
		}


def normalize_iban(iban: str | None) -> str:
	return "".join((iban or "").split()).upper()


def invoice_matches_direction(doctype: str, bt: dict) -> bool:
	"""Deposits settle sales invoices and withdrawals purchase invoices; returns are not matched."""
	if doctype == "Sales Invoice":
		return flt(bt.get("deposit")) > 0
	return flt(bt.get("withdrawal")) > 0


def get_assigned_party(bt: dict) -> tuple[str, str] | None:
	party_type, party = bt.get("party_type"), bt.get("party")
	return (party_type, party) if party_type and party else None


def get_party_filters(doctype: str, bt: dict) -> dict | None:
	"""Fields a target must match for a transaction already assigned to a party; None means no target can."""
	party_type, party = bt.get("party_type"), bt.get("party")
	if not (party_type and party):
		return {}
	if doctype == "Sales Invoice":
		return {"customer": party} if party_type == "Customer" else None
	if doctype == "Purchase Invoice":
		return {"supplier": party} if party_type == "Supplier" else None
	if doctype == "Payment Entry":
		return {"party_type": party_type, "party": party}
	return {}


def get_journal_entry_side(bt: dict) -> tuple[str, str, str] | None:
	"""Return the bank GL account and the account-currency fields whose difference is the bank movement."""
	account = bt.get("bank_gl_account")
	if not account:
		return None
	if flt(bt.get("deposit")) > 0:
		return account, "debit_in_account_currency", "credit_in_account_currency"
	if flt(bt.get("withdrawal")) > 0:
		return account, "credit_in_account_currency", "debit_in_account_currency"
	return None


def _bank_ledger_amounts(gle, side: tuple[str, str, str]):
	"""(directional net, reconciliation amount) of a voucher's bank ledger rows.

	The second term is ERPNext's allocation amount (bank_transaction.get_related_bank_gl_entries),
	so a suggested match clears the voucher when reconciled.
	"""
	net = Sum(getattr(gle, side[1])) - Sum(getattr(gle, side[2]))
	return net, Sum(Abs(gle.credit_in_account_currency - gle.debit_in_account_currency))


def get_journal_bank_amount(name: str, side: tuple[str, str, str]) -> float:
	gle = frappe.qb.DocType("GL Entry")
	net, amount = _bank_ledger_amounts(gle, side)
	rows = (
		frappe.qb.from_(gle)
		.select(net, amount)
		.where(gle.voucher_type == "Journal Entry")
		.where(gle.voucher_no == name)
		.where(gle.account == side[0])
		.where(gle.is_cancelled == 0)
		.run()
	)
	return flt(rows[0][1]) if rows and flt(rows[0][0]) > 0 else 0.0


def _allocated_amounts(doctype: str, account: str, names: list[str] | None = None) -> dict[str, float]:
	"""Amounts submitted Bank Transactions on the bank GL account already allocated to uncleared vouchers.

	Mirrors bank_reconciliation_tool.subtract_allocations; uncleared vouchers with allocations are few.
	"""
	btp = frappe.qb.DocType("Bank Transaction Payments")
	bt = frappe.qb.DocType("Bank Transaction")
	ba = frappe.qb.DocType("Bank Account")
	target = frappe.qb.DocType(doctype)
	query = (
		frappe.qb.from_(btp)
		.join(bt)
		.on(bt.name == btp.parent)
		.join(ba)
		.on(ba.name == bt.bank_account)
		.join(target)
		.on(target.name == btp.payment_entry)
		.select(btp.payment_entry, Sum(btp.allocated_amount))
		.where(btp.payment_document == doctype)
		.where(bt.docstatus == 1)
		.where(ba.account == account)
		.where(target.docstatus == 1)
		.where(target.clearance_date.isnull())
		.groupby(btp.payment_entry)
	)
	if names is not None:
		query = query.where(btp.payment_entry.isin(names))
	return {name: flt(total) for name, total in query.run() if flt(total) > 0}


def remaining_amount(gross: float, allocated: float) -> float:
	"""Unallocated voucher amount, rounded to the stored precision so binary float error cannot
	push an exact remainder (1000.02 - 0.70) outside a zero-tolerance range."""
	return flt(flt(gross) - flt(allocated), STORED_AMOUNT_PRECISION)


def _within_remaining(rows, allocated: dict[str, float], amount_bounds: list[float]) -> list[str]:
	"""Names of (name, gross) rows whose unallocated remainder lies within the bounds."""
	return sorted(
		name
		for name, gross in rows
		if amount_bounds[0] <= remaining_amount(gross, allocated[name]) <= amount_bounds[1]
	)


def _partially_allocated_payments(
	filters: dict, amount_field: str, allocated: dict[str, float], amount_bounds: list[float]
) -> Iterator[str]:
	if not allocated:
		return
	rows = frappe.get_all(
		"Payment Entry",
		filters={**filters, "name": ["in", list(allocated)]},
		fields=["name", amount_field],
		as_list=True,
	)
	yield from _within_remaining(rows, allocated, amount_bounds)


def _journal_entry_candidates(
	side: tuple[str, str, str],
	amount_bounds: list[float],
	company: str | None,
	date_range: list[str] | None,
	allocated: dict[str, float] | None = None,
	party: tuple[str, str] | None = None,
) -> Iterator[str]:
	"""Uncleared Journal Entries whose bank ledger rows move money in the transaction's direction.

	For a transaction assigned to a party, the journal's party rows must name exactly that party.
	"""
	allocated = allocated or {}
	je = frappe.qb.DocType("Journal Entry")
	gle = frappe.qb.DocType("GL Entry")
	net, bank_amount = _bank_ledger_amounts(gle, side)
	base = (
		frappe.qb.from_(gle)
		.join(je)
		.on(gle.voucher_no == je.name)
		.where(gle.voucher_type == "Journal Entry")
		.where(gle.is_cancelled == 0)
		.where(je.docstatus == 1)
		.where(je.voucher_type != "Opening Entry")
		.where(je.clearance_date.isnull())
		.where(gle.account == side[0])
		.groupby(je.name)
	)
	if company:
		base = base.where(je.company == company)
	if date_range:
		base = base.where(je.posting_date.between(date_range[0], date_range[1]))
	if party:
		jea = frappe.qb.DocType("Journal Entry Account")
		party_rows = frappe.qb.from_(jea).select(jea.parent).where(jea.party.notnull() & (jea.party != ""))
		same = (jea.party_type == party[0]) & (jea.party == party[1])
		base = base.where(je.name.isin(party_rows.where(same))).where(je.name.notin(party_rows.where(~same)))
	query = base.where(je.name.notin(list(allocated))) if allocated else base
	query = (
		query.select(je.name)
		.having((net > 0) & bank_amount.between(amount_bounds[0], amount_bounds[1]))
		.orderby(je.name)
	)
	start = 0
	while True:
		names = query.limit(CANDIDATE_PAGE_SIZE).offset(start).run(pluck=True)
		yield from names
		if len(names) < CANDIDATE_PAGE_SIZE:
			break
		start += CANDIDATE_PAGE_SIZE
	if allocated:
		rows = base.select(je.name, bank_amount).where(je.name.isin(list(allocated))).having(net > 0).run()
		yield from _within_remaining(rows, allocated, amount_bounds)


def _candidate_names(doctype: str, filters: dict) -> Iterator[str]:
	"""Yield every candidate page by page so permission checks are never cut off by a limit."""
	start = 0
	while True:
		names = frappe.get_all(
			doctype,
			filters=filters,
			pluck="name",
			order_by="name asc",
			limit_start=start,
			limit_page_length=CANDIDATE_PAGE_SIZE,
		)
		yield from names
		if len(names) < CANDIDATE_PAGE_SIZE:
			return
		start += CANDIDATE_PAGE_SIZE


def get_payment_entry_side(bt: dict) -> tuple[dict, str] | None:
	"""Return Payment Entry filters for the transaction's bank-account side and its amount prefix."""
	account = bt.get("bank_gl_account")
	if not account:
		return None
	if flt(bt.get("deposit")) > 0:
		return {"payment_type": ["in", ["Receive", "Internal Transfer"]], "paid_to": account}, "received"
	if flt(bt.get("withdrawal")) > 0:
		return {"payment_type": ["in", ["Pay", "Internal Transfer"]], "paid_from": account}, "paid"
	return None


def validate_counterparty_permission(
	counterparty_doctype: str, counterparty_name: str, has_read_permission: bool
) -> bool:
	"""Return whether an IBAN counterparty can be disclosed."""
	return bool(
		counterparty_doctype in ("Customer", "Supplier") and counterparty_name and has_read_permission
	)


def get_target_document_amount(doctype: str, document: dict, *, incoming: bool | None = None) -> float:
	"""Return the reconciliation amount; Payment Entry uses only the bank-account side."""
	if doctype in ("Sales Invoice", "Purchase Invoice"):
		# The remaining balance, not the original total, is what a bank payment settles.
		return flt(document.get("outstanding_amount"))
	if doctype == "Payment Entry":
		if incoming is None:
			return 0.0
		return flt(document.get("received_amount_after_tax" if incoming else "paid_amount_after_tax"))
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


def _regex_risk(parsed) -> tuple[bool, str | None]:
	"""Return (can repeat or vary in width, unsafe reason) for a parsed sub-pattern."""
	variable = False
	for op, av in parsed:
		if op in _FORBIDDEN_OPS:
			return True, _("Geri referans ve bakış (lookaround) ifadeleri desteklenmez.")
		if op in _REPEAT_OPS:
			low, high, item = av
			# Repeating an empty-width body (`(?:^){N}`, `(?:a{0}){N}`) does work proportional to N.
			if high > 1 and item.getwidth()[0] == 0:
				return True, _("Boş eşleşebilen ifadeler tekrarlanamaz.")
			inner_variable, reason = _regex_risk(item)
			if reason:
				return True, reason
			if inner_variable and high > 1:
				return True, _("İç içe veya değişken uzunluklu tekrarlar desteklenmez.")
			variable = variable or low != high or inner_variable
		elif op == sre_constants.SUBPATTERN:
			inner_variable, reason = _regex_risk(av[-1])
			if reason:
				return True, reason
			variable = variable or inner_variable
		elif op == sre_constants.BRANCH:
			for branch in av[1]:
				inner_variable, reason = _regex_risk(branch)
				if reason:
					return True, reason
			variable = True
		elif op == _ATOMIC_GROUP:
			inner_variable, reason = _regex_risk(av)
			if reason:
				return True, reason
			variable = variable or inner_variable
	return variable, None


def unsafe_regex_reason(pattern: str | None) -> str | None:
	"""Return why a rule pattern may backtrack catastrophically, or None for an accepted pattern.

	Accepted patterns have no back-references or lookarounds, never repeat a group that itself
	repeats or alternates, and contain at most two unbounded/variable repeats overall.
	"""
	pattern = pattern or ""
	if len(pattern) > MAX_REGEX_LENGTH:
		return _("Regex deseni {0} karakteri geçemez.").format(MAX_REGEX_LENGTH)
	try:
		parsed = sre_parse.parse(pattern)
	# Repeat counts beyond MAXREPEAT raise OverflowError rather than re.error.
	except (re.error, OverflowError) as error:
		return _("Geçersiz regex deseni: {0}").format(str(error))
	_variable, reason = _regex_risk(parsed)
	if reason:
		return reason
	if _count_variable_repeats(parsed) > MAX_VARIABLE_REPEATS:
		return _("Regex deseninde en fazla {0} değişken uzunluklu tekrar kullanılabilir.").format(
			MAX_VARIABLE_REPEATS
		)
	# Concatenated ambiguous alternatives backtrack exponentially even without repetition.
	if _count_alternations(parsed) > MAX_ALTERNATIONS:
		return _("Regex deseninde en fazla {0} alternatif grup (|) kullanılabilir.").format(MAX_ALTERNATIONS)
	return None


def _count_alternations(parsed) -> int:
	count = 0
	for op, av in parsed:
		if op == sre_constants.BRANCH:
			count += 1 + sum(_count_alternations(branch) for branch in av[1])
		elif op in _REPEAT_OPS:
			count += _count_alternations(av[2])
		elif op == sre_constants.SUBPATTERN:
			count += _count_alternations(av[-1])
		elif op == _ATOMIC_GROUP:
			count += _count_alternations(av)
	return count


def _count_variable_repeats(parsed) -> int:
	count = 0
	for op, av in parsed:
		if op in _REPEAT_OPS:
			count += (av[0] != av[1]) + _count_variable_repeats(av[2])
		elif op == sre_constants.SUBPATTERN:
			count += _count_variable_repeats(av[-1])
		elif op == _ATOMIC_GROUP:
			count += _count_variable_repeats(av)
		elif op == sre_constants.BRANCH:
			count += sum(_count_variable_repeats(branch) for branch in av[1])
	return count


def validate_rule_constraints(
	rule_type: str, pattern: str | None, amount_tolerance: float, date_tolerance: int
) -> None:
	"""Validate untrusted rule inputs before they can reach matching logic."""
	if amount_tolerance < 0 or date_tolerance < 0:
		raise frappe.ValidationError(_("Tutar ve tarih toleransları negatif olamaz."))
	if rule_type == "regex" and (reason := unsafe_regex_reason(pattern)):
		raise frappe.ValidationError(reason)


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
	# Like bank_reconciliation_tool.check_matching, only the unreconciled balance is matched.
	remaining = flt(bt.unallocated_amount)
	if bt.docstatus == 2 or remaining <= 0:
		return {"rule": None, "match": None}
	incoming = flt(bt.deposit) > flt(bt.withdrawal)
	deposit, withdrawal = (remaining, 0.0) if incoming else (0.0, remaining)
	if not bt.bank_account:
		return {"rule": None, "match": None}
	bank_account = frappe.get_doc("Bank Account", bt.bank_account)
	bank_account.check_permission("read")
	company = bank_account.company
	bank_gl_account = bank_account.account
	# Only company accounts are validated to a company and its bank GL account; without both, filters vanish.
	if not (bank_account.is_company_account and company and bank_gl_account):
		return {"rule": None, "match": None}

	transaction = {
		"description": bt.description or "",
		"amount": deposit or -withdrawal,
		"date": str(bt.date),
		"deposit": deposit,
		"withdrawal": withdrawal,
		"iban": bt.bank_party_iban or "",
		"bank_party_name": bt.bank_party_name or "",
		"company": company,
		"bank_gl_account": bank_gl_account,
		"currency": bt.currency,
		"party_type": bt.party_type,
		"party": bt.party,
	}

	rules = frappe.db.get_all(
		"TR Mutabakat Kurali",
		filters={"aktif": 1},
		fields=["name", "kural_tipi", "oncelik"],
		order_by="oncelik ASC",
	)

	for rule_info in rules:
		# Hidden rules must neither run nor reveal their names.
		if not frappe.has_permission("TR Mutabakat Kurali", "read", doc=rule_info.name):
			continue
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
			"aciklama_desen": DEFAULT_INVOICE_PATTERN,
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
	# Upgrade only an untouched shipped pattern; customized rules are left as they are.
	if (
		frappe.db.get_value("TR Mutabakat Kurali", "Fatura No Regex", "aciklama_desen")
		== LEGACY_INVOICE_PATTERN
	):
		frappe.db.set_value(
			"TR Mutabakat Kurali", "Fatura No Regex", "aciklama_desen", DEFAULT_INVOICE_PATTERN
		)

	return count
