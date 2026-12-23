#!/usr/bin/env python3
"""Delete every transaction of the E2E test company. Run inside container.

Uses ERPNext's Transaction Deletion Record, so child rows, ledger entries and the company's own
TR Yevmiye Numarasi counters go with their documents and other companies are untouched.
"""
import sys

sys.path.insert(0, "/home/frappe/cadro-data/frappe-bench/apps/frappe")
sys.path.insert(0, "/home/frappe/cadro-data/frappe-bench/apps/erpnext")
sys.path.insert(0, "/home/frappe/cadro-data/frappe-bench/env/lib/python3.14/site-packages")

import frappe

frappe.connect(site="cadro-pilot.localhost")
frappe.set_user("Administrator")

c = "CADRO E2E Test A.\u015e."
if not frappe.db.exists("Company", c):
	print(f"Cleanup SKIP: {c} does not exist")
else:
	record = frappe.new_doc("Transaction Deletion Record")
	record.company = c
	# Run every deletion task now instead of through background workers.
	record.process_in_single_transaction = 1
	# insert() fills the doctypes-to-ignore list (masters such as Account); the delete list must follow it.
	record.insert()
	record.generate_to_delete_list()
	record.submit()
	frappe.db.commit()
	status = frappe.db.get_value(record.doctype, record.name, "status")
	print(f"Cleanup DONE: {record.name} ({status})")
	if status != "Completed":
		sys.exit(1)
