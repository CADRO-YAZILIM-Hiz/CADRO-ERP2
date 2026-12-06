# Faz 8 — Türk Banka Formatları ve Mutabakat Kapısı

## Durum

İlk alt faz: mevcut banka formatı ve mutabakat kuralı altyapısının deterministik kurulum/test kapsamı.

Temiz Bench sitesinde Faz 8 banka/mutabakat ve ürün testleri `22/22` geçti; geçici test sitesi temizlendi ve pilot healthcheck başarılı.

Ek kanıt: sentetik Garanti BBVA CSV kolon eşleşmesi, regex uzunluk sınırı, negatif tolerans reddi ve Bank Transaction banka hesabı yetkisi doğrulandı.
Ek ürün kanıtı: tek faturayı iki sentetik banka işlemi toplamıyla eşleştirme ve 32 satır üzerindeki kombinasyon aramasını reddetme doğrulandı.

## Kapsam

- 7 varsayılan Türk banka formatı
- 5 varsayılan mutabakat kuralı
- Türkçe kolon eşleşmeleri
- Idempotent default kurulum
- Regex/keyword/IBAN/amount rule testleri

## Açık işler

- Her banka için gerçek CSV/XLSX örnekleriyle parser uçtan uca testi.
- Garanti, İş Bankası, Yapı Kredi, Ziraat, Akbank, Vakıfbank ve Halkbank formatlarının müşteri örnekleriyle kabulü.
- Otomatik mutabakatın finansal onay/iş akışıyla entegrasyonu.
- ReDoS ve regex karmaşıklık sınırlarının güvenlik incelemesi.
- Çoklu işlem/fatura eşleştirme ve tolerans matrisi.
- Faz 8 banka adapter/format kararlarının commit edilmesi.
