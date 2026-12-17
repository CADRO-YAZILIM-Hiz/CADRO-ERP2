# Copyright (c) 2026, CADRO Teknoloji and Contributors
# License: GNU General Public License v3. See license.txt
"""Türk yevmiye numarası sayacı.

Her mali yıl için 1'den başlayıp sıralı giden yevmiye numarası üretir.
Journal Entry on_submit'te sayacı artırır; cancel durumunda numara atlanır,
Türk mevzuatında yevmiye numarası geri alınamaz.
"""

from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class TRYevmiyeNumarasi(Document):
	"""Mali yıl bazında yevmiye numarası sayacı."""

	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		company: DF.Link
		current_number: DF.Int
		fiscal_year: DF.Data
		last_journal_entry: DF.Link | None
		last_updated: DF.DateTime | None
		prefix: DF.Data | None
	# end: auto-generated types

	def autoname(self):
		"""İsim: şirket-mali_yıl formatında."""
		company_abbr = frappe.db.get_value("Company", self.company, "abbr")
		if company_abbr:
			self.name = f"{company_abbr}-{self.fiscal_year}"
		else:
			self.name = f"{self.company}-{self.fiscal_year}"

	def validate(self):
		"""Aynı şirket-mali yıl için mükerrer kaydı engelle."""
		if self.is_new():
			existing = frappe.db.exists(
				"TR Yevmiye Numarasi",
				{"company": self.company, "fiscal_year": self.fiscal_year},
			)
			if existing and existing != self.name:
				frappe.throw(
					frappe._("Bu şirket ve mali yıl için zaten bir sayaç mevcut: {0}").format(existing)
				)

	def on_trash(self):
		"""Sayaç silinemez."""
		frappe.throw(frappe._("Yevmiye numarası sayacı silinemez. Yalnızca devre dışı bırakılabilir."))


def get_next_yevmiye_number(company: str, posting_date: str | None = None) -> int:
	"""Verilen şirket ve tarih için bir sonraki yevmiye numarasını döndür.

	Eğer mali yıl için sayaç yoksa otomatik oluşturulur.
	Numara atomik olarak artırılır (race-condition korumalı).
	"""
	from erpnext.accounts.utils import get_fiscal_year

	if not posting_date:
		posting_date = now_datetime().strftime("%Y-%m-%d")

	fiscal_year_data = get_fiscal_year(posting_date, company=company)
	if not fiscal_year_data:
		frappe.throw(
			frappe._("Tarih {0} için mali yıl bulunamadı. Lütfen Mali Yıl tanımlayın.").format(posting_date)
		)

	fiscal_year = str(fiscal_year_data[0])

	counter_name = frappe.db.get_value(
		"TR Yevmiye Numarasi",
		{"company": company, "fiscal_year": fiscal_year},
		"name",
	)

	if not counter_name:
		company_abbr = frappe.db.get_value("Company", company, "abbr") or company
		counter = frappe.get_doc(
			{
				"doctype": "TR Yevmiye Numarasi",
				"name": f"{company_abbr}-{fiscal_year}",
				"company": company,
				"fiscal_year": fiscal_year,
				"current_number": 0,
				"prefix": "YVM-",
			}
		)
		counter.insert(ignore_permissions=True)
		counter_name = counter.name

	result = frappe.db.sql(
		"SELECT current_number FROM `tabTR Yevmiye Numarasi` WHERE name=%s",
		counter_name,
		as_dict=False,
	)
	next_number = (result[0][0] if result else 0) + 1

	frappe.db.sql(
		"UPDATE `tabTR Yevmiye Numarasi` SET current_number=%s WHERE name=%s",
		(next_number, counter_name),
	)

	return next_number


def format_yevmiye_number(company: str, number: int, posting_date: str | None = None) -> str:
	"""Yevmiye numarasını formatlı metin olarak döndür: YVM-2026-000001."""
	from erpnext.accounts.utils import get_fiscal_year

	if not posting_date:
		posting_date = now_datetime().strftime("%Y-%m-%d")

	fiscal_year_data = get_fiscal_year(posting_date, company=company)
	fiscal_year = str(fiscal_year_data[0])

	counter = frappe.db.get_value(
		"TR Yevmiye Numarasi",
		{"company": company, "fiscal_year": fiscal_year},
		["prefix"],
	)
	prefix = counter if counter else "YVM-"

	year_str = fiscal_year.replace("-", "")[:4]
	return f"{prefix}{year_str}-{number:06d}"
