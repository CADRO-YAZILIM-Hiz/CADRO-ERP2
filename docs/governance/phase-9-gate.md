# Faz 9 — İK ve Türk Bordro Kapısı

## Durum

İlk teknik alt faz tamamlandı: mevcut TR Personel/TR Bordro/TR İzin altyapısı ve TC lookup güvenliği doğrulandı.

## Kanıt

- Temiz Bench sitesinde bordro hesap testleri: `12/12` başarılı.
- Guest kullanıcı TC personel lookup çağrısı: `1/1` reddedildi.
- Employee–Company sınır testi: `1/1` başarılı; farklı şirket bağlantısı reddediliyor.
- Pilot healthcheck başarılı; geçici test sitesi temizlendi.
- TC Kimlik/maaş/IBAN gibi hassas alanların loglanmadığı doğrulandı.

## Uygulanan güvenlik düzeltmesi

`get_personel_by_tc` artık:

- Guest kullanıcıyı reddeder.
- Bulunan TR Personel kaydı için server-side read permission kontrolü yapar.
- Yetkisiz kullanıcıya özlük/maaş verisi döndürmez.

## Açık işler

- TR Personel ↔ ERPNext Employee bağlantı validasyonu.
- Company/Department sınırı ve tenant izinleri.
- Bordro onayında Journal Entry idempotency entegrasyon testi.
- Bordro Journal Entry iptal/reversal entegrasyon testi.
- HRMS/Salary Slip entegrasyonu ve modül kararının verilmesi.
- SGK bildirgesi, izin ve puantaj iş akışları.
- SMMM mevzuat onayı; 2026 oranları resmi uyumluluk iddiası olarak ilan edilmemiştir.

## 2026-12-07 doğrulama notu

- `test_bordro_integration.py`: `2/2` başarılı.
- Bordro submit sonrası tek Journal Entry ve sekiz referans satırı doğrulandı.
- Aynı bordro için tekrar `on_submit` çağrısı `ValidationError` ile reddedildi.
- Bordro cancel sonrası bağlı Journal Entry `docstatus=2` oldu.
- TR Personel/TR Bordro metadata yükleme yolu ve `is_submittable` şeması düzeltildi.
- Pilot healthcheck başarılı; test sonunda pilotta `allow_tests=0` korunuyor.

## HRMS/Salary Slip kararı — 2026-12-07

- Mevcut Bench'te yalnızca `frappe`, `erpnext` ve `payments` kurulu; ayrı HRMS uygulaması kurulu değil.
- `Employee` DocType mevcut olsa da `Salary Slip`, `Payroll Entry`, `Leave Application` ve `Attendance` DocType'ları yok.
- Bu nedenle doğrudan Salary Slip insert/submit entegrasyonu bu ortamda etkinleştirilmedi.
- `payroll_adapter.py`, HRMS kurulumunu tespit eden ve HRMS yokken hassas bordro verisi üretmeden açık hata veren güvenli bir sınır olarak eklendi.
- Adapter testleri: `2/2` başarılı.

## SGK ve izin/puantaj alt fazı — 2026-12-07

- SGK için dış sisteme gönderim yapmayan taslak payload/XML üreticisi eklendi: `sgk_bildirge.py`.
- Yalnızca submitted `TR Bordro` ve SGK sicil numarası bulunan personel için payload üretilebilir.
- XML renderer değerleri escape eder ve network çağrısı yapmaz.
- SGK testleri: `2/2` başarılı.

## Bordro audit alanları — 2026-12-07

- `approved_by` ve `approved_at` alanları submit sırasında server-side kaydediliyor.
- `cancellation_reason` alanı bordro iptalinde zorunlu.
- Audit alanı metadata testi: `1/1` başarılı.
- Bordro submit/cancel audit entegrasyonu: `3/3` başarılı.
- İkinci onay API’si etkinleştirildi: bağımsız `System Manager` ilk onaylayandan farklı olmak üzere ikinci onayı verebilir.
- `second_approved_by` ve `second_approved_at` audit alanları kaydediliyor; tekrar ikinci onay ve aynı kullanıcı reddediliyor.
- Çift onay entegrasyon testi: `4/4` bordro testi başarılı.

## Toplu SGK bildirge taslağı — 2026-12-07

- Şirket ve `YYYY-MM` dönemi için submitted bordrolardan çoklu personel payload’ı üretilebiliyor.
- Toplam çalışma günü, brüt ücret, SGK matrahı, işçi ve işveren primleri hesaplanıyor.
- XML taslağına `<totals>` bölümü eklendi.
- Geçersiz dönem ve boş onaylı bordro durumları reddediliyor.
- SGK testleri: `3/3` başarılı.
- Bordro regresyon testleri: `3/3` başarılı.

