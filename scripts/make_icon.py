"""Render the app logo to packaging/icon.ico (exe icon) and docs/logo.png.

The logo is drawn in code (src/open_dubbing/gui/icons.py: app_logo), so the icon always matches
the app. Needs PySide6 and Pillow:  python scripts/make_icon.py
"""
import io
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402

from open_dubbing.gui import icons  # noqa: E402

SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def render(size: int) -> Image.Image:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    icons.app_logo(p, QRectF(0, 0, size, size))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


_APP = None  # Qt needs an application object alive while painting


def main() -> None:
    global _APP
    _APP = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    imgs = {s: render(s) for s in SIZES}
    ico = ROOT / "packaging" / "icon.ico"
    imgs[256].save(ico, format="ICO", sizes=[(s, s) for s in SIZES],
                   append_images=[imgs[s] for s in SIZES if s != 256])
    render(512).save(ROOT / "docs" / "logo.png")
    print(f"wrote {ico} and docs/logo.png")


if __name__ == "__main__":
    main()
