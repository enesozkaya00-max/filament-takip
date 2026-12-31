# python -m PyInstaller FilamentTakip.spec
import sys
a = Analysis(["filament_takip.py"], datas=[("web", "web")], excludes=["tkinter", "PIL"])
pyz = PYZ(a.pure)
if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name="FilamentTakip", console=False)
    app = BUNDLE(COLLECT(exe, a.binaries, a.datas, name="FilamentTakip"),
                 name="Filament Takip.app", icon="web/icon.png",
                 bundle_identifier="org.filamenttakip.app",
                 info_plist={"NSLocalNetworkUsageDescription": "3D yazıcıya bağlanmak için kullanılır.",
                             "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}})
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="FilamentTakip", console=False,
              upx=False, icon="icon.ico")
