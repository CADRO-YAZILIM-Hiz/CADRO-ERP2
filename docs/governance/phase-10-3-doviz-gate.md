# Faz 10.3 — Döviz Takibi ve Kur Değerleme Kapısı

## Durum

Döviz değerleme hesaplama çekirdeği ve kur farkı Journal Entry builder’ı eklendi.

## Kanıt

- Tarihi TL karşılığı ve değerleme TL karşılığı hesaplanıyor.
- Pozitif fark kazanç, negatif fark zarar olarak sınıflandırılıyor.
- Sıfır/negatif döviz tutarı ve kurlar reddediliyor.
- Kur farkı Journal Entry için kazanç/zarar ve pozisyon hesapları zorunlu.
- Denge kurulmadan muhasebe kaydı üretilemiyor.
- Döviz değerleme testleri: `4/4` başarılı.
- Pozitif ve negatif kur farkı Journal Entry satırları debit=credit dengesiyle doğrulandı.
- Döviz değerleme ve muhasebe builder testleri: `6/6` başarılı.
- `TR Doviz Takip` DocType’ına dönem sonu `degerleme_kuru` alanı eklendi.
- Belge validate akışı değerleme kuru verildiğinde `kur_farki` hesaplıyor.
- Faz 10 mevzuat/döviz testleri: `28/28` başarılı.
- `TR Doviz Takip` submit/cancel yaşam döngüsü kur farkı Journal Entry builder’ına bağlandı.
- Sıfır kur farkında muhasebe kaydı oluşturulmuyor; tekrar kayıt engelleniyor.
- Döviz değerleme testleri: `7/7` başarılı.
- Döviz submit için `Mali Müşavir` veya `System Manager` server-side rol kontrolü eklendi.
- Döviz değerleme ve yetki testleri: `8/8` başarılı.
- Döviz pozisyon raporunda server-side `TR Doviz Takip` read permission kontrolü eklendi.
- Faz 10 mevzuat/döviz testleri: `29/29` başarılı.
- Pilot healthcheck: başarılı.

## Açıklar

- TCMB gerçek zamanlı kur API bağlantısı.
- Kur değerleme kayıtlarının dönemsel submit/cancel yaşam döngüsü.
- SMMM ve VUK değerleme kurallarının doğrulanması.
