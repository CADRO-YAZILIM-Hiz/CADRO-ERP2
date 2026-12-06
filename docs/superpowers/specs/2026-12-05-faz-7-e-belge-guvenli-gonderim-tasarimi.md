# Faz 7 — Güvenli E-Belge Gönderim Tasarımı

## Amaç

E-fatura/e-arşiv gönderim endpoint'ini gerçek sağlayıcıya bağlanmadan önce sunucu tarafı yetki, tenant/şirket sınırı, idempotency, durum makinesi ve hassas veri güvenliğiyle güvenli hâle getirmek.

## Kapsam

- `send_einvoice` whitelist endpoint'i
- Sales Invoice kayıt ve şirket izinleri
- Tenant site/Company sınırı
- Tekrarlı gönderim idempotency
- Adapter timeout/error davranışları
- E-belge log/audit kayıtları
- Sağlayıcı API key, mali mühür ve yanıt verilerinin log/response sızıntısı
- Deterministic sandbox/example adapter testleri

## Güvenlik kuralları

1. Kullanıcı oturumu ve Sales Invoice read/send yetkisi sunucuda kontrol edilir.
2. Belge adı kullanıcı tarafından sağlansa bile belge izinleri tekrar doğrulanır.
3. Şirket erişimi ve kullanıcının Company Permission sınırı kontrol edilir.
4. Tenant, Frappe site bağlamıdır; Company seçimi tenant sınırı değildir.
5. Aynı Sales Invoice ikinci kez sağlayıcıya gönderilmez; mevcut correlation ID döner.
6. API key, mali mühür parolası, token ve sağlayıcı ham payload'ı response/log/audit içine yazılmaz.
7. Sağlayıcı hatası güvenli, kısa hata mesajına dönüştürülür; iç traceback kullanıcıya dönmez.
8. Gerçek GİB/Paraşüt/Logo çağrısı bu fazda yapılmaz; yalnızca mock/sandbox adapter kullanılır.

## Başarı ölçütü

Yetkisiz kullanıcı, başka şirkete ait fatura, başka tenant veya tekrar gönderim testleri başarısız çağrıyı güvenli biçimde reddeder. Yetkili gönderim mock adapter ile durum logu oluşturur; sırlar sızmaz ve mevcut e-belge testleri geçer.
