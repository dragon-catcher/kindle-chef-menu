import os
import sys

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

import argparse
import csv
import glob
import io
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests
from PIL import Image, ImageDraw, ImageFont

# ================= 配置区 =================
SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vQPlVpRKDud7hipwixeyLrVIhwvcfdL9LFAWBJX80WDXxrB4e6AghM49WTH5J3BadwLztr2cioy_Chd/pub?gid=0&single=true&output=csv"

PORT = 8088
CACHE_SECONDS = 60
TITLE_TEXT = "本周菜谱"

# Kindle Paperwhite 3 (7th Gen) 原生竖屏分辨率
WIDTH, HEIGHT = 1072, 1448

# 海运批次提醒配置：按固定周期（默认 21 天 / 3 周）自动滚算下一次日期
# 临近 SHIPPING_WARN_DAYS 天（含当天）时以黑底白字加粗高亮提醒
SHIPPING_SCHEDULES = [
    {"label": "普", "anchor": "2027-01-04", "cycle_days": 21},
    {"label": "敏", "anchor": "2026-12-26", "cycle_days": 21},
]
SHIPPING_WARN_DAYS = 5

FONT_STYLE = "kai"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# ==========================================

_cache = {"ts": 0.0, "png": b"", "bat": None}
_last_bat = None


