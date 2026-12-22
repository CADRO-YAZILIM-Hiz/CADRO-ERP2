# Ayrı faz: CADRO CI

**Durum:** Planlandı. Review düzeltme Faz 1 (#4) sonrasında, Faz 2 bordro değişikliklerinden bağımsız bir dal ve taslak PR ile yürütülecek.

**Amaç:** `tr-translation-complete` hedefli her PR'da CADRO kontrollerini Mergify, `version-*` dalı veya `postgres` etiketi gerektirmeden çalıştırmak. ERPNext iş akışlarını değiştirmeden ayrı bir GitHub Actions iş akışı kullanmak.

## Uygulama ve doğrulama

- [ ] GitHub tarafından sağlanan çalıştırıcılarda, salt okunur depo yetkisiyle ve pilot verisi ya da üretim sırrı kullanmadan geçici test siteleri kur. Python 3.14 ve proje temel sürümündeki Frappe commit'ini kullan.
- [ ] MariaDB ve PostgreSQL için ayrı kurulum ve Python test işleri çalıştır. Türkiye yerelleştirme regresyonlarını her iki veritabanında raporla.
- [ ] Temiz kurulum ve önceki sürümden sentetik veriyle yükseltme senaryolarında migration'ı iki kez çalıştır. Her turda import hatalarını, fiziksel sütunları ve önbelleksiz DocType tanımlarını denetle.
- [ ] TR Bordro, TR Stopaj ve TR Doviz Takip için üç rolün yazma, gönderme ve iptal izinlerini gerçek test kullanıcılarıyla doğrula. Yevmiye borç/alacak dengesi ve iptal tutarlılığını test et.
- [ ] Test sayıları, başarısızlıklar ve kod kapsamını PR özetinde yayımla. Zorunlu iş atlanırsa, başarısız olursa veya hiç test çalışmazsa sonuç kontrolünü başarısız kıl.

**Kabul:** Etiketsiz deneme PR'ında iki veritabanı da çalışmalı. Kasıtlı bozulan bir testin ve boş test seçiminin sonucu başarısız yaptığı gösterilmeli. Deneme değişikliklerini geri aldıktan sonra tüm zorunlu kontroller geçmeli. Copilot incelemesi ve kullanıcı onayı sonrasında birleştirilmeli.