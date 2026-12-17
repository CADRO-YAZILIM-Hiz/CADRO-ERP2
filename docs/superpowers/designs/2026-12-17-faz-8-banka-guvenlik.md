# Faz 8 Banka Mutabakatı Güvenlik ve Sertleştirme Tasarımı

## Amaç
Türk banka formatlarını ve mutabakat kurallarını tenant, şirket ve kullanıcı izin sınırları içinde güvenli biçimde çalıştırmak.

## Seçilen Yaklaşım
Mevcut TR Banka Formati ve TR Mutabakat Kurali DocType'ları korunacak; mutabakat eşleşme API'si daha sıkı filtrelerle uygulanacak.

## Güvenlik İlkeleri
- Mutabakat kuralı banka hesabına bağlıysa yalnızca aynı Bank Account'ta uygulanır.
- Kural bank_account değeri boşsa yalnızca kullanıcının erişebildiği/bank account listesiyle uyumlu hesaplarda uygulanır.
- Kuralın hedef belgesi okunurken Frappe read permission kontrol edilir.
- Otomatik eşleşme nihai muhasebe mutabakatı yapmaz; öncelikli olarak güvenli eşleşme önerisi döndürür.
- Varsayılan format/kural kurulumları yalnızca System Manager tarafından çağrılabilir.
- Regex desenleri uzama sınırı ve tehlikeli tekrar desenleriyle doğrulanır.
- Tenant sınırları Frappe site DB ve company/account scope ile korunur.

## Kapsam
- `apply_matching_rules` için account, company ve read permission kontrolü.
- `get_banka_formati` ve kurulum fonksiyonları için güvenli whitelist davranışı.
- Idempotent 7 format / 5 kural kurulumu.
- Hedef belge aramalarında amount, date ve user read permission doğrulaması.
- Test-first güvenlik regresyonları.

## Kapsam Dışı
- Gerçek banka API bağlantısı.
- Otomatik Payment Entry/Journal Entry oluşturma.
- Dosya yükleme ve dosya private storage akışı.
