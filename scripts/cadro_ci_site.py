"""Run from bench/sites with bench Python: SITE verify [--upgrade]."""

import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

import frappe
from frappe.model.base_document import get_controller

MARKER = "CADRO CI synthetic upgrade marker v1"
DOCTYPES = {
	"TR Bordro": {"personel", "donem", "net_ucret", "journal_entry"},
	"TR Stopaj": {"company", "stopaj_tarihi", "stopaj_tutari", "journal_entry"},
	"TR Doviz Takip": {"company", "doviz_kuru", "kur_farki", "journal_entry"},
}
RIGHTS = ("write", "submit", "cancel")
EXPECTED = {
	"System Manager": (1, 1, 1),
	"Mali Müşavir": (1, 1, 1),
	"Muhasebe Uzmanı": (1, 0, 0),
}


def seed_upgrade():
	if frappe.local.site != "test_cadro.localhost":
		raise RuntimeError("CI site required")
	employee = frappe.get_doc(
		{
			"doctype": "TR Personel",
			"ad_soyad": "CADRO CI Upgrade",
			"sicil_no": "CIUPGRADE",
			"tc_kimlik_no": "10000000078",
			"ise_giris_tarihi": "2026-01-01",
			"brut_ucret": 30000,
			"calisma_durumu": "Calisiyor",
		}
	).insert()
	legacy = frappe.get_doc(
		{"doctype": "TR Bordro", "personel": employee.name, "donem": "2026-11-15", "durum": "Taslak"}
	).insert(set_name=f"BORDRO-{employee.name}-2026-12")
	frappe.get_doc(
		{
			"doctype": "ToDo",
			"description": MARKER,
			"reference_type": "TR Bordro",
			"reference_name": legacy.name,
		}
	).insert()


def verify_upgrade():
	name = frappe.db.get_value(
		"ToDo", {"description": MARKER, "reference_type": "TR Bordro"}, "reference_name"
	)
	if not name:
		raise RuntimeError("Upgrade marker missing after migration")
	legacy = frappe.get_doc("TR Bordro", name)
	if name != f"BORDRO-{legacy.personel}-2026-12" or str(legacy.donem) != "2026-11-15":
		raise RuntimeError("Legacy payroll link or period changed")
	if legacy.aktif_donem_anahtari != f"{legacy.personel}|2026-11":
		raise RuntimeError("Legacy payroll period key was not backfilled")
	copy = frappe.copy_doc(legacy, ignore_no_copy=False)
	copy.donem = "2026-11-30"
	try:
		copy.insert()
	except frappe.ValidationError as exc:
		if "aktif bordro" not in str(exc):
			raise
	else:
		raise RuntimeError("Duplicate November payroll accepted")
	december = frappe.copy_doc(legacy, ignore_no_copy=False)
	december.donem = "2026-12-01"
	december.insert()
	if december.name == name or not frappe.db.exists("TR Bordro", name):
		raise RuntimeError("Legacy payroll overwritten")


CONCURRENT_SICIL = "CICONCURRENT"


def _require_ci_site():
	if frappe.local.site != "test_cadro.localhost":
		raise RuntimeError("CI site required")


def seed_concurrency():
	_require_ci_site()
	frappe.get_doc(
		{
			"doctype": "TR Personel",
			"ad_soyad": "CADRO CI Concurrency",
			"sicil_no": CONCURRENT_SICIL,
			"tc_kimlik_no": "10000000214",
			"ise_giris_tarihi": "2026-01-01",
			"brut_ucret": 30000,
			"calisma_durumu": "Calisiyor",
		}
	).insert()


def insert_concurrent_payroll(start_at):
	"""Both workers read first, so their snapshots predate the other's commit."""
	_require_ci_site()
	employee = frappe.db.get_value("TR Personel", {"sicil_no": CONCURRENT_SICIL})
	time.sleep(max(0.0, float(start_at) - time.time()))
	frappe.get_doc(
		{"doctype": "TR Bordro", "personel": employee, "donem": "2026-10-15", "durum": "Taslak"}
	).insert()
	# Hold the transaction so the other worker overlaps it.
	time.sleep(3)


