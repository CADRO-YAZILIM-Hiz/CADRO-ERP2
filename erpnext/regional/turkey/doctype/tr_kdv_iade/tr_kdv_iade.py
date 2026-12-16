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
                SELECT si.name, si.docstatus, si.posting_date, si.company, si.is_return,
                    COALESCE(SUM(stc.base_tax_amount_after_discount_amount), 0) AS vat
                FROM `tabSales Invoice` si
                INNER JOIN `tabSales Taxes and Charges` stc
                    ON stc.parent = si.name AND stc.parenttype = 'Sales Invoice'
                INNER JOIN `tabAccount` acc ON acc.name = stc.account_head
                WHERE si.company = %s AND si.docstatus = 1
                AND si.posting_date BETWEEN %s AND %s
                AND acc.account_number LIKE '391%%'
                GROUP BY si.name, si.docstatus, si.posting_date, si.company, si.is_return
                """,
                (self.company, period_start, period_end),
                as_dict=True,
            )
            self.output_vat = sum_invoice_vat(invoice_rows, self.company, str(period_start)[:7])
        result = calculate_refund_entitlement(
            self.output_vat or 0,
            self.input_vat,
            self.eligible_refundable_vat or 0,
            self.prior_refunds or 0,
            self.requested_refund,
        )
        self.gross_entitlement = result["gross_entitlement"]
        self.available_entitlement = result["available_entitlement"]
        self.approved_amount = result["approved_amount"]
        if self.approved_amount > self.available_entitlement:
            frappe.throw(_("Onaylanan tutar kullanılabilir hakkı aşamaz."))

    def before_save(self):
        if self.is_new():
            if (self.status or "Taslak") != "Taslak":
                frappe.throw(_("Yeni KDV iadesi kaydı Taslak durumunda oluşturulmalıdır."))
            self.status = "Taslak"
        elif self.has_value_changed("status"):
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
    doc.check_permission("write")
    doc.status = transition_status(doc.status, "Onaylandı")
    doc.save()
