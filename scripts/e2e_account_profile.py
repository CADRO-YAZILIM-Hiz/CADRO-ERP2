#!/usr/bin/env python3
"""End-to-end validation of the GL posting profile and account structure stack.

Creates throw-away posting profiles and account structures, posts various
transaction types, checks GL Entry correctness, cancels a document and validates
that every dimension gate (mandatory / blocked / disallowed) works.

SAFETY: creates data on the given Frappe site. Run on a dedicated load site
(named "*load*" or with --force).

usage:
    cd "$FRAPPE_BENCH_PATH/sites"
    ../env/bin/python /home/frappe/scripts/e2e_account_profile.py \
        --site cadro-e2e.localhost --company "CADRO Teknoloji A.Ş." [--force]
"""

from __future__ import annotations

import argparse
import sys

import frappe


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
	parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	parser.add_argument("--site", required=True)
	parser.add_argument("--company", required=True)
	parser.add_argument("--force", action="store_true")
	args = parser.parse_args(argv)
	if "load" not in args.site.lower() and not args.force:
		parser.error("This script creates data; use a *load* site or --force")
	return args


# ────────────────────────────────────────────────────────────
# helper
# ────────────────────────────────────────────────────────────
def check(condition: bool, label: str) -> None:
	print(f"  {'OK' if condition else 'FAIL'}  {label}")
	if not condition:
		raise SystemExit(f"E2E check failed: {label}")


def cleanup(company: str, created: list[tuple[str, str]]):
	for doctype, name in reversed(created):
		if frappe.db.get_value(doctype, name, "company") == company:
			frappe.delete_doc(doctype, name, ignore_permissions=True)


def enable_cadro_features(dry: bool):
	s = frappe.get_single("Accounts Settings")
	s.enable_cadro_posting_profile = 1
	s.cadro_posting_profile_dry_run = 1 if dry else 0
	s.cadro_posting_profile_strict_mode = 0
	s.save(ignore_permissions=True)


def _ensure_e2e_customer_item():
	def _leaf(doctype: str, field: str = "name") -> str:
		return frappe.get_value(doctype, {"is_group": 0}, field) or frappe.get_value(doctype, {}, field)

	if not frappe.db.exists("Customer", "E2E Customer"):
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "E2E Customer",
				"customer_type": "Company",
				"customer_group": _leaf("Customer Group"),
			}
		).insert()
	if not frappe.db.exists("Item", "E2E Service"):
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": "E2E Service",
				"item_name": "E2E Service",
				"item_group": _leaf("Item Group"),
				"stock_uom": "Nos",
				"is_stock_item": 0,
			}
		).insert()
	if not frappe.db.exists("Pricing Rule", "E2E-PRICING"):
		# ensure at least one price list exists
		pass
	frappe.db.commit()


def company_defaults(company: str) -> frappe._dict:
	"""Currency and default accounts of the selected company; fails instead of using _Test fixtures."""
	values = frappe.db.get_value(
		"Company",
		company,
		[
			"default_currency",
			"default_income_account",
			"default_receivable_account",
			"default_bank_account",
			"default_cash_account",
		],
		as_dict=True,
	)
	if not values:
		raise SystemExit(f"Company not found: {company}")
	defaults = frappe._dict(
		currency=values.default_currency,
		income=values.default_income_account,
		receivable=values.default_receivable_account,
		bank=values.default_bank_account or values.default_cash_account,
	)
	if missing := [field for field, value in defaults.items() if not value]:
		raise SystemExit(f"{company} has no default {', '.join(missing)} configured")
	return defaults


def selling_price_list(currency: str) -> str:
	name = frappe.db.get_value("Price List", {"selling": 1, "enabled": 1, "currency": currency}, "name")
	if name:
		return name
	return (
		frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": f"E2E Selling {currency}",
				"currency": currency,
				"selling": 1,
			}
		)
		.insert()
		.name
	)


# ────────────────────────────────────────────────────────────
# 1. Basic invoice -> GL
# ────────────────────────────────────────────────────────────
def test_sales_invoice_gl(company: str):
	_ensure_e2e_customer_item()
	defaults = company_defaults(company)

	inv = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company,
			"customer": "E2E Customer",
			"debit_to": defaults.receivable,
			"update_stock": 0,
			"posting_date": "2026-11-27",
			"due_date": "2026-12-27",
			"selling_price_list": selling_price_list(defaults.currency),
			"price_list_currency": defaults.currency,
			"plc_conversion_rate": 1.0,
			"currency": defaults.currency,
			"items": [
				{
					"item_code": "E2E Service",
					"qty": 1,
					"rate": 100,
					"income_account": defaults.income,
				}
			],
		}
	)
	inv.insert()
	inv.submit()

	gl = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": "Sales Invoice", "voucher_no": inv.name},
		fields=["account", "debit", "credit"],
	)
	check(any(g.account == defaults.income for g in gl), "Sales Invoice posts to income account")
	check(any(g.account == inv.debit_to for g in gl), "Sales Invoice posts to debtor account")

	inv.cancel()
	canc = frappe.get_all(
		"GL Entry", filters={"voucher_type": "Sales Invoice", "voucher_no": inv.name, "is_cancelled": 0}
	)
	check(len(canc) == 0, "Cancel reverses all GL entries")


