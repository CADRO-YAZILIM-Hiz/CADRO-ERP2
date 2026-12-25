#!/usr/bin/env python3
"""Export TR tax reports as JSON fixtures."""
import json
import sys

import frappe

frappe.init(site="cadro-pilot.localhost")
frappe.connect()

report_names = ["TR KDV Beyannamesi", "TR Muhtasar Beyanname"]
outputs = []

for name in report_names:
	try:
		doc = frappe.get_doc("Report", name)
		data = doc.as_dict()
		# Clean metadata fields; `doctype` stays, the fixture importer needs it.
		for k in [
			"owner",
			"creation",
			"modified",
			"modified_by",
			"docstatus",
			"idx",
			"_user_tags",
			"_comments",
			"_assign",
			"_liked_by",
			"__last_sync_on",
			"doctype_to_sync",
		]:
			data.pop(k, None)
		# Convert child tables
		outputs.append(data)
		print(f'OK: {name} ({len(data.get("filters",[]))} filters, {len(data.get("columns",[]))} columns)')
	except Exception as e:
		print(f"ERROR: {name}: {e}", file=sys.stderr)

# Write combined fixtures
with open("/tmp/tr_tax_reports_fixtures.json", "w") as f:
	json.dump(outputs, f, indent=2, ensure_ascii=False, default=str)

frappe.destroy()
print("DONE: /tmp/tr_tax_reports_fixtures.json")
