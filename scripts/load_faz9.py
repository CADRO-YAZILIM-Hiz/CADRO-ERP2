import json

import frappe

for name, dirname in [
	("TR Personel", "tr_personel"),
	("TR Bordro", "tr_bordro"),
	("TR Izin", "tr_izin"),
]:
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
