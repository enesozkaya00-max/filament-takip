# Filament Takip

**Türkçe** | [English](README.en.md)

Snapmaker U1 için filament takip programı. Taktığın filamentin ağırlığını bir kez girersin; program baskılarda harcanan gramı düşer, makarayı renginden ve türünden tanır, yeniden taktığında kalan gramı gösterir.

## Kullanım
1. Sistemine uygun dosyayı [Releases](https://github.com/enesozkaya00-max/filament-takip/releases/latest) sayfasından indirip aç. Python veya başka bir şey kurman gerekmez.
2. Program aynı ağdaki yazıcıyı kendisi arar; bulununca **Bağlan** düğmesine bas. Bulamazsa IP adresini elle girebilirsin (yazıcı ekranında Wi-Fi ayarlarında yazar).
3. Takılı filamentlerin ağırlığını gram olarak gir.

Program bilgisayarın diline göre Türkçe veya İngilizce açılır; sağ üstteki düğmeyle değiştirebilirsin.

Program imzasız olduğu için ilk açılışta Windows "Bilgisayarınızı korudu" uyarısı gösterebilir: **Ek bilgi → Yine de çalıştır**. Mac'te **Sistem Ayarları → Gizlilik ve Güvenlik** bölümünden izin ver.

Program yazıcıdan yalnızca bilgi okur. Kayıtlar yalnızca bu bilgisayarda durur:
- Windows: `%APPDATA%\FilamentTakip\veri.json`
- Mac: `~/Library/Application Support/FilamentTakip/veri.json`
- Linux: `~/.local/share/FilamentTakip/veri.json`

## Geliştirme
```
pip install pywebview pyinstaller pillow
python filament_takip.py
python test/test_takip.py
python test/test_masaustu.py
python -m PyInstaller FilamentTakip.spec
```
`v1.0.0` gibi bir etiket gönderildiğinde GitHub Actions Windows, Mac ve Linux sürümlerini derleyip Releases sayfasına koyar.

Arayüz [Tabler](https://github.com/tabler/tabler) (MIT) ile yapıldı. Snapmaker ile resmî bir bağlantısı yoktur.
