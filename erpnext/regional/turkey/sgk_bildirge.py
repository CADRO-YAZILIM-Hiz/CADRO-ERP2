"""SGK draft declaration payload and XML rendering.

This module only creates a deterministic draft document. It never sends data to
SGK or any external endpoint.
"""

from __future__ import annotations

from xml.etree.ElementTree import Element, SubElement, tostring

import frappe
from frappe.utils import flt


class SgkBildirgeError(ValueError):
    """Raised when a bordro cannot be represented in a SGK draft."""


def build_bulk_sgk_bildirge_payload(company: str, period: str) -> dict:
    """Build a multi-employee SGK draft for one company and YYYY-MM period."""
    if (
        not period
        or len(period) != 7
        or period[4] != "-"
        or not period[:4].isdigit()
        or not period[5:].isdigit()
        or not 1 <= int(period[5:]) <= 12
    ):
        raise SgkBildirgeError("SGK bildirge dönemi YYYY-MM biçiminde olmalıdır.")
    if not frappe.db.exists("Company", company):
        raise SgkBildirgeError("Şirket bulunamadı.")
    if not frappe.has_permission("Company", "read", doc=company):
        raise SgkBildirgeError("Bu şirketin SGK bildirgesini okumaya yetkiniz yok.")
    import calendar

    month = int(period[5:])
    last_day = calendar.monthrange(int(period[:4]), month)[1]
    bordro_names = frappe.get_all(
        "TR Bordro",
        filters={"docstatus": 1, "donem": ["between", [f"{period}-01", f"{period}-{last_day:02d}"]]},
        pluck="name",
    )
    employees = []
    for name in bordro_names:
        bordro = frappe.get_doc("TR Bordro", name)
        if bordro._get_company() != company:
            continue
        payload = build_sgk_bildirge_payload(name)
        employees.extend(payload["employees"])
    if not employees:
        raise SgkBildirgeError("Dönem için onaylanmış SGK bordrosu bulunamadı.")
    return {
        "company": company,
        "period": period,
        "employees": employees,
        "totals": {
            "days": sum(employee["days"] for employee in employees),
            "gross": flt(sum(employee["gross"] for employee in employees), 2),
            "sgk_base": flt(sum(employee["sgk_base"] for employee in employees), 2),
            "employee_premium": flt(sum(employee["employee_premium"] for employee in employees), 2),
            "employer_premium": flt(sum(employee["employer_premium"] for employee in employees), 2),
        },
    }


def build_sgk_bildirge_payload(bordro_name: str) -> dict:
    """Build a draft payload from one submitted TR Bordro."""
    if not frappe.db.exists("TR Bordro", bordro_name):
        raise SgkBildirgeError("Bordro bulunamadı.")
    bordro = frappe.get_doc("TR Bordro", bordro_name)
    if not frappe.has_permission("TR Bordro", "read", doc=bordro):
        raise SgkBildirgeError("Bu bordronun SGK bildirgesini okumaya yetkiniz yok.")
    if bordro.docstatus != 1:
        raise SgkBildirgeError("SGK bildirgesi yalnızca onaylanmış bordrodan üretilebilir.")
    personel = frappe.get_doc("TR Personel", bordro.personel)
    if not personel.sgk_no:
        raise SgkBildirgeError("Personelin SGK sicil numarası eksik.")
    company = personel.company or bordro._get_company()
    return {
        "company": company,
        "period": str(bordro.donem)[:7],
        "employees": [
            {
                "sgk_no": personel.sgk_no,
                "name": personel.ad_soyad,
                "days": int(bordro.calisma_gunu or 0),
                "gross": flt(bordro._get_donem_brutu(), 2),
                "sgk_base": flt(bordro.sgk_matrah, 2),
                "employee_premium": flt(bordro.sgk_iscı_payi, 2),
                "employer_premium": flt(bordro.sgk_primi_toplam - bordro.sgk_iscı_payi, 2),
            }
        ],
    }


def render_sgk_xml(payload: dict) -> str:
    """Render a draft SGK XML without performing network I/O."""
    if not payload.get("company") or not payload.get("period"):
        raise SgkBildirgeError("SGK XML şirket ve dönem bilgisi içermelidir.")
    for employee in payload.get("employees", []):
        for key in ("days", "gross", "sgk_base", "employee_premium", "employer_premium"):
            if float(employee.get(key, 0)) < 0:
                raise SgkBildirgeError(f"SGK XML alanı negatif olamaz: {key}")
    root = Element("sgk_bildirge", {"period": str(payload["period"])})
    SubElement(root, "company").text = str(payload["company"])
    employees = SubElement(root, "employees")
    for employee in payload.get("employees", []):
        node = SubElement(employees, "employee")
        for key in ("sgk_no", "name", "days", "gross", "sgk_base", "employee_premium", "employer_premium"):
            SubElement(node, key).text = str(employee.get(key, ""))
    if payload.get("totals"):
        totals = SubElement(root, "totals")
        for key, value in payload["totals"].items():
            SubElement(totals, key).text = str(value)
    return tostring(root, encoding="unicode")
