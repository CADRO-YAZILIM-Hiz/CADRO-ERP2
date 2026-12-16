# Faz 10 — Türkiye Mevzuat Metadata Kapısı

## Durum

Faz 10 Türkiye DocType metadata yükleme mekanizması tamamlandı.

## Kapsam

- TR Stopaj
- TR Bildirim
- TR Bütçe ve TR Bütçe Kalemi
- TR Denetim İz Kaydı
- TR Döviz Takip
- TR Gümrük Beyanı
- TR Vergi Takvimi

DocType controller wrapper’ları `Regional` modül çözümlemesi için eklendi ve Türkiye `after_migrate` hook’ına alındı.

## Kanıt

- Faz 10 mevzuat testleri: `27/27` başarılı.
- Stopaj mükerrer kontrolü ve hesap validasyonları başarılı.
- Stopaj Journal Entry builder denge testi başarılı.
- Pilot healthcheck: başarılı.

## Açıklar

- Stopaj oranlarının güncel mevzuat/SMMM onayı.
- Muhtasar ve e-Beyanname resmi dış sistem entegrasyonu.
- Döviz, gümrük ve vergi takvimi için derin iş akışı testleri.
