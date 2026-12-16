# Faz 9 İK ve Türk Bordro Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** TR Personel/TR Bordro altyapısını güvenli HR/Payroll entegrasyonu için doğrulamak.

**Architecture:** İlk alt faz mevcut TR DocType ve hesap motorunu korur; Employee bağlantısı, izinler, hassas alanlar ve muhasebe idempotency test edilir. HRMS/Salary Slip entegrasyonu ayrı karar ve bağımlılık olarak ele alınır.

**Tech Stack:** Python, Frappe/ERPNext DocTypes, MariaDB/PostgreSQL Bench, unittest.

**Spec:** `docs/superpowers/specs/2026-12-06-faz-9-ik-bordro-tasarimi.md`

## Global Constraints

- Gerçek çalışan/TC/IBAN/maaş verisi kullanılmayacak.
- Mevzuat uyumluluğu SMMM onayı olmadan ilan edilmeyecek.
- Hassas kişisel veri loglanmayacak.
- Faz 8 ve ilgisiz dosyalar commit’e alınmayacak.

## Review Focus

- Yetkisiz kullanıcı başka personelin maaş/banka/TC bilgilerini okuyamamalı.
- TR Personel employee bağlantısı başka şirket/department sınırını aşmamalı.
- Aynı personel/dönem bordrosu iki Journal Entry üretmemeli.
- Bordro Journal Entry debit=credit olmalı.
- Onaylanmış bordro değişiklikleri audit/idempotency olmadan değişmemeli.

---

### Task 1: İK/bordro fixture ve izin testleri

**Files:**
- Modify: `erpnext/regional/turkey/test_ik_izin.py`
- Modify: `erpnext/regional/turkey/test_bordro.py`
- Test: temiz Bench sitesi

- [ ] **Step 1: TR Personel alan ve hassas field testlerini yaz**
- [ ] **Step 2: TR Bordro hesap/period/company testlerini yaz**
- [ ] **Step 3: Yetkisiz personel okuma testini yaz**
- [ ] **Step 4: Testleri mevcut kodda çalıştır ve bulguları ayır**

---

### Task 2: Employee bağlantısı ve şirket sınırı

**Files:**
- Modify: `erpnext/regional/turkey/doctype/tr_personel/tr_personel.py` (test kırmızıysa)
- Test: TR Personel/Employee bağlantısı

- [ ] **Step 1: Employee ve TR Personel Company/Department bağlantısını doğrula**
- [ ] **Step 2: Cross-company bağlantıyı reddeden testi yaz**
- [ ] **Step 3: En küçük server-side validation ekle**
- [ ] **Step 4: Pozitif/negatif testleri çalıştır**

---

### Task 3: Bordro muhasebe idempotency

**Files:**
- Modify: `erpnext/regional/turkey/doctype/tr_bordro/tr_bordro.py` (yalnızca test bulgusu varsa)
- Test: `erpnext/regional/turkey/test_bordro.py`

- [ ] **Step 1: Aynı bordro onayının tek Journal Entry ürettiğini test et**
- [ ] **Step 2: Debit=credit ve reference alanlarını doğrula**
- [ ] **Step 3: İptal/reversal akışını test et**
- [ ] **Step 4: MariaDB ve PostgreSQL temiz fixture testlerini çalıştır**

---

### Task 4: Faz 9 raporu ve kararlar

**Files:**
- Create: `docs/governance/phase-9-gate.md`

- [ ] **Step 1: HRMS bağımlılığı ve kurulumu belgeleyerek karar ver**
- [ ] **Step 2: SMMM/mevzuat açıklarını ayır**
- [ ] **Step 3: Test kanıtlarını ve kalan riskleri raporla**
- [ ] **Step 4: Yalnızca Faz 9 dosyalarını commit/push et**
