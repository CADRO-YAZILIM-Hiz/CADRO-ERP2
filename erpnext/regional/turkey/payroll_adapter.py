"""Optional adapter between TR Bordro and the separate HRMS application."""

from __future__ import annotations

import importlib.util


class HRMSNotInstalledError(RuntimeError):
    """Raised when Salary Slip integration is requested without HRMS."""


def is_hrms_installed() -> bool:
    """Return whether the separately distributed Frappe HRMS app is installed."""
    return importlib.util.find_spec("hrms") is not None


def build_salary_slip_payload(bordro_name: str) -> dict:
    """Build a future Salary Slip payload without persisting or logging payroll data."""
    if not is_hrms_installed():
        raise HRMSNotInstalledError("HRMS uygulaması kurulu değil; Salary Slip entegrasyonu etkinleştirilemez.")
    raise NotImplementedError("Salary Slip alan eşlemesi HRMS kurulum sürümü doğrulandıktan sonra uygulanacak.")