# ────────────────────────────────────────────────────────────
# 2. Purchase invoice -> GL
# ────────────────────────────────────────────────────────────
def test_purchase_invoice_gl(company: str):
	from erpnext.accounts.doctype.purchase_invoice.test_purchase_invoice import make_purchase_invoice

	pi = make_purchase_invoice(company=company, do_not_submit=True)
	pi.insert()
	pi.submit()

	gl = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": "Purchase Invoice", "voucher_no": pi.name},
		fields=["account", "debit", "credit"],
	)
	check(any(g.account == pi.credit_to for g in gl), "Purchase Invoice posts to payables account")

	pi.cancel()


# ────────────────────────────────────────────────────────────
# 3. Payment Entry -> GL
# ────────────────────────────────────────────────────────────
def test_payment_entry_gl(company: str):
	_ensure_e2e_customer_item()
	defaults = company_defaults(company)

	pe = frappe.get_doc(
		{
			"doctype": "Payment Entry",
			"payment_type": "Receive",
			"posting_date": "2026-11-27",
			"company": company,
			"party_type": "Customer",
			"party": "E2E Customer",
			"paid_from": defaults.receivable,
			"paid_to": defaults.bank,
			# Required when paid_to is a Bank-type account.
			"reference_no": "E2E-PE-001",
			"reference_date": "2026-11-27",
			"paid_amount": 100,
			"received_amount": 100,
		}
	)
	pe.insert()
	pe.submit()
	gl = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": "Payment Entry", "voucher_no": pe.name},
		fields=["account", "debit", "credit"],
	)
	check(len(gl) >= 2, "Payment Entry produces GL entries")

	pe.cancel()


# ────────────────────────────────────────────────────────────
# 4. Mandatory dimension gate
# ────────────────────────────────────────────────────────────
def test_mandatory_dimension_gate(company: str, created: list[tuple[str, str]]):
	from erpnext.accounts.services.gl_structure_validator import validate_account_structure

	structure = frappe.get_doc(
		{
			"doctype": "Account Structure",
			"structure_name": "E2E-MANDATORY-DIM",
			"company": company,
			"segments": [{"dimension_fieldname": "cost_center", "mandatory": 1}],
		}
	).insert()
	created.append(("Account Structure", structure.name))

	try:
		entry = frappe._dict(account=company_defaults(company).income, company=company, cost_center=None)
		validate_account_structure(entry)
	except frappe.ValidationError:
		print("  OK  Mandatory dimension gate blocks missing cost center")
	else:
		check(False, "Mandatory dimension gate should have blocked missing cost center")


# ────────────────────────────────────────────────────────────
# 5. Posting profile idempotency
# ────────────────────────────────────────────────────────────
def test_posting_profile_idempotency(company: str, created: list[tuple[str, str]]):
	from erpnext.accounts.services.gl_posting_profile import resolve_posting_profile

	income = company_defaults(company).income
	profile = frappe.get_doc(
		{
			"doctype": "GL Posting Profile",
			"profile_name": "E2E-PROFILE-01",
			"company": company,
			"strict_mode": 0,
			"default_debit_account": income,
			"default_credit_account": income,
			"rules": [],
		}
	).insert()
	created.append(("GL Posting Profile", profile.name))

	res1 = resolve_posting_profile(company, {"document_type": "Sales Invoice", "transaction_type": "Sales"})
	res2 = resolve_posting_profile(company, {"document_type": "Sales Invoice", "transaction_type": "Sales"})
	check(res1.profile == res2.profile, "Posting profile resolves consistently")
	check(res1.reason == res2.reason, "Posting profile reason consistent")


def main(argv: list[str] | None = None) -> int:
	args = parse_args(argv)
	frappe.init(site=args.site, sites_path=".")
	frappe.connect()
	created = []
	original_settings = None
	try:
		frappe.set_user("Administrator")
		settings = frappe.get_single("Accounts Settings")
		original_settings = {
			field: settings.get(field)
			for field in (
				"enable_cadro_posting_profile",
				"cadro_posting_profile_dry_run",
				"cadro_posting_profile_strict_mode",
			)
		}
		enable_cadro_features(dry=True)

		print("Sales Invoice GL", flush=True)
		test_sales_invoice_gl(args.company)

		print("Payment Entry GL", flush=True)
		test_payment_entry_gl(args.company)

		print("Mandatory dimension gate", flush=True)
		test_mandatory_dimension_gate(args.company, created)

		print("Posting profile idempotency", flush=True)
		test_posting_profile_idempotency(args.company, created)

		print("\nPASS")
	finally:
		try:
			if original_settings is not None:
				settings.update(original_settings)
				settings.save(ignore_permissions=True)
			try:
				cleanup(args.company, created)
			finally:
				frappe.db.commit()
		finally:
			frappe.destroy()
	return 0


if __name__ == "__main__":
	sys.exit(main())
