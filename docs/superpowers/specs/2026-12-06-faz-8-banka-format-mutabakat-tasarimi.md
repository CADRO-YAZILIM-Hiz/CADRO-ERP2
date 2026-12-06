# Faz 8 — Türk Banka Formatları ve Mutabakat Tasarımı

## Amaç

Türkiye'deki banka CSV/XLSX ekstrelerinin standart kolonlara güvenilir biçimde eşlenmesini ve banka işlemlerinin güvenli mutabakat kurallarıyla eşleştirilmesini sağlamak.

## İlk alt faz kapsamı

- `TR Banka Formati` ve `TR Banka Formati Kolon` DocType doğrulaması
- Varsayılan 7 banka formatının yüklenmesi:
  - Garanti BBVA
  - İş Bankası
  - Yapı Kredi
  - Ziraat Bankası
  - Akbank
  - Vakıfbank
  - Halkbank
- Varsayılan 5 mutabakat kuralının yüklenmesi ve regex/keyword/IBAN/amount davranışlarının test edilmesi
- Türkçe kolon, tarih, tutar ve borç/alacak eşleşmelerinin fixture ile doğrulanması
- Aynı format/kural kurulumunun idempotent olması

## Güvenlik ve muhasebe ilkeleri

1. Format tanımları tenant sitesinin kendi veritabanında tutulur; başka tenant formatı okunmaz.
2. Mutabakat kuralı otomatik kayıt üretse bile nihai finansal onay Frappe belge izinleri ve iş akışlarıyla korunur.
3. Regex kuralları derlenmeden kaydedilmez; ReDoS riski için kural uzunluğu ve desen karmaşıklığı ayrıca gözden geçirilir.
4. Banka ekstre dosyaları private tutulur; format/kural testleri dosya içeriğini loglamaz.
5. Aynı default kurulum birden fazla çalıştırıldığında duplicate kayıt üretmez.

## Başarı ölçütü

Temiz Bench sitesinde 7 banka formatı ve 5 mutabakat kuralı yüklenir; kolon eşleşmeleri ve örnek Türkçe işlemler test edilir; kurulum ikinci kez çalıştırıldığında yeni kayıt sayısı sıfır olur.
