# Faz 9 SGK, İzin ve Puantaj Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** TR Bordro verisinden mevzuat iddiası taşımayan doğrulanabilir SGK bildirge taslağı/XML’i üretmek ve TR İzin akışını puantaj günlerine güvenli biçimde bağlamak.

**Architecture:** SGK üretimi `sgk_bildirge.py` içinde saf veri dönüşümü olarak tutulur; kayıt/submit yapmaz ve “resmî e-Bildirge gönderimi” yapmaz. İzin/puantaj mevcut `TR İzin` ve `TR Bordro.calisma_gunu` alanları üzerinden kalır; tarih ve onay durumları server-side doğrulanır.

**Tech Stack:** Python 3.14, Frappe/ERPNext 17, XML stdlib, Bench integration tests.

**Spec:** `docs/superpowers/specs/2026-12-06-faz-9-ik-bordro-tasarimi.md`

## Global Constraints

- HRMS REST API entegrasyonu bu fazda kapsam dışıdır.
- Gerçek çalışan, TC, IBAN veya SGK verisi kullanılmayacak.
- 2026 SGK oranları SMMM onayı olmadan resmî uyumluluk olarak ilan edilmeyecek.
- XML üretimi dış sisteme gönderim yapmayacak.
- Hassas veri loglanmayacak.

## Review Focus

- Eksik SGK sicil numarası XML üretimini reddetmeli.
- Bordro şirketi ile personel şirketi eşleşmeli.
- SGK XML’i deterministik ve XML-escape güvenli olmalı.
- Onaysız/iptal bordro bildirgeye dahil edilmemeli.
- Geçmiş tarihli izin ve onaysız izin puantaj gününü etkilememeli.

### Task 1: SGK pure builder

- Test: `erpnext/regional/turkey/test_sgk_bildirge.py`
- Create: `erpnext/regional/turkey/sgk_bildirge.py`
- Failing tests for valid payload, missing SGK number, non-submitted bordro, XML escaping.
- Implement `build_sgk_bildirge_payload(bordro_name: str) -> dict` and `render_sgk_xml(payload: dict) -> str`.
- Run Bench tests.

### Task 2: Leave and payroll attendance boundary

- Modify: `erpnext/regional/turkey/doctype/tr_izin/tr_izin.py`
- Test: `erpnext/regional/turkey/test_ik_izin.py`
- Add approved-leave day helper that counts only approved/used records in the payroll period.
- Ensure rejected/draft/cancelled records are excluded.
- Run focused Bench tests.

### Task 3: Gate report

- Modify: `docs/governance/phase-9-gate.md`
- Record SGK draft/XML scope, no external submission, and leave/attendance evidence.
- Run full Turkey tests and pilot healthcheck.
