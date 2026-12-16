# Faz 10.2 — KDV İadesi Takibi Kapısı

## Durum

KDV iade hakkı, mahsup durum geçişleri ve takip DocType’ı eklendi.

- `TR KDV Iade` DocType migrate/controller alias ile yükleniyor.
- Mahsup durumunda mahsup tarihi zorunlu.

## Kanıt

- Çıktı KDV - indirilecek KDV ile brüt iade hakkı hesaplanıyor.
- Önceki iadeler düşülerek kullanılabilir hak hesaplanıyor.
- Talep edilen tutar kullanılabilir hakkı aşamıyor.
- Negatif parasal değerler reddediliyor.
- Durum geçişleri: Taslak → İncelemede → Onaylandı → Mahsup Edildi.
- Reddedildi durumu terminal durum olarak uygulanıyor.
- KDV iade testleri: `4/4` başarılı.
- KDV iade DocType testleri: `2/2` başarılı.
- Submitted Sales Invoice kayıtlarından şirket/dönem bazlı KDV kaynaklandırması eklendi.
- KDV kaynaklandırma testleri: `2/2` başarılı.

## Açıklar

- GİB/e-Beyanname dış sistem gönderimi yok.
- Resmî iade dosyası ve SMMM onayı yok.
- KDV iade hakkının fatura/rapor kaynaklarından otomatik beslenmesi sonraki alt fazdır.
