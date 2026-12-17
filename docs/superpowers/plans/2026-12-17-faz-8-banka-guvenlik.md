# Faz 8 Banka Mutabakatı Güvenlik Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Faz 8 banka formatları ve mutabakat kurallarını tenant/account/permission sınırlarında güvenli hale getirmek.

**Architecture:** Mevcut TR Banka Formati ve TR Mutabakat Kurali controller'ları genişletilecek. Eşleşme API'si Bank Transaction üzerindeki Bank Account, company/party scope ve hedef belge read permission kontrollerini uygulayacak. Kurulum fonksiyonları System Manager yetkisiyle sınırlandırılacak.

**Tech Stack:** Python, Frappe/ERPNext, unittest/Bench.

**Spec:** `docs/superpowers/designs/2026-12-17-faz-8-banka-guvenlik.md`

## Global Constraints
- Sentetik test verisi kullanılacak.
- Gerçek banka hesabı veya müşteri ekstresi kullanılmayacak.
- Otomatik finansal kayıt/settlement üretimi yapılmayacak.
- Her adım test cycle ile doğrulanacak.
- Faz 8 dışı dosyalar commit'e alınmayacak.

## Review Focus
- Cross-account kurallar uygulanmamalı.
- Kullanıcı hedef belgesi okuyamıyorsa belge adı/detayı döndürülmemeli.
- Kurulum fonksiyonu System Manager dışına açılmamalı.
- Regex 256 karakter sınırını ve tehlikeli tekrar desenlerini aşmamalı.
- Varsayılan format/kural kurulumu idempotent kalmalı.

---

### Task 1: Cross-account ve hedef belge izin testleri

**Files:**
- Modify: `erpnext/regional/turkey/test_banka_mutabakat.py`
- Modify: `erpnext/regional/turkey/doctype/tr_mutabakat_kurali/tr_mutabakat_kurali.py`

- [ ] Test `apply_matching_rules` another account rule is excluded.
- [ ] Test `_find_document` requires target DocType read permission.
- [ ] Test `_find_by_party_amount` requires target DocType read permission.
- [ ] Implement account filter and read permission checks.
- [ ] Run focused tests.

### Task 2: Kurulum yetkisi ve regex sertleştirme

**Files:**
- Modify: `erpnext/regional/turkey/doctype/tr_banka_formati/tr_banka_formati.py`
- Modify: `erpnext/regional/turkey/doctype/tr_mutabakat_kurali/tr_mutabakat_kurali.py`
- Test: `erpnext/regional/turkey/test_banka_mutabakat.py`

- [ ] Test format/rule setup rejects non-System Manager.
- [ ] Test dangerous regex repetition patterns are rejected.
- [ ] Implement setup permission guards and regex complexity checks.
- [ ] Run focused tests.

### Task 3: 7 format / 5 kural ve güvenlik regresyonu

**Files:**
- Modify: `erpnext/regional/turkey/test_banka_mutabakat.py`
- Test: `erpnext/regional/turkey/test_banka_mutabakat.py`

- [ ] Verify 7 formats and 5 rules idempotently.
- [ ] Verify Turkish column mappings.
- [ ] Verify permission, account and regex regressions.
- [ ] Run clean Bench test module.

### Task 4: Commit and PR

- [ ] Run focused tests and `git diff --check`.
- [ ] Commit only Faz 8 security files.
- [ ] Push branch and open draft PR.
