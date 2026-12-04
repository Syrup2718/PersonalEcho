from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .daily import DailyProgress

FONT = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "NotoSansTC.ttf"
BACKGROUND = "#151d2d"
PANEL = "#222e43"
TEXT = "#edf3ff"
MUTED = "#abbad1"
GREEN = "#67ddba"


def render_progress(report: DailyProgress) -> bytes:
    """Render aggregate counts locally; task names and notes never enter the image."""
    monthly = report.period == "month"
    rows = (report.start.weekday() + len(report.days) + 6) // 7
    height = 440 + rows * 116 if monthly else 800
    image = Image.new("RGB", (1200, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    fonts = {size: ImageFont.truetype(str(FONT), size) for size in (20, 24, 28, 36, 72)}
    for size, font in fonts.items():
        font.set_variation_by_axes([600 if size >= 36 else 500])

    def label(x: int, y: int, text: str, size: int = 24, fill: str = TEXT) -> None:
        draw.text((x, y), text, font=fonts[size], fill=fill)

    label(48, 28, "每日任務 · 本月進度" if monthly else "每日任務 · 本週進度", 36)
    label(48, 88, f"{report.start:%Y/%m/%d} — {report.end:%m/%d}   ·   台灣時間", fill=MUTED)
    label(48, 138, f"{report.rate:.0%}" if report.total else "—", 72, GREEN)
    label(280, 164, f"完成 {report.completed} / {report.total} 次", 28)
    label(280, 210, f"統計至 {report.today:%m/%d}，未來日期不計入", fill=MUTED)

    if monthly:
        for column, weekday in enumerate("一二三四五六日"):
            label(62 + column * 158, 300, f"週{weekday}", fill=MUTED)
        for offset, day in enumerate(report.days):
            row, column = divmod(report.start.weekday() + offset, 7)
            x, y = 48 + column * 158, 350 + row * 116
            fill = PANEL
            if day.total:
                rate = day.completed / day.total
                fill = tuple(int(a + (b - a) * rate) for a, b in zip((34, 46, 67), (36, 119, 103)))
            draw.rounded_rectangle(
                (x, y, x + 146, y + 104),
                radius=14,
                fill=fill,
                outline=GREEN if day.day == report.today else None,
                width=2,
            )
            future = day.day > report.today
            label(x + 14, y + 6, str(day.day.day), 28, MUTED if future else TEXT)
            count = f"{day.completed} / {day.total}" if day.total else "—"
            label(x + 14, y + 56, count, 20, MUTED if future else TEXT)
    else:
        maximum = max((day.total for day in report.days), default=0) or 1
        for offset, day in enumerate(report.days):
            x = 64 + offset * 158
            total_height = round(270 * day.total / maximum)
            done_height = round(270 * day.completed / maximum)
            draw.rounded_rectangle((x, 320, x + 100, 608), radius=14, fill=PANEL)
            if total_height:
                draw.rectangle((x + 12, 608 - total_height, x + 88, 608), fill="#465a78")
            if done_height:
                draw.rectangle((x + 12, 608 - done_height, x + 88, 608), fill=GREEN)
            label(x, 266, f"{day.completed}/{day.total}" if day.total else "—", 28)
            label(
                x,
                626,
                f"週{'一二三四五六日'[offset]}",
                28,
                GREEN if day.day == report.today else TEXT,
            )
            label(x, 674, f"{day.day:%m/%d}", fill=MUTED)

    label(48, height - 56, "綠色代表已完成 · — 表示無適用任務或未來日期", 20, MUTED)
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
