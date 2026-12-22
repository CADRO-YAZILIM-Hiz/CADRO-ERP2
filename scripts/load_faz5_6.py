import json

import frappe

# Load and insert TR Vergi Takvimi doctype
path = "/home/frappe/cadro-data/frappe-bench/apps/erpnext/erpnext/regional/turkey/doctype/tr_vergi_takvimi/tr_vergi_takvimi.json"
with open(path, "rb") as f:
	data = json.loads(f.read())

if not frappe.db.exists("DocType", data["name"]):
	doc = frappe.get_doc(data)
	doc.insert(ignore_permissions=True)
	frappe.db.commit()
	print("TR Vergi Takvimi doctype created")
else:
	print("Already exists")

# Now load print formats
for pf_name, pf_dir in [
	("Sales Invoice VUK Turkish", "sales_invoice_vuk_turkish"),
	("Yevmiye Fisi VUK Turkish", "journal_entry_vuk_turkish"),
]:
	pf_path = f"/home/frappe/cadro-data/frappe-bench/apps/erpnext/erpnext/regional/print_format/{pf_dir}/{pf_dir}.json"
	with open(pf_path, "rb") as f:
		pf_data = json.loads(f.read())

	if not frappe.db.exists("Print Format", pf_data["name"]):
		doc = frappe.get_doc(pf_data)
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
		print(f"Print Format {pf_name} created")
	else:
		print(f"Print Format {pf_name} already exists")

print("Done")
