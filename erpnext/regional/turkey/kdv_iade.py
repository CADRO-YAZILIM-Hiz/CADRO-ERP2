"""Turkish VAT refund entitlement calculations.

This module calculates a draft entitlement only; it does not create a tax
return or submit data to the tax authority.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


class KdvIadeError(ValueError):
    """Raised when VAT refund inputs are invalid."""


def sum_invoice_vat(invoices: list[dict], company: str, period: str) -> float:
    """Sum submitted invoice VAT rows for one company and YYYY-MM period."""
    if not company or len(period) != 7 or period[4] != "-":
        raise KdvIadeError("Şirket ve YYYY-MM dönemi gereklidir.")
    total = 0.0
    for invoice in invoices:
        vat = float(invoice.get("vat", 0))
        if vat < 0:
            raise KdvIadeError("KDV tutarı negatif olamaz.")
        if (
            invoice.get("docstatus") == 1
            and invoice.get("company") == company
            and str(invoice.get("posting_date", ""))[:7] == period
        ):
            total += vat
    return round(total, 2)


STATUS_TRANSITIONS = {
    "Taslak": {"İncelemede", "Reddedildi"},
    "İncelemede": {"Onaylandı", "Reddedildi"},
    "Onaylandı": {"Mahsup Edildi", "Reddedildi"},
    "Mahsup Edildi": set(),
    "Reddedildi": set(),
}


def transition_status(current: str, target: str) -> str:
    """Apply the allowed KDV refund state transition."""
    if target not in STATUS_TRANSITIONS.get(current, set()):
        raise KdvIadeError(f"Geçersiz KDV iade durum geçişi: {current} -> {target}")
    return target


def _money(value: float | int | Decimal) -> Decimal:
    amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount < 0:
        raise KdvIadeError("KDV iade tutarları negatif olamaz.")
    return amount


def calculate_refund_entitlement(
    output_vat: float | int,
    input_vat: float | int,
    prior_refunds: float | int,
    requested_refund: float | int,
) -> dict[str, float]:
    """Calculate gross, available and approved VAT refund amounts."""
    output = _money(output_vat)
    input_amount = _money(input_vat)
    prior = _money(prior_refunds)
    requested = _money(requested_refund)

    gross = max(output - input_amount, Decimal("0.00"))
    available = max(gross - prior, Decimal("0.00"))
    approved = min(requested, available)
    return {
        "gross_entitlement": float(gross),
        "available_entitlement": float(available),
        "approved_amount": float(approved),
    }
