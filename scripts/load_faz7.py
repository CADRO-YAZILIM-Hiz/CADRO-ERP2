import json

import frappe

# Once alt tablo (child table) doctype'lari olustur
child_first = [
	("TR Banka Formati Kolon", "tr_banka_formati_kolon"),
]
parent_next = [
	("TR Banka Formati", "tr_banka_formati"),
	("TR Mutabakat Kurali", "tr_mutabakat_kurali"),
]

for name, dirname in child_first + parent_next:
	path = f"/home/frappe/cadro-data/frappe-bench/apps/erpnext/erpnext/regional/turkey/doctype/{dirname}/{dirname}.json"
	with open(path, "rb") as f:
		data = json.loads(f.read())
	if not frappe.db.exists("DocType", data["name"]):
		doc = frappe.get_doc(data)
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
		print(f"Created: {name}")
	else:
		print(f"Exists: {name}")

print("Done")
