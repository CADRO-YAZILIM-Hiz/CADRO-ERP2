# Faz 10.1 — Stopaj Otomasyonu Kapısı

## Durum

Stopaj hesaplama, mükerrer kontrol ve muhasebe yaşam döngüsü kodlandı.

## Kanıt

- Negatif brüt tutar ve 0–100 dışı oranlar reddediliyor.
- Aynı tarih/tür/belge numarası için mükerrer stopaj reddediliyor.
- Submit yetkisi `Mali Müşavir` veya `System Manager` ile sınırlı.
- Submit: gider hesabına borç, stopaj hesabına alacak Journal Entry oluşturuyor.
- Journal Entry debit=credit doğrulandı.
- Cancel: bağlı Journal Entry `docstatus=2` oluyor.
- İzole Stopaj entegrasyon testi: `1/1` başarılı.
- Pilot healthcheck: `PASSED`.

## Açıklar

- GVK/özel stopaj oranlarının SMMM ve güncel mevzuat doğrulaması.
- Muhtasar/e-Beyanname resmi format ve dış gönderim entegrasyonu.
- Diğer Faz 10 DocType metadata’larının temiz site migrate kapsamına alınması.