def verify_concurrency():
	_require_ci_site()
	employee = frappe.db.get_value("TR Personel", {"sicil_no": CONCURRENT_SICIL})
	count = frappe.db.count(
		"TR Bordro",
		{"personel": employee, "donem": ["between", ["2026-10-01", "2026-10-31"]], "docstatus": ["!=", 2]},
	)
	if count != 1:
		raise RuntimeError(f"Expected one concurrent payroll, found {count}")


def verify_doctype(doctype):
	slug = frappe.scrub(doctype)
	path = frappe.get_app_path("erpnext", "regional", "turkey", "doctype", slug, f"{slug}.json")
	source = json.loads(Path(path).read_text(encoding="utf-8"))
	meta = frappe.get_meta(doctype, cached=False)
	if meta.name != doctype or meta.module != source["module"] or not meta.is_submittable:
		raise RuntimeError(f"{doctype}: unexpected DocType metadata")

	# Resolve through Frappe's normal Regional shim and check the underlying TR implementation.
	controller = get_controller(doctype)
	if controller.__module__ != f"erpnext.regional.turkey.doctype.{slug}.{slug}":
		raise RuntimeError(f"{doctype}: unexpected controller {controller}")

	columns = set(frappe.db.get_table_columns(doctype))
	required = DOCTYPES[doctype] | {"name", "docstatus"}
	for field in source["fields"]:
		if field["fieldtype"] in {"Column Break", "Section Break", "Tab Break"}:
			continue
		name = field["fieldname"]
		actual = meta.get_field(name)
		if not actual or actual.fieldtype != field["fieldtype"]:
			raise RuntimeError(f"{doctype}.{name}: missing or incorrect field metadata")
		required.add(name)
	if missing := DOCTYPES[doctype] - {field.fieldname for field in meta.fields}:
		raise RuntimeError(f"{doctype}: missing fields {sorted(missing)}")
	if missing := required - columns:
		raise RuntimeError(f"{doctype}: missing physical columns {sorted(missing)}")

	for role, expected in EXPECTED.items():
		rows = [p for p in meta.permissions if p.role == role and not p.permlevel and not p.if_owner]
		if len(rows) != 1 or tuple(int(rows[0].get(key) or 0) for key in RIGHTS) != expected:
			raise RuntimeError(f"{doctype}: incorrect permission metadata for {role}, expected {expected}")


def verify_permissions():
	for role, expected in EXPECTED.items():
		email = f"cadro-ci-{uuid4().hex}@example.com"
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "CADRO CI",
				"enabled": 1,
				"send_welcome_email": 0,
				"roles": [{"role": role}],
			}
		).insert()
		if user.name != email or EXPECTED.keys() & set(frappe.get_roles(email)) != {role}:
			raise RuntimeError(f"Unexpected test user or role assignment for {role}")

		for doctype in DOCTYPES:
			for key, allowed in zip(RIGHTS, expected, strict=True):
				if frappe.has_permission(doctype, key, user=email):
					if not allowed:
						raise RuntimeError(f"{doctype} / {role}: unexpected {key} permission")
				elif allowed:
					raise RuntimeError(f"{doctype} / {role}: missing {key} permission")


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("site", choices=["test_cadro.localhost"])
	commands = parser.add_subparsers(dest="command", required=True)
	commands.add_parser("verify").add_argument("--upgrade", action="store_true")
	args = parser.parse_args()

	frappe.init(site=args.site, sites_path=str(Path.cwd()))
	try:
		frappe.connect()
		try:
			if args.upgrade:
				verify_upgrade()
			for doctype in DOCTYPES:
				verify_doctype(doctype)
			verify_permissions()
		finally:
			# Never persist synthetic users, even on a failed check.
			frappe.db.rollback()
	finally:
		frappe.destroy()
	print(f"CADRO CI {args.command}: OK")


if __name__ == "__main__":
	main()
