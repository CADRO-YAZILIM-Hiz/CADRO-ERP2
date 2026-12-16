from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

import frappe

CENT = Decimal("0.01")


def _money(value: object) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _positive(value: object, label: str) -> Decimal:
    amount = _money(value)
    if amount < 0:
        frappe.throw(frappe._("{0} negatif olamaz.").format(label), frappe.ValidationError)
    return amount


def calculate_allocated_costs(
    items: list[dict],
    navlun: object,
    sigorta: object,
    ardiye: object,
    diger_masraflar: object,
    method: str = "Esit",
) -> list[dict[str, float]]:
    if not items:
        return []
    costs = {
        "navlun_payi": _positive(navlun, "Navlun"),
        "sigorta_payi": _positive(sigorta, "Sigorta"),
        "ardiye_payi": _positive(ardiye, "Ardiye"),
        "diger_masraflar_payi": _positive(diger_masraflar, "Diğer masraflar"),
    }
    values: list[Decimal] = []
    for item in items:
        mal_bedeli = _positive(item.get("mal_bedeli"), "Mal bedeli")
        miktar = _positive(item.get("miktar", 1), "Miktar")
        agirlik = _positive(item.get("agirlik"), "Ağırlık")
        if miktar == 0:
            frappe.throw(frappe._("Miktar sıfır olamaz."), frappe.ValidationError)
        if method == "Esit":
            values.append(Decimal("1"))
        elif method == "Mal Bedeli Oranı":
            values.append(mal_bedeli)
        elif method == "Ağırlık Oranı":
            values.append(agirlik)
        else:
            frappe.throw(frappe._("Geçersiz maliyet dağıtım yöntemi."), frappe.ValidationError)
    if sum(values, Decimal("0")) <= 0:
        frappe.throw(frappe._("Maliyet dağıtımı için toplam dağıtım anahtarı sıfır olamaz."), frappe.ValidationError)

    result: list[dict[str, float]] = []
    for index, item in enumerate(items):
        row = {
            "mal_bedeli": float(_positive(item.get("mal_bedeli"), "Mal bedeli")),
            "navlun_payi": 0.0,
            "sigorta_payi": 0.0,
            "ardiye_payi": 0.0,
            "diger_masraflar_payi": 0.0,
        }
        for field, total in costs.items():
            if index == len(items) - 1:
                allocated = total - sum(Decimal(str(previous[field])) for previous in result)
            else:
                allocated = (total * values[index] / sum(values, Decimal("0"))).quantize(CENT, rounding=ROUND_HALF_UP)
            row[field] = float(allocated)
        row["toplam_maliyet"] = float(
            _money(row["mal_bedeli"])
            + sum(_money(row[field]) for field in costs)
        )
        result.append(row)
    return result
