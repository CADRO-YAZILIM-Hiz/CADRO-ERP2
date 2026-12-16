"""Foreign currency valuation calculations for Turkish accounting."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

import frappe
from frappe import _


class DovizDegerlemeError(ValueError):
    """Raised when an exchange valuation input is invalid."""


def validate_exchange_submit_permission(roles: list[str] | None = None) -> bool:
    roles = roles or frappe.get_roles(frappe.session.user)
    return bool({"Mali Müşavir", "System Manager"}.intersection(roles))


def _money(value: float | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _rate(value: float | int) -> Decimal:
    """Keep the full exchange-rate precision; only TL amounts are rounded."""
    return Decimal(str(value))


def calculate_exchange_difference(
    foreign_amount: float | int,
    historical_rate: float | int,
    valuation_rate: float | int,
) -> dict[str, float | str]:
    """Calculate historical TL, valuation TL and gain/loss direction."""
    amount = _money(foreign_amount)
    old_rate = _rate(historical_rate)
    new_rate = _rate(valuation_rate)
    if amount <= 0 or old_rate <= 0 or new_rate <= 0:
        raise DovizDegerlemeError("Döviz tutarı ve kurlar 0'dan büyük olmalıdır.")
    historical_tl = (amount * old_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    valued_tl = (amount * new_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    difference = valued_tl - historical_tl
    return {
        "historical_tl": float(historical_tl),
        "valued_tl": float(valued_tl),
        "difference": float(difference),
        "direction": "gain" if difference > 0 else "loss" if difference < 0 else "none",
    }


def build_exchange_journal_entry(
    company: str,
    valuation: dict,
    gain_account: str | None,
    loss_account: str | None,
    position_account: str | None,
    posting_date: str | None = None,
):
    """Build a balanced Journal Entry for an exchange valuation difference."""
    difference = _money(valuation.get("difference", 0))
    if difference == 0:
        raise DovizDegerlemeError("Kur farkı sıfır olduğu için muhasebe kaydı oluşturulamaz.")
    account = gain_account if difference > 0 else loss_account
    if not company or not account or not position_account:
        raise DovizDegerlemeError("Kur farkı muhasebesi için şirket ve hesap gereklidir.")
    if account == position_account:
        raise DovizDegerlemeError("Kur farkı hesabı ile döviz pozisyon hesabı farklı olmalıdır.")
    je = frappe.new_doc("Journal Entry")
    je.company = company
    je.posting_date = posting_date or frappe.utils.today()
    if difference > 0:
        je.append("accounts", {"account": account, "credit_in_account_currency": float(difference)})
        je.append("accounts", {"account": position_account, "debit_in_account_currency": float(difference)})
    else:
        je.append("accounts", {"account": account, "debit_in_account_currency": float(abs(difference))})
        je.append("accounts", {"account": position_account, "credit_in_account_currency": float(abs(difference))})
    return je
