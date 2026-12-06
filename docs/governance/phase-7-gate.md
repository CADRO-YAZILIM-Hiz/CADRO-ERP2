# Faz 7 — Güvenli E-Belge Gönderim Kapısı

## Durum

Teknik alt faz başlatıldı. Gerçek GİB/Paraşüt/Logo/Uyumsoft üretim çağrısı yapılmadı; sağlayıcı ve SMMM onayı bekleniyor.

## Tamamlanan ilk teknik kontroller

- `send_einvoice` Guest kullanıcıyı reddeder.
- Sales Invoice kayıt okuma izni gönderimden önce kontrol edilir.
- Sales Invoice şirketi için Company read izni kontrol edilir.
- Draft/cancelled belgeler gönderilmez.
- Idempotency kontrolü belge yetkisi doğrulandıktan sonra yapılır.
- Sağlayıcı hatasında ham exception/provider payload kullanıcıya dönmez.
- E-belge hata loguna yalnızca exception sınıfı yazılır.
- Geçici temiz Bench sitesinde Logo/Uyumsoft placeholder adapter testleri `10/10` geçti.
- Geçici temiz Bench sitesinde sandbox/example adapter güvenlik testleri `3/3` geçti; credential/correlation ve kabul edilmemiş durum kontrolleri doğrulandı.
- Provider URL güvenlik testleri `4/4` geçti: üretimde HTTPS zorunlu, lokal test dışında HTTP reddediliyor, URL içine kullanıcı/parola/query/fragment alınmıyor.
- Geçici temiz Bench sitesinde sandbox adapter testleri `4/4`, Türkiye e-belge/regional testleri `23` test (`20` aktif başarılı, `3` sağlayıcı ayarı gerektirdiği için skip) geçti.
- E-belge provider response credential sanitizasyonu (`test_provider_response_redacts_credentials`) geçti.
- Geçici temiz Bench sitesinde `send_einvoice` whitelist testi `1/1` geçti.
- Geçici Faz 7 test sitesi kaldırıldı; pilot healthcheck başarılı.

## Açık işler

- Yetki ve tenant testlerini Bench temiz fixture sitesinde çalıştırma.
- Mock/sandbox adapter ile send/status/cancel/download contract testleri.
- Provider credential alanlarının Password/secret storage ile doğrulanması.
- Timeout, retry, rate-limit ve idempotency yarış koşulu testleri.
- Sağlayıcı seçimi ve SMMM/GİB kabul matrisi.
- Gerçek sağlayıcı sandbox hesabı olmadan üretim entegrasyonu yapılmayacak.

## Test sınırlaması

Mevcut Logo, Uyumsoft, Paraşüt ve GİB adapter'larının bazıları placeholder seviyesindedir; testler gerçek sağlayıcı çağrısı yapmaz. Üretim e-belge gönderimi için sağlayıcı seçimi, sandbox hesabı, mali mühür/credential yönetimi ve SMMM/GİB kabulü gereklidir.

Gerçek timeout/retry ve yarış koşulu testleri, gerçek sağlayıcı sandbox sözleşmesi seçilmeden eklenmedi; placeholder adapter'a sahte ağ davranışı eklemek üretim sağlayıcısını yanlış modelleme riski taşır.
