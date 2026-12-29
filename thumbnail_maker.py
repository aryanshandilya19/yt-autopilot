import textwrap
from pathlib import Path
from PIL import Image, ImageDraw
from video_builder import _hex_to_rgb, burn_ass_text_on_image, get_caption_font, load_font


def make_thumbnail(
    hook_text: str,
    subtitle: str,
    brand_tag: str,
    accent_hex: str,
    out_jpg: Path,
    lang: str = "en-us",
) -> Path:
    """Creates an original 1280x720 custom thumbnail (JPEG < 2 MB) for long-form videos."""
    w, h = 1280, 720
    accent = _hex_to_rgb(accent_hex)
    img = Image.new("RGB", (w, h), (9, 13, 25))
    draw = ImageDraw.Draw(img)

    for y in range(0, h, 4):
        t = y / h
        draw.rectangle(
            [0, y, w, y + 4],
            fill=(
                min(int(9 + t * accent[0] * 0.24), 255),
                min(int(13 + t * accent[1] * 0.20), 255),
                min(int(26 + t * accent[2] * 0.30), 255),
            ),
        )

    draw.ellipse([w - 390, -100, w + 180, 470], fill=(int(20 + accent[0] * 0.25), int(25 + accent[1] * 0.25), int(48 + accent[2] * 0.32)))
    draw.ellipse([w - 250, 260, w + 210, 760], fill=(int(15 + accent[0] * 0.16), int(20 + accent[1] * 0.18), int(38 + accent[2] * 0.24)))
    draw.rounded_rectangle([24, 24, w - 24, h - 24], radius=28, outline=accent, width=6)

    draw.rounded_rectangle([72, 74, 420, 138], radius=32, fill=accent)
    draw.text((104, 88), brand_tag.upper()[:18], font=load_font(30, True), fill=(10, 14, 26))

    if str(lang).strip().lower().startswith("hi"):
        base_png = out_jpg.with_name(out_jpg.stem + "_base.png")
        img.save(base_png)
        burn_ass_text_on_image(
            base_png,
            out_jpg,
            w,
            h,
            [
                {"text": hook_text, "x": 72, "y": 190, "size": 116, "bold": True, "color": (255, 255, 255), "wrap": 18, "max_lines": 3, "outline": 3, "shadow": 4},
                {"text": subtitle, "x": 76, "y": 545, "size": 46, "bold": False, "color": (226, 232, 240), "wrap": 46, "max_lines": 2, "shadow": 2},
            ],
            font_name=get_caption_font(lang),
            is_jpg=True,
        )
        base_png.unlink(missing_ok=True)
        return out_jpg

    hook_lines = textwrap.wrap(hook_text.upper(), width=14)[:3]
    hook_font = load_font(104, True)
    y_cur = 185
    for line in hook_lines:
        draw.text((76, y_cur + 4), line, font=hook_font, fill=(0, 0, 0))
        draw.text((72, y_cur), line, font=hook_font, fill=(255, 255, 255))
        y_cur += 118

    sub_font = load_font(38, False)
    y_sub = max(y_cur + 24, 545)
    for line in textwrap.wrap(subtitle, width=42)[:2]:
        draw.text((76, y_sub), line, font=sub_font, fill=(226, 232, 240))
        y_sub += 48

    img.save(out_jpg, format="JPEG", quality=92, optimize=True)
    return out_jpg
