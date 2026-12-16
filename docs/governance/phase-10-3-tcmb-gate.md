# Faz 10.3 — TCMB Kur Sağlayıcı Kapısı

## Durum

Mevcut TCMB günlük kur entegrasyonu ağdan bağımsız parse edilebilir hale getirildi.

## Kanıt

- `parse_tcmb_xml(xml_bytes)` ağ çağrısı yapmadan TCMB XML parse ediyor.
- ISO-8859-9 ve UTF-8 fallback korunuyor.
- TCMB tarih formatları (`MM/DD/YYYY`, `DD.MM.YYYY`) destekleniyor.
- Kur haritası, Currency Exchange yazma ve günlük cache kontrolleri mevcut testlerle doğrulandı.
- TCMB testleri: `12/12` başarılı.
- TCMB XML indirme katmanında en fazla üç denemeli exponential backoff eklendi.
- Geçici `OSError`/timeout hataları bounded retry ile yönetiliyor; kalıcı hata mevcut `errors` sonucuna aktarılıyor.
- TCMB testleri: `13/13` başarılı.
- Pilot healthcheck: başarılı.

## Açıklar

- TCMB dış servisi için retry/backoff politikası.
- Kur sağlayıcı erişilemezse operasyonel uyarı/monitoring.
- VUK dönem değerleme kurallarının SMMM onayı.
