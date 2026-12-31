# Filament Takip: Filament Tracker for Snapmaker U1

[English](#english) | [Türkçe](#türkçe)

## English

A filament tracker for the Snapmaker U1. Enter the weight of a loaded filament once; the app deducts the grams each print uses, recognizes the spool by its color and type, and shows what is left when you load it again. It also shows the print's total and remaining time.

### Getting started
1. Download the file for your system from [Releases](https://github.com/enesozkaya00-max/filament-takip/releases/latest) and open it. You don't need Python or anything else.
2. The app searches your network for the printer. Press **Connect** when it appears, or enter the IP address yourself (shown in the Wi-Fi settings on the printer screen).
3. Enter the weight of the loaded filaments in grams.

The app opens in Turkish or English depending on your system language. You can switch with the button at the top right.

The app is not code-signed, so Windows may show "Windows protected your PC" the first time: choose **More info → Run anyway**. On a Mac, allow it under **System Settings → Privacy & Security**.

The app only reads from the printer and never sends it commands. Your records stay on your computer:
- Windows: `%APPDATA%\FilamentTakip\veri.json`
- Mac: `~/Library/Application Support/FilamentTakip/veri.json`
- Linux: `~/.local/share/FilamentTakip/veri.json`

Good to know: for spools without an RFID tag, set the color and type on the printer screen. Filament used while loading or unloading is not counted.

The interface uses [Tabler](https://github.com/tabler/tabler) (MIT). Not affiliated with Snapmaker.

## Türkçe

Snapmaker U1 için filament takip programı. Taktığın filamentin ağırlığını bir kez girersin; program baskılarda harcanan gramı düşer, makarayı renginden ve türünden tanır, yeniden taktığında kalan gramı gösterir.

### Kullanım
1. Sistemine uygun dosyayı [Releases](https://github.com/enesozkaya00-max/filament-takip/releases/latest) sayfasından indirip aç. Python veya başka bir şey kurman gerekmez.
2. Program aynı ağdaki yazıcıyı kendisi arar; bulununca **Bağlan** düğmesine bas. Bulamazsa IP adresini elle girebilirsin (yazıcı ekranında Wi-Fi ayarlarında yazar).
3. Takılı filamentlerin ağırlığını gram olarak gir.

Program bilgisayarın diline göre Türkçe veya İngilizce açılır; sağ üstteki düğmeyle değiştirebilirsin.

Program imzasız olduğu için ilk açılışta Windows "Bilgisayarınızı korudu" uyarısı gösterebilir: **Ek bilgi → Yine de çalıştır**. Mac'te **Sistem Ayarları → Gizlilik ve Güvenlik** bölümünden izin ver.

Program yazıcıdan yalnızca bilgi okur. Kayıtlar yalnızca bu bilgisayarda durur:
- Windows: `%APPDATA%\FilamentTakip\veri.json`
- Mac: `~/Library/Application Support/FilamentTakip/veri.json`
- Linux: `~/.local/share/FilamentTakip/veri.json`

### Geliştirme
```
pip install pywebview pyinstaller pillow
python filament_takip.py
python test/test_takip.py
python test/test_masaustu.py
python -m PyInstaller FilamentTakip.spec
```
`v1.0.0` gibi bir etiket gönderildiğinde GitHub Actions Windows, Mac ve Linux sürümlerini derleyip Releases sayfasına koyar.

Arayüz [Tabler](https://github.com/tabler/tabler) (MIT) ile yapıldı. Snapmaker ile resmî bir bağlantısı yoktur.
