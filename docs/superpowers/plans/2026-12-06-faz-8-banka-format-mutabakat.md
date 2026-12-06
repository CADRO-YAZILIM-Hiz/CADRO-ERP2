# Faz 8 Banka Formatı ve Mutabakat Uygulama Planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Varsayılan Türkiye banka formatlarını ve güvenli mutabakat kurallarını temiz Bench ortamında doğrulamak.

**Architecture:** Mevcut DocType ve kurulum fonksiyonları korunacak; önce kurulum idempotency/kolon sözleşmesi testleri, ardından gerçek parser ve mutabakat örnekleri eklenecek. Tenant sınırı Frappe site veritabanı ve kayıt izinleriyle korunacak.

**Tech Stack:** Python, Frappe/ERPNext DocTypes, CSV/XLSX import, unittest/Bench.

**Spec:** `docs/superpowers/specs/2026-12-06-faz-8-banka-format-mutabakat-tasarimi.md`

## Global Constraints

- Gerçek banka hesap bilgisi veya müşteri ekstresi kullanılmayacak.
- Test verileri sentetik Türkçe marker içerecek.
- Default setup idempotent kalacak.
- Finansal kayıtlar test sitesi dışında oluşturulmayacak.
- Faz 7 ve ilgisiz dosyalar commit’e alınmayacak.

## Review Focus

- 7 formatın hepsi yüklenmeli ve zorunlu `date` + amount/deposit+withdrawal alanlarını taşımalı.
- İkinci kurulum duplicate üretmemeli.
- Türkçe Borç/Alacak kolonları doğru debit/credit yönüne dönüşmeli.
- Regex/keyword/IBAN kuralları yanlış belgeyi eşleştirmemeli.
- Otomatik kural sonucu yetki/onay bypass etmemeli.

---

### Task 1: Default format ve kural fixture testleri

**Files:**
- Modify: `erpnext/regional/turkey/test_banka_mutabakat.py`
- Test: `TR Banka Formati`, `TR Mutabakat Kurali`

- [ ] **Step 1: 7 banka formatını kur ve sayısını doğrula**
- [ ] **Step 2: Her formatın kolon eşleşmesini doğrula**
- [ ] **Step 3: Kurulumun ikinci çağrısında duplicate oluşmadığını doğrula**
- [ ] **Step 4: 5 default mutabakat kuralını ve tiplerini doğrula**

---

### Task 2: Türkçe örnek işlem eşleşmeleri

**Files:**
- Modify: `erpnext/regional/turkey/test_banka_mutabakat.py`
- Modify: parser yalnızca test kırmızıysa

- [ ] **Step 1: Garanti/İş CSV kolon marker’larıyla mapping test et**
- [ ] **Step 2: Yapı Kredi XLSX kolon sözleşmesini test et**
- [ ] **Step 3: Fatura regex, EFT keyword, IBAN ve masraf kurallarını test et**
- [ ] **Step 4: Yanlış tutar/tarih/party durumlarının eşleşmediğini test et**

---

### Task 3: Faz 8 güvenlik ve doğrulama

**Files:**
- Modify: `docs/governance/phase-4-gate.md` veya Faz 8 kanıt dokümanı

- [ ] **Step 1: Temiz Bench sitesinde banka testlerini çalıştır**
- [ ] **Step 2: Faz 1 banka yetki testlerini tekrar çalıştır**
- [ ] **Step 3: Tenant/permission ve regex güvenlik sınırlarını raporla**
- [ ] **Step 4: Yalnızca Faz 8 dosyalarını commit/push et**
