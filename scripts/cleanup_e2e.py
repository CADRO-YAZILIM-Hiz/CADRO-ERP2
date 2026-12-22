#!/usr/bin/env python3
"""Cleanup E2E test company transactions. Run inside container."""
import sys

sys.path.insert(0, "/home/frappe/cadro-data/frappe-bench/apps/frappe")
sys.path.insert(0, "/home/frappe/cadro-data/frappe-bench/apps/erpnext")
sys.path.insert(0, "/home/frappe/cadro-data/frappe-bench/env/lib/python3.14/site-packages")

import frappe

frappe.connect(site="cadro-pilot.localhost")

c = "CADRO E2E Test A.\u015e."
tables = [
	"GL Entry",
	"Stock Ledger Entry",
	"Payment Entry",
	"Purchase Invoice",
	"Sales Invoice",
	"Purchase Receipt",
	"Delivery Note",
	"Sales Order",
	"Purchase Order",
	"Bin",
	"Journal Entry",
]
# TR Yevmiye Numarasi — tüm şirketler için temizle (name çakışması olmasın)
try:
	frappe.db.sql("DELETE FROM `tabTR Yevmiye Numarasi`")
	print("  TR Yevmiye Numarasi: all rows deleted")
except Exception as e:
	print(f"  TR Yevmiye Numarasi: SKIP - {e}")

for t in tables:
	try:
		cnt = frappe.db.sql(f"SELECT COUNT(*) FROM `tab{t}` WHERE company=%s", c)[0][0]
		if cnt > 0:
			frappe.db.sql(f"DELETE FROM `tab{t}` WHERE company=%s", c)
			print(f"  {t}: {cnt} rows deleted")
		else:
			print(f"  {t}: 0 rows")
	except Exception as e:
		print(f"  {t}: SKIP - {e}")

frappe.db.commit()
print("Cleanup DONE")
