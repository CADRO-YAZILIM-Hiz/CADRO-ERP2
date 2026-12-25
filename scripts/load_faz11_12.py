import json

import frappe

# Once alt tablo
for name, dirname in [("TR Butce Kalemi", "tr_butce_kalemi")]:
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

# Sonra ana tablolar
for name, dirname in [("TR Butce", "tr_butce"), ("TR Bildirim", "tr_bildirim")]:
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