def get_font_paths(bold=False):
    fonts_dir = os.path.join(BASE_DIR, "fonts")
    custom = sorted(glob.glob(os.path.join(fonts_dir, "*.ttf")) + glob.glob(os.path.join(fonts_dir, "*.otf")))
    if custom:
        if bold:
            bold_candidates = [p for p in custom if "bold" in os.path.basename(p).lower() or "medium" in os.path.basename(p).lower()]
            if bold_candidates:
                return bold_candidates + custom
        return custom

    styles = {
        "kai": {
            "regular": [r"C:\Windows\Fonts\simkai.ttf", r"C:\Windows\Fonts\STKAITI.TTF", r"C:\Windows\Fonts\msyh.ttc"],
            "bold": [r"C:\Windows\Fonts\simkai.ttf", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc"],
        },
        "deng": {
            "regular": [r"C:\Windows\Fonts\Deng.ttf", r"C:\Windows\Fonts\msyh.ttc"],
            "bold": [r"C:\Windows\Fonts\Dengb.ttf", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc"],
        },
        "yahei": {
            "regular": [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"],
            "bold": [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"],
        },
    }
    group = styles.get(FONT_STYLE, styles["yahei"])
    return group["bold" if bold else "regular"] + [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]


def load_font(paths, size):
    for p in paths:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def fetch_menu_rows():
    resp = requests.get(SHEET_CSV_URL, timeout=15)
    resp.raise_for_status()
    text = resp.content.decode("utf-8-sig")
    raw_rows = list(csv.reader(io.StringIO(text)))

    rows = []
    for r in raw_rows:
        cleaned = [c.strip() for c in r[:3]]
        if any(cleaned):
            while len(cleaned) < 3:
                cleaned.append("")
            rows.append(cleaned)

    if rows and (
        "星期" in rows[0][0]
        or "day" in rows[0][0].lower()
        or "午餐" in rows[0][1]
        or "lunch" in rows[0][1].lower()
    ):
        rows = rows[1:]

    default_days = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    while len(rows) < 7:
        rows.append([default_days[len(rows)], "", ""])
    return rows[:7]


def wrap_balanced(text, font, max_width):
    lines = []
    for paragraph in text.splitlines():
        p = paragraph.strip()
        if not p:
            continue
        if font.getlength(p) <= max_width:
            lines.append(p)
            continue

        greedy = []
        cur = ""
        for ch in p:
            if font.getlength(cur + ch) <= max_width or not cur:
                cur += ch
            else:
                greedy.append(cur)
                cur = ch
        if cur:
            greedy.append(cur)

        if len(greedy) == 2 and len(p) >= 4:
            best_split = None
            best_score = 10**9
            for k in range(1, len(p)):
                left, right = p[:k].strip(), p[k:].strip()
                if not left or not right:
                    continue
                lw, rw = font.getlength(left), font.getlength(right)
                if lw <= max_width and rw <= max_width:
                    score = abs(lw - rw)
                    if p[k - 1] in " 、,+＋/，&":
                        score -= 35
                    if score < best_score:
                        best_score = score
                        best_split = (left, right)
            if best_split:
                lines.extend(best_split)
                continue

        lines.extend(greedy)
    return lines


def fit_and_draw_centered(draw, text, font_paths, x0, y0, cell_w, cell_h, max_size=66, min_size=26, fill=0, stroke_w=0):
    clean = (text or "").strip()
    if not clean or clean in ("—", "-"):
        dash_font = load_font(font_paths, 36)
        bbox = draw.textbbox((0, 0), "—", font=dash_font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = x0 + (cell_w - tw) // 2 - bbox[0]
        ty = y0 + (cell_h - th) // 2 - bbox[1]
        draw.text((tx, ty), "—", fill=175, font=dash_font)
        return

    target_w = int(cell_w * 0.80)
    target_h = int(cell_h * 0.68)

    chosen = None
    for size in range(max_size, min_size - 1, -2):
        font = load_font(font_paths, size)
        lines = wrap_balanced(clean, font, target_w)
        if not lines or len(lines) > 3:
            continue
        gap = max(8, int(size * 0.24))
        bboxes = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
        line_ws = [b[2] - b[0] for b in bboxes]
        line_hs = [b[3] - b[1] for b in bboxes]
        total_h = sum(line_hs) + gap * (len(lines) - 1)
        if max(line_ws) <= target_w and total_h <= target_h:
            chosen = (font, lines, bboxes, line_ws, line_hs, total_h, gap)
            break

    if chosen is None:
        font = load_font(font_paths, min_size)
        lines = wrap_balanced(clean, font, target_w)[:3]
        gap = max(6, int(min_size * 0.2))
        bboxes = [draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_w) for ln in lines]
        line_ws = [b[2] - b[0] for b in bboxes]
        line_hs = [b[3] - b[1] for b in bboxes]
        total_h = sum(line_hs) + gap * (len(lines) - 1)
        chosen = (font, lines, bboxes, line_ws, line_hs, total_h, gap)

    font, lines, bboxes, line_ws, line_hs, total_h, gap = chosen
    cur_y = y0 + (cell_h - total_h) // 2
    for ln, b, lw, lh in zip(lines, bboxes, line_ws, line_hs):
        tx = x0 + (cell_w - lw) // 2 - b[0]
        ty = cur_y - b[1]
        draw.text((tx, ty), ln, fill=fill, font=font, stroke_width=stroke_w)
        cur_y += lh + gap


def is_today_row(idx, day_text):
    today_wd = datetime.now().weekday()
    day_keys = [
        ("一", "mon"),
        ("二", "tue"),
        ("三", "wed"),
        ("四", "thu"),
        ("五", "fri"),
        ("六", "sat"),
        ("日", "天", "sun"),
    ]
    lower = day_text.lower()
    for wd, keys in enumerate(day_keys):
        if any(k in lower for k in keys):
            return wd == today_wd
    return idx == today_wd


def draw_battery_icon(draw, x, y, pct, color=55):
    """极简矢量电池图标（宽 42, 高 20）"""
    w, h = 38, 20
    draw.rectangle([(x, y), (x + w, y + h)], outline=color, width=2)
    draw.rectangle([(x + w + 1, y + 5), (x + w + 4, y + h - 5)], fill=color)
    inner_w = max(0, int((w - 6) * max(0, min(100, pct)) / 100.0))
    if inner_w > 0:
        draw.rectangle([(x + 3, y + 3), (x + 3 + inner_w, y + h - 3)], fill=color)


def next_shipping_date(anchor_str, today, cycle_days=21):
    """按固定周期（默认 21 天）计算今天及之后最近一次海运日期。"""
    anchor = date.fromisoformat(anchor_str)
    delta = (today - anchor).days
    if delta >= 0:
        cycles = (delta + cycle_days - 1) // cycle_days
        return anchor + timedelta(days=cycles * cycle_days)
    # 若锚点在未来超过一个周期，也自动回推到最近的未来日期
    cycles_back = (-delta) // cycle_days
    return anchor - timedelta(days=cycles_back * cycle_days)


def draw_shipping_badges(draw, today, reg_paths, bold_paths, left_bound, right_bound, center_y):
    """在顶部标题与日期之间绘制紧凑海运标签，临近 5 天内以黑底白字高亮。"""
    if not SHIPPING_SCHEDULES:
        return

    font_reg = load_font(reg_paths, 25)
    font_bold = load_font(bold_paths, 25)
    pill_h = 38
    pad_x = 12
    gap = 12
    radius = 9

    items = []
    for cfg in SHIPPING_SCHEDULES:
        next_dt = next_shipping_date(cfg["anchor"], today, cfg.get("cycle_days", 21))
        days_left = (next_dt - today).days
        urgent = days_left <= SHIPPING_WARN_DAYS
        text = f"{cfg['label']}{next_dt.strftime('%m/%d')}"
        font = font_bold if urgent else font_reg
        stroke_w = 0
        bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pw = tw + pad_x * 2
        items.append((text, font, stroke_w, bbox, tw, th, pw, urgent))

    total_w = sum(it[6] for it in items) + gap * (len(items) - 1)
    avail_w = right_bound - left_bound
    cur_x = left_bound + max(0, (avail_w - total_w) // 2)
    y0 = center_y - pill_h // 2
    y1 = y0 + pill_h

    for text, font, stroke_w, bbox, tw, th, pw, urgent in items:
        x0, x1 = cur_x, cur_x + pw
        if urgent:
            draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=radius, fill=0, outline=0, width=2)
            text_fill = 255
        else:
            draw.rounded_rectangle([(x0, y0), (x1, y1)], radius=radius, fill=255, outline=165, width=2)
            text_fill = 80

        tx = x0 + (pw - tw) // 2 - bbox[0]
        ty = y0 + (pill_h - th) // 2 - bbox[1]
        draw.text((tx, ty), text, fill=text_fill, font=font, stroke_width=stroke_w)
        cur_x = x1 + gap


def render_menu_png(battery_pct=None, output_path=None, reserve_bat_space=False):
    rows = fetch_menu_rows()

    img = Image.new("L", (WIDTH, HEIGHT), 255)
    draw = ImageDraw.Draw(img)

    reg_paths = get_font_paths(bold=False)
    bold_paths = get_font_paths(bold=True)

    font_title = load_font(bold_paths, 58)
    font_meta = load_font(reg_paths, 26)
    font_header = load_font(bold_paths, 38)

    margin_x = 40
    top_y = 34

    # 1. 顶部标题（左）+ 海运日期标签（中）+ 日期/更新时间 & Kindle 电量（右）
    draw.text((margin_x, top_y), TITLE_TEXT, fill=0, font=font_title, stroke_width=1)
    title_right = margin_x + int(font_title.getlength(TITLE_TEXT))

    now = datetime.now()
    weekday_cn = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][now.weekday()]
    meta_str = f"{now.month}月{now.day}日 {weekday_cn} {now.hour}点更新"

    right_cursor = WIDTH - margin_x
    meta_y = top_y + 26

    # 右上角：如果收到了电量，先画在最右侧；或者为 Kindle 端 fbink 叠加预留同样宽度的空白区域
    if battery_pct is not None:
        low = battery_pct <= 20
        bat_color = 0 if low else 65
        bat_stroke = 1 if low else 0
        bat_text = f"{battery_pct}%"
        bat_tw = int(font_meta.getlength(bat_text))
        # 画电量百分比文字
        right_cursor -= bat_tw
        draw.text((right_cursor, meta_y), bat_text, fill=bat_color, font=font_meta, stroke_width=bat_stroke)
        # 电池图标紧贴百分比左侧
        right_cursor -= 52
        draw_battery_icon(draw, right_cursor, meta_y + 6, battery_pct, color=bat_color)
        # 与日期之间的间距
        right_cursor -= 22
    elif reserve_bat_space:
        # 为 Kindle 端 fbink 实时叠加电池图标 + 百分比预留右侧 138px 空间 (x=894..1032)
        right_cursor -= 138

    meta_w = int(font_meta.getlength(meta_str))
    meta_left = right_cursor - meta_w
    draw.text((meta_left, meta_y), meta_str, fill=95, font=font_meta)

    # 在标题与日期之间的空白区域绘制海运提醒胶囊（垂直与日期/电量对齐）
    draw_shipping_badges(draw, now.date(), reg_paths, bold_paths, title_right + 16, meta_left - 16, meta_y + 15)

    # 2. 表格区域尺寸（恢复完整最大表格高度，左/右/下边距均为 40px）
    header_top = top_y + 88
    header_h = 68
    table_top = header_top + header_h
    row_h = (HEIGHT - table_top - 40) // 7
    table_bottom = table_top + row_h * 7

    table_w = WIDTH - margin_x * 2
    col0_w = 200
    remain_w = table_w - col0_w
    col_w = [col0_w, remain_w // 2, remain_w - remain_w // 2]
    col_x = [margin_x, margin_x + col_w[0], margin_x + col_w[0] + col_w[1]]

    day_max_w = col0_w - 40
    day_font_size = 24
    for sz in range(34, 18, -1):
        f_test = load_font(bold_paths, sz)
        if all(f_test.getlength((r[0] or "").strip()) <= day_max_w for r in rows):
            day_font_size = sz
            break
    font_day = load_font(bold_paths, day_font_size)

    # 3. 今天所在行浅灰底 + 左侧高亮黑条
    for idx, (day_text, _, _) in enumerate(rows):
        if is_today_row(idx, day_text):
            y0 = table_top + idx * row_h
            y1 = y0 + row_h
            draw.rectangle([(margin_x + 2, y0 + 1), (WIDTH - margin_x - 2, y1 - 1)], fill=235)
            draw.rectangle([(margin_x + 2, y0 + 1), (margin_x + 12, y1 - 1)], fill=0)

    # 4. 表头文字（全部居中）
    for i, h in enumerate(["星期", "午餐", "晚餐"]):
        bbox = draw.textbbox((0, 0), h, font=font_header)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = col_x[i] + (col_w[i] - tw) // 2 - bbox[0]
        ty = header_top + (header_h - th) // 2 - bbox[1]
        draw.text((tx, ty), h, fill=0, font=font_header, stroke_width=1)

    # 5. 7 行内容
    for idx, (day_text, lunch_text, dinner_text) in enumerate(rows):
        y0 = table_top + idx * row_h
        today = is_today_row(idx, day_text)

        day_label = (day_text or f"第{idx + 1}天").strip()
        day_stroke = 1 if today else 0
        bbox = draw.textbbox((0, 0), day_label, font=font_day, stroke_width=day_stroke)
        dw, dh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        day_area_x = col_x[0] + (10 if today else 0)
        day_area_w = col_w[0] - (10 if today else 0)
        dx = day_area_x + (day_area_w - dw) // 2 - bbox[0]
        dy = y0 + (row_h - dh) // 2 - bbox[1]
        draw.text((dx, dy), day_label, fill=0, font=font_day, stroke_width=day_stroke)

        cell_paths = bold_paths if today else reg_paths
        stroke = 1 if today else 0
        fit_and_draw_centered(draw, lunch_text, cell_paths, col_x[1], y0, col_w[1], row_h, max_size=66, min_size=26, fill=0, stroke_w=stroke)
        fit_and_draw_centered(draw, dinner_text, cell_paths, col_x[2], y0, col_w[2], row_h, max_size=66, min_size=26, fill=0, stroke_w=stroke)

    # 6. 网格线 + 完整黑色外边框
    draw.line([(margin_x, table_top), (WIDTH - margin_x, table_top)], fill=0, width=3)
    for idx in range(1, 7):
        y = table_top + idx * row_h
        draw.line([(margin_x, y), (WIDTH - margin_x, y)], fill=120, width=2)
    draw.line([(col_x[1], header_top), (col_x[1], table_bottom)], fill=120, width=2)
    draw.line([(col_x[2], header_top), (col_x[2], table_bottom)], fill=120, width=2)
    draw.rectangle([(margin_x, header_top), (WIDTH - margin_x, table_bottom)], outline=0, width=3)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    target_path = output_path or os.path.join(BASE_DIR, "latest_menu.png")
    try:
        with open(target_path, "wb") as f:
            f.write(png_bytes)
    except OSError:
        if output_path is not None:
            raise
    return png_bytes


def get_cached_png(force=False, bat=None):
    global _last_bat
    if bat is not None:
        _last_bat = bat
    effective_bat = _last_bat
    now = time.time()
    if force or not _cache["png"] or (now - _cache["ts"] > CACHE_SECONDS) or (effective_bat != _cache["bat"]):
        _cache["png"] = render_menu_png(battery_pct=effective_bat)
        _cache["ts"] = now
        _cache["bat"] = effective_bat
    return _cache["png"]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/menu.png":
            try:
                qs = parse_qs(parsed.query)
                force = qs.get("force", ["0"])[0] == "1"
                bat_raw = qs.get("bat", [None])[0]
                bat = max(0, min(100, int(bat_raw))) if (bat_raw and bat_raw.isdigit()) else None
                data = get_cached_png(force=force, bat=bat)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except Exception as e:
                msg = f"Render error: {e}".encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(msg)
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kindle 本周菜谱渲染服务")
    parser.add_argument("--once", action="store_true", help="仅渲染一次菜谱图片并退出（适用于定时任务 / GitHub Actions）")
    parser.add_argument("--output", default=None, help="配合 --once 使用的输出 PNG 路径（默认写入 latest_menu.png）")
    parser.add_argument("--bat", type=int, default=None, help="配合 --once 使用的可选电量百分比 (0-100)")
    parser.add_argument("--reserve-bat", action="store_true", help="配合 --once 使用，右上角为 Kindle 端 fbink 叠加电量预留空白")
    args = parser.parse_args()

    if args.once:
        bat = max(0, min(100, args.bat)) if args.bat is not None else None
        out = args.output or os.path.join(BASE_DIR, "latest_menu.png")
        render_menu_png(battery_pct=bat, output_path=out, reserve_bat_space=args.reserve_bat)
        print(f"已生成菜谱图片：{out}")
    else:
        print(f"菜谱服务已启动！预览地址：http://localhost:{PORT}/menu.png?force=1&bat=85")
        ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()