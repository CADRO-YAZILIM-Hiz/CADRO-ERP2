import json

import frappe

for name, dirname in [
	("TR Stopaj", "tr_stopaj"),
	("TR Doviz Takip", "tr_doviz_takip"),
	# Child table of TR Gumruk Beyani; must exist before its parent.
	("TR Gumruk Kalemi", "tr_gumruk_kalemi"),
	("TR Gumruk Beyani", "tr_gumruk_beyani"),
	("TR Denetim Iz Kaydi", "tr_denetim_iz_kaydi"),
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
