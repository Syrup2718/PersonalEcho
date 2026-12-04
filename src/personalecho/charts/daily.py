import calendar
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..services.daily import DailyProgress, ProgressDay

FONT = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "NotoSansTC.ttf"
BACKGROUND = "#F4F0FB"
PANEL = "#E6DFF1"
TEXT = "#3F3554"
MUTED = "#756784"
ACCENT = "#B6A0D8"
PENDING = "#D4C6E6"


def render_progress(report: DailyProgress, *, history: bool = False) -> bytes:
    """Render aggregate counts locally; task names and notes never enter the image."""
    monthly = report.period == "month"
    rows = (report.start.weekday() + len(report.days) + 6) // 7
    height = 190 + rows * 116 if monthly else 550
    image = Image.new("RGB", (1200, height), BACKGROUND)
    draw = ImageDraw.Draw(image)
    fonts = {size: ImageFont.truetype(str(FONT), size) for size in (20, 24, 28, 36)}
    for size, font in fonts.items():
        font.set_variation_by_axes([600 if size >= 36 else 500])

    def label(x: int, y: int, text: str, size: int = 24, fill: str = TEXT) -> None:
        draw.text((x, y), text, font=fonts[size], fill=fill)

    period = (
        f"{report.start:%Y / %m}" if monthly else f"{report.start:%Y/%m/%d} — {report.end:%m/%d}"
    )
    label(48, 24, period, 36)
    draw.ellipse((920, 40, 934, 54), fill=ACCENT)
    label(946, 28, "已完成", 20, MUTED)
    if not monthly:
        draw.ellipse((1040, 40, 1054, 54), fill=PENDING)
        label(1066, 28, "未完成", 20, MUTED)

    if monthly:
        for column, weekday in enumerate("一二三四五六日"):
            label(62 + column * 158, 90, f"週{weekday}", fill=MUTED)
        for offset, day in enumerate(report.days):
            row, column = divmod(report.start.weekday() + offset, 7)
            x, y = 48 + column * 158, 140 + row * 116
            fill = PANEL
            if day.total:
                rate = day.completed / day.total
                fill = tuple(
                    int(a + (b - a) * rate) for a, b in zip((230, 223, 241), (169, 142, 207))
                )
            draw.rounded_rectangle(
                (x, y, x + 146, y + 104),
                radius=14,
                fill=fill,
                outline=TEXT if day.day == report.today else None,
                width=2,
            )
            future = day.day > report.today
            label(x + 14, y + 6, str(day.day.day), 28, MUTED if future else TEXT)
            count = f"{day.completed} / {day.total}" if day.total else "—"
            if history and day.total:
                count = "完成" if day.completed else "未完成"
            label(x + 14, y + 56, count, 20, MUTED if future else TEXT)
    else:
        maximum = max((day.total for day in report.days), default=0) or 1
        for offset, day in enumerate(report.days):
            x = 64 + offset * 158
            total_height = round(270 * day.total / maximum)
            done_height = round(270 * day.completed / maximum)
            draw.rounded_rectangle((x, 140, x + 100, 428), radius=14, fill=PANEL)
            if total_height:
                draw.rectangle((x + 12, 428 - total_height, x + 88, 428), fill=PENDING)
            if done_height:
                draw.rectangle((x + 12, 428 - done_height, x + 88, 428), fill=ACCENT)
            label(x, 86, f"{day.completed}/{day.total}" if day.total else "—", 28)
            label(
                x,
                446,
                f"週{'一二三四五六日'[offset]}",
                28,
                TEXT if day.day == report.today else MUTED,
            )
            label(x, 494, f"{day.day:%m/%d}", fill=MUTED)

    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def render_history(states: dict[str, bool], month: date, today: date) -> bytes:
    start = month.replace(day=1)
    days = tuple(
        ProgressDay(day, int(states.get(day.isoformat(), False)), int(day.isoformat() in states))
        for day in (
            start + timedelta(days=i)
            for i in range(calendar.monthrange(start.year, start.month)[1])
        )
    )
    report = DailyProgress("month", today, start, days[-1].day, None, days)
    return render_progress(report, history=True)
