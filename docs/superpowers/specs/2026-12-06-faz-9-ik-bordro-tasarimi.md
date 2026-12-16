# Faz 9 — İK ve Türk Bordro Tasarımı

## Amaç

Mevcut TR Personel/TR Bordro hesap motorunu ERPNext Employee/HRMS akışıyla güvenli ve test edilebilir biçimde bağlamak.

## Mevcut durum

- `TR Personel` özlük, çalışma ve banka alanlarını içeriyor; `employee` alanıyla ERPNext Employee'a bağlanabiliyor.
- `TR Bordro` SGK, işsizlik, gelir vergisi, damga vergisi, net ücret ve işveren maliyeti hesaplıyor.
- Onayda Journal Entry oluşturma ve tekrar muhasebeleştirme kontrolü var.
- `erpnext/modules.txt` içinde HR/Payroll modülleri aktif değil; HRMS uygulaması ayrıca doğrulanmalı.

## İlk alt faz

1. TR Personel ↔ Employee eşleştirme sözleşmesi.
2. Bordro hesap motorunun saf/fixture testlerinin güçlendirilmesi.
3. `TR Bordro` kayıtlarında personel, dönem, şirket ve kullanıcı izinlerinin kontrolü.
4. Bordro onayında tekil Journal Entry/idempotency ve debit=credit doğrulaması.
5. HRMS/Salary Slip entegrasyonu için karar kaydı; HRMS kurulmadan üretim bağlantısı yapılmaması.

## Güvenlik ve mevzuat ilkeleri

- TC kimlik, IBAN ve maaş verileri hassas kişisel veridir; loglanmaz, rapor yetkisi olmadan dönmez.
- Kullanıcı sadece yetkili olduğu Company/Department personelini görebilir.
- Bordro onayı için ayrı rol ve mümkünse çift onay gerekir.
- Bordro değişikliği onaydan sonra kilitlenir; iptal/reversal audit kaydı üretir.
- 2026 vergi/SGK oranları SMMM onayı olmadan resmi mevzuat uyumluluğu olarak ilan edilmez.

## Başarı ölçütü

Temiz Bench sitesinde TR Personel/TR Bordro testleri geçer; yetkisiz personel erişimi reddedilir; aynı dönem bordrosu ikinci kez muhasebeleşmez; yevmiye debit=credit kalır; HRMS kararı belgelenir.
