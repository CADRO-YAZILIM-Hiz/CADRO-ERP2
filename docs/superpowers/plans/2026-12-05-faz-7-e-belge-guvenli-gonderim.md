# Faz 7 E-Belge Güvenli Gönderim Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `send_einvoice` endpoint'ini gerçek sağlayıcıya bağlanmadan güvenli ve test edilebilir hâle getirmek.

**Architecture:** Frappe server-side permission ve Company kontrolü gönderimden önce uygulanacak. Adapter çağrısı yalnızca doğrulanmış submit edilmiş belge ve izinli kullanıcı için yapılacak; adapter/queue logları idempotent ve sanitize edilmiş kalacak.

**Tech Stack:** Python, Frappe/ERPNext DocType permissions, Turkish e-document contract, unittest/Bench.

**Spec:** `docs/superpowers/specs/2026-12-05-faz-7-e-belge-guvenli-gonderim-tasarimi.md`

## Global Constraints

- Gerçek sağlayıcı endpoint’i veya credential kullanılmayacak.
- Pilot müşteri verisiyle destructive test yapılmayacak.
- Secret/token/ham provider response loglanmayacak.
- Önce kırmızı test, sonra minimal production düzeltmesi.
- Faz 6 dosyaları ve ilgisiz untracked dosyalar commit edilmeyecek.

## Review Focus

- Guest/website user/az yetkili kullanıcı `send_einvoice` çağrısını çalıştıramamalı.
- Kullanıcı başka şirketin Sales Invoice adını bilse bile gönderememeli.
- Draft/cancelled invoice gönderilememeli.
- Aynı invoice ikinci kez adapter’a gitmemeli.
- Adapter exception response içinde secret/traceback/ham payload göstermemeli.

---

### Task 1: Endpoint güvenlik testleri

**Files:**
- Modify: `erpnext/regional/turkey/test_turkey_regional.py`
- Test: taze Bench site ve mock adapter

- [ ] **Step 1: Yetkisiz kullanıcı testlerini yaz**
- [ ] **Step 2: Başka şirket ve draft belge testlerini yaz**
- [ ] **Step 3: Idempotency ve adapter call count testini yaz**
- [ ] **Step 4: Secret/error sanitization testini yaz**
- [ ] **Step 5: Testlerin mevcut kodda kırmızı olduğunu doğrula**

---

### Task 2: Server-side yetki ve Company kontrolleri

**Files:**
- Modify: `erpnext/regional/turkey/e_document_contract.py`

- [ ] **Step 1: Kullanıcı ve belge read/send izinlerini kontrol et**
- [ ] **Step 2: Sales Invoice docstatus ve Company erişimini kontrol et**
- [ ] **Step 3: Tenant/site bağlamını endpoint'e uygula**
- [ ] **Step 4: Negatif ve pozitif testleri yeşile geçir**

---

### Task 3: Adapter ve hata güvenliği

**Files:**
- Modify: `erpnext/regional/turkey/example_adapter.py`
- Modify: `erpnext/regional/turkey/e_document_contract.py`
- Test: adapter contract tests

- [ ] **Step 1: Mock adapter timeout/error senaryolarını test et**
- [ ] **Step 2: Kullanıcıya güvenli hata mesajı döndür**
- [ ] **Step 3: Ham provider response ve credential loglanmadığını doğrula**
- [ ] **Step 4: Idempotent retry davranışını doğrula**

---

### Task 4: Faz 7 doğrulama

**Files:**
- Modify: `docs/governance/phase-4-gate.md` veya Faz 7 kanıt belgesi

- [ ] **Step 1: Türkiye regional/e-belge testlerini çalıştır**
- [ ] **Step 2: Faz 1 banka yetkilendirme testlerini tekrar çalıştır**
- [ ] **Step 3: Snyk/statik güvenlik taramasını çalıştır**
- [ ] **Step 4: Faz 7 kalan sağlayıcı/SMMM kararlarını belgeleyerek raporla**
- [ ] **Step 5: Yalnızca Faz 7 dosyalarını commit/push et**