## SGK dönem doğrulaması — 2026-12-16

- SGK toplu bildirge dönemi artık sayısal `YYYY-MM` ve ay `01-12` aralığıyla doğrulanıyor.
- Ay sonu tarihi takvimden hesaplanıyor; Şubat ve 30 günlük aylar için `31` varsayımı kaldırıldı.
- SGK testleri: `5/5` başarılı.
- Bordro ve ikinci onay regresyon testleri: `4/4` başarılı.

## SGK XML giriş doğrulaması — 2026-12-16

- XML renderer şirket ve dönem bilgisini zorunlu kılıyor.
- Gün, brüt, matrah ve prim alanlarında negatif değerler reddediliyor.
- XML escape davranışı korunuyor; dış sisteme gönderim yapılmıyor.
- SGK XML testleri: `7/7` başarılı.
- Bordro regresyon testleri: `4/4` başarılı.
- İK/İzin regresyon testleri: `19/19` başarılı.

## Audit tekrar ve iptal nedeni doğrulaması — 2026-12-16

- Boşluk karakterlerinden oluşan iptal nedeni reddediliyor.
- İkinci onay aynı bordro için tekrar verilemiyor.
- İkinci onay ilk onaylayandan farklı kullanıcı gerektiriyor.
- Bordro audit/regresyon testleri: `5/5` başarılı.

## Bordro personel erişim kapsamı — 2026-12-16

- `TR Bordro.validate` bağlı `TR Personel` için server-side read permission kontrolü yapıyor.
- UI/Link katmanı atlatılsa bile yetkisiz personel bordrosu oluşturulamıyor veya hesaplanamıyor.
- Bordro erişim testi: `6/6` başarılı.

## İzin özeti yıl kesişimi — 2026-12-16

- Yıl sınırını aşan onaylı izinler mevcut yıl içindeki gerçek gün kesişimiyle hesaplanıyor.
- `get_personel_izin_ozeti` artık izin başlangıç tarihini doğrudan yıl içinde olma şartına bağlamıyor.
- İK/İzin testleri: `20/20` başarılı.
- Bordro izin ve audit regresyonları: `6/6` başarılı.
- SGK testleri: `7/7` başarılı.
- İK/İzin testleri: `19/19` başarılı.
- İK/İzin testleri: `19/19` başarılı.

## SGK ve izin erişim sınırları — 2026-12-07

- SGK tekil/toplu payload üretimi Company ve TR Bordro read permission kontrolü yapıyor.
- İzin özeti whitelist fonksiyonu TR Personel read permission kontrolü yapıyor.
- Guest/izinsiz şirket erişimi SGK bildirge üretiminde reddediliyor.
- Erişim kontrolü SGK testleri: `4/4` başarılı.
- İK regresyon testleri: `19/19` başarılı.
- Bordro regresyon testleri: `3/3` başarılı.
- `TR İzin` için bordro dönemiyle kesişen yalnızca `Onaylandı` veya `Kullanıldı` kayıtlarını sayan `get_approved_leave_days` yardımcı fonksiyonu eklendi.
- Taslak, reddedilmiş ve iptal edilmiş izinler puantaja dahil edilmez.
- TR İzin/Personel testleri: `17/17` başarılı.

## Yetki ve kapsam sertleştirmesi — 2026-12-07

- TR Bordro submit işlemi server-side olarak `Mali Müşavir` veya `System Manager` rolüyle sınırlandı.
- `Muhasebe Uzmanı` rolü bordro oluşturabilir/güncelleyebilir ancak bordroyu onaylayamaz.
- TR Personel ↔ Employee bağlantısında Company ve Department uyuşmazlıkları reddediliyor.
- Yetki/kapsam testleriyle birlikte TR İK testleri: `18/18` başarılı.
- Bordro regresyon testleri: `3/3` başarılı.
- SGK testleri: `2/2` başarılı.
- SGK XML’i resmî e-Bildirge gönderimi değildir; SMMM ve SGK şema/onay çalışması ayrıca gereklidir.

## Bordro-izin entegrasyonu ve yevmiye düzeltmesi — 2026-12-07

- Onaylı `Ucretsiz Izin` günleri `TR Bordro.calisma_gunu` alanından düşürülüyor.
- Bordro `sgk_matrah` ve ücret hesapları düşürülmüş çalışma gününe göre yeniden hesaplanıyor.
- Yevmiye sayacı ilk oluşturulurken `prompt` autoname bağımlılığı kaldırıldı; deterministik şirket/mali yıl adı kullanılıyor.
- Bordro entegrasyon testleri: `3/3` başarılı.
- SGK testleri: `2/2` başarılı.
- TR İzin/Personel testleri: `17/17` başarılı.
