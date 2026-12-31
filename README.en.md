# Filament Takip

[Türkçe](README.md) | **English**

A filament tracker for the Snapmaker U1. Enter the weight of a loaded filament once; the app deducts the grams each print uses, recognizes the spool by its color and type, and shows what is left when you load it again. It also shows the print's total and remaining time.

## Getting started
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
