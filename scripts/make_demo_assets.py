"""生成演示按钮模板与应用图标。开发/打包前运行一次即可。"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
TEMPLATES = ASSETS / "templates"


def _font(size: int, bold: bool = True):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_button() -> Image.Image:
    width, height = 280, 68
    image = Image.new("RGB", (width, height), (17, 24, 32))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (1, 1, width - 2, height - 2),
        radius=9,
        fill=(27, 38, 48),
        outline=(240, 180, 60),
        width=2,
    )
    draw.rectangle((12, 15, 14, height - 15), fill=(240, 180, 60))
    font_cn = _font(22, True)
    font_en = _font(9, True)
    draw.text((30, 13), "进入特勤处", font=font_cn, fill=(240, 238, 230))
    draw.text((31, 44), "BLACK SITE  /  ENTER", font=font_en, fill=(150, 166, 182))
    # 右侧箭头
    draw.line((236, 28, 252, 34, 236, 40), fill=(240, 180, 60), width=3, joint="curve")
    return image


def make_icon() -> None:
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
    image.save(ASSETS / "app.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    image.resize((64, 64), Image.Resampling.LANCZOS).save(ASSETS / "app.png")


def main() -> None:
    TEMPLATES.mkdir(parents=True, exist_ok=True)
    button = make_button()
    button.save(TEMPLATES / "演示按钮.png")
    button.save(ASSETS / "demo_button.png")
    make_icon()
    print(f"created {TEMPLATES / '演示按钮.png'}")
    print(f"created {ASSETS / 'app.ico'}")


if __name__ == "__main__":
    main()
