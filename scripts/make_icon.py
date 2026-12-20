"""生成应用图标（assets/app.ico / app.png）。开发/打包前运行一次即可。"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def make_icon() -> None:
    """优先使用 assets/app_icon.png；没有时才生成默认图标。"""
    source = ASSETS / "app_icon.png"
    if source.exists():
        image = Image.open(source).convert("RGBA")
    else:
        size = 256
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=58, fill=(243, 140, 180, 255))
        draw.rounded_rectangle((22, 22, size - 22, size - 22), radius=46, outline=(255, 255, 255, 90), width=4)
        center = size // 2
        for index in range(6):
            angle = math.radians(index * 60)
            x2 = center + 78 * math.cos(angle)
            y2 = center + 78 * math.sin(angle)
            draw.line((center, center, x2, y2), fill=(255, 255, 255, 255), width=13)
        draw.ellipse((center - 24, center - 24, center + 24, center + 24), fill=(255, 255, 255, 255))
        draw.ellipse((center - 10, center - 10, center + 10, center + 10), fill=(243, 140, 180, 255))
    ASSETS.mkdir(exist_ok=True)
    image.save(ASSETS / "app.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    image.resize((64, 64), Image.Resampling.LANCZOS).save(ASSETS / "app.png")


def main() -> None:
    make_icon()
    print(f"created {ASSETS / 'app.ico'}")


if __name__ == "__main__":
    main()
