from __future__ import annotations

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, get_first_day, get_last_day

from erpnext.regional.turkey.kdv_iade import calculate_refund_entitlement, transition_status
from erpnext.regional.turkey.kdv_iade import sum_invoice_vat


class TRKdvIade(Document):
    def validate(self):
        if self.company and self.donem:
            period_start = get_first_day(self.donem)
            period_end = get_last_day(self.donem)
            invoice_rows = frappe.db.sql(
                """
                SELECT docstatus, posting_date, company, total_taxes_and_charges AS vat
                FROM `tabSales Invoice`
                WHERE company = %s AND docstatus = 1
                AND posting_date BETWEEN %s AND %s
                """,
                (self.company, period_start, period_end),
                as_dict=True,
            )
            if invoice_rows:
                self.output_vat = sum_invoice_vat(invoice_rows, self.company, str(self.donem)[:7])
        result = calculate_refund_entitlement(
            self.output_vat,
            self.input_vat,
            self.prior_refunds or 0,
            self.requested_refund,
        )
        self.gross_entitlement = result["gross_entitlement"]
        self.available_entitlement = result["available_entitlement"]
        self.approved_amount = result["approved_amount"]
        if self.approved_amount > self.available_entitlement:
            frappe.throw(_("Onaylanan tutar kullanılabilir hakkı aşamaz."))

    def before_save(self):
        if self.has_value_changed("status") and not self.is_new():
            previous = self.get_db_value("status") or "Taslak"
            self.status = transition_status(previous, self.status)
        if self.status == "Mahsup Edildi" and not self.offset_date:
            frappe.throw(_("Mahsup edilen KDV iadesi için mahsup tarihi gereklidir."))

    def on_update(self):
        if self.status == "Onaylandı" and not self.approved_amount:
            frappe.throw(_("Onaylanan KDV iadesi tutarı sıfır olamaz."))


@frappe.whitelist()
def approve_kdv_iade(name: str) -> None:
    if "Mali Müşavir" not in frappe.get_roles() and "System Manager" not in frappe.get_roles():
        frappe.throw(_("KDV iadesi onayı için Mali Müşavir veya System Manager rolü gereklidir."), frappe.PermissionError)
    doc = frappe.get_doc("TR KDV Iade", name)
    doc.status = transition_status(doc.status, "Onaylandı")
    doc.save(ignore_permissions=True)
