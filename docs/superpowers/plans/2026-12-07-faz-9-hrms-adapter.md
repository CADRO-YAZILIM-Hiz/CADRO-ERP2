# Faz 9 HRMS Salary Slip Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** HRMS kurulu olduğunda TR Bordro sonucunu güvenli ve tek yönlü biçimde ERPNext Salary Slip'e aktarılabilir hale getirmek; HRMS yokken mevcut bordro akışını değiştirmemek.

**Architecture:** `erpnext/regional/turkey/payroll_adapter.py` saf adapter sözleşmesini ve HRMS varlık/alan keşfini kapsar. Adapter, mevcut `TR Bordro` belgesinden bir Salary Slip payload'ı üretir; doğrudan Salary Slip kaydetmez. HRMS bulunmadığında açık bir `HRMSNotInstalledError` verir. Böylece HRMS bağımlılığı çekirdek ERPNext koduna yayılmaz.

**Tech Stack:** Python 3.14, Frappe/ERPNext 17, Bench integration tests.

**Spec:** `docs/superpowers/specs/2026-12-06-faz-9-ik-bordro-tasarimi.md`

## Global Constraints

- HRMS kurulmadan üretim bağlantısı yapılmayacak.
- TC kimlik, IBAN ve maaş verileri loglanmayacak.
- Mevcut TR Bordro Journal Entry akışı korunacak.
- Salary Slip'e otomatik insert/submit bu alt fazda yapılmayacak.

## Review Focus

- HRMS uygulaması yokken adapter’ın açık ve güvenli hata vermesi.
- Employee bağlantısı olmayan TR Personel için Salary Slip payload’ının reddedilmesi.
- Bordro şirketi ile Employee şirketi uyuşmazlığının reddedilmesi.
- Salary Slip alanlarının bulunmadığı sürümlerde sessiz veri kaybı olmaması.
- Net ücret ve kesinti değerlerinin yalnızca payload’a aktarılması, loglanmaması.

### Task 1: Adapter contract and tests

**Files:**
- Create: `erpnext/regional/turkey/payroll_adapter.py`
- Test: `erpnext/regional/turkey/test_bordro_hrms_adapter.py`

- [ ] Failing tests for HRMS absence, missing Employee and valid payload mapping.
- [ ] Run Bench module test and verify expected failures.
- [ ] Implement `build_salary_slip_payload(bordro_name: str) -> dict` and `is_hrms_installed() -> bool`.
- [ ] Re-run tests and verify pass.

### Task 2: Decision and gate documentation

**Files:**
- Modify: `docs/governance/phase-9-gate.md`

- [ ] Record that HRMS is not installed in the current Bench.
- [ ] Record adapter scope and deferred Salary Slip persistence.
- [ ] Run targeted tests and pilot healthcheck.
