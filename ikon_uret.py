"""Uygulama simgesini çizer: web/icon.png ve icon.ico"""
from pathlib import Path
from PIL import Image, ImageDraw
W = Path(__file__).parent / "web"
im = Image.new("RGBA", (1024, 1024)); d = ImageDraw.Draw(im)
c = lambda r, f: d.ellipse((512 - r, 512 - r, 512 + r, 512 + r), fill=f)
c(500, "#17352f"); c(440, "#f2a33a")
for r in range(420, 230, -44):
    c(r, "#d98618"); c(r - 12, "#f2a33a")
c(215, "#17352f"); c(95, "#e9efed")
im.resize((512, 512), Image.LANCZOS).save(W / "icon.png")
im.resize((256, 256), Image.LANCZOS).save(W.parent / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
