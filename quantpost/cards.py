"""社群圖卡：把圖表套上品牌框，輸出 IG/Threads/FB 用的 4:5（1080×1350）或 1:1 圖片。"""
from __future__ import annotations

import re
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .config import FONT_BOLD, FONT_REGULAR, ROOT, THEMES

SIZES = {"4:5": (1080, 1350), "1:1": (1080, 1080)}


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def _wrap(text: str, width: int) -> list[str]:
    lines: list[str] = []
    for para in text.splitlines():
        lines.extend(textwrap.wrap(para, width=width) or [""])
    return lines


def _wordch(c: str) -> bool:
    """英數字與數字裡的符號（+3.7%、$1,234、12-1）視為同一個字，不從中間斷行。"""
    return c.isascii() and (c.isalnum() or c in ".,+-%$/")


def _wrap_px(text: str, font: ImageFont.FreeTypeFont, max_w: int, max_lines: int) -> list[str]:
    """依實際像素寬度換行（中英混排也不會亂斷），超過行數時以「…」結尾。"""
    lines: list[str] = []
    for para in text.splitlines():
        cur = ""
        for ch in para:
            if font.getlength(cur + ch) > max_w:
                # 盡量不要把英數字拆開
                cut = len(cur)
                while cut > 0 and _wordch(cur[cut - 1]) and _wordch(ch):
                    cut -= 1
                if 0 < cut < len(cur) and len(cur) - cut < 12:
                    lines.append(cur[:cut])
                    cur = cur[cut:] + ch
                else:
                    lines.append(cur)
                    cur = ch
            else:
                cur += ch
        lines.append(cur)
    # 避頭點：標點符號不放在行首，併回上一行
    for i in range(1, len(lines)):
        while lines[i] and lines[i][0] in "，、。；：）」』！？%）":
            lines[i - 1] += lines[i][0]
            lines[i] = lines[i][1:]
    lines = [ln for ln in lines if ln.strip()] or []
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and font.getlength(last + "…") > max_w:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def make_card(chart_path: str, title: str, note: str, date: str, brand: dict, theme: str,
              out_path: Path, size: str = "4:5", page: str = "", lang: str = "zh") -> str:
    th = THEMES[theme]
    from . import i18n
    en = lang == "en"
    W, H = SIZES[size]
    img = Image.new("RGB", (W, H), th["bg"])
    d = ImageDraw.Draw(img)
    pad = 60

    # 頂部品牌列
    accent = brand.get("accent", th["series"][0])
    d.rectangle([0, 0, W, 10], fill=accent)
    x = pad
    logo = brand.get("logo")
    if logo and (ROOT / logo).exists():
        lg = Image.open(ROOT / logo).convert("RGBA")
        lg.thumbnail((56, 56))
        img.paste(lg, (pad, 40), lg)
        x += lg.width + 16
    d.text((x, 44), i18n.tr(brand.get("name", "")) if en else brand.get("name", ""), font=_font(FONT_BOLD, 30),
           fill=th["text"])
    d.text((W - pad, 50), date, font=_font(FONT_REGULAR, 26), fill=th["muted"], anchor="ra")

    # 標題
    d.text((pad, 120), title, font=_font(FONT_BOLD, 52), fill=th["text"])

    # 圖表 + 短評：整組在可用空間內垂直置中
    top, bottom = 205, H - 90
    nfont = _font(FONT_REGULAR, 30)
    note_lines = _wrap_px(note, nfont, W - 2 * pad, 7) if note else []
    note_h = 46 * len(note_lines) + 40 if note_lines else 0
    gap = 24 if note_lines else 0
    chart = Image.open(chart_path).convert("RGB")
    chart.thumbnail((W - 2 * 30, bottom - top - note_h - gap), Image.LANCZOS)
    y = top + max(0, (bottom - top - chart.height - gap - note_h) // 2)
    img.paste(chart, ((W - chart.width) // 2, y))
    y += chart.height + gap

    if note_lines:
        d.rounded_rectangle([pad - 20, y, W - pad + 20, y + note_h], radius=18, fill=th["panel"])
        y += 20
        for line in note_lines:
            d.text((pad, y), line, font=nfont, fill=th["text"])
            y += 46

    # 頁尾
    d.text((pad, H - 50), f"{brand.get('handle', '')}", font=_font(FONT_REGULAR, 24), fill=th["muted"], anchor="ls")
    if page:
        d.text((W - pad, H - 50), page, font=_font(FONT_REGULAR, 24), fill=th["muted"], anchor="rs")
    d.text((W // 2, H - 50), "For reference only. Not investment advice." if en else "僅供參考，非投資建議", font=_font(FONT_REGULAR, 20), fill=th["muted"], anchor="ms")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=95)
    return str(out_path)


def make_cover(headline: str, bullets: list[str], date: str, brand: dict, theme: str, out_path: Path,
               size: str = "4:5", tiles: list[dict] | None = None, label: str = "美股盤後") -> str:
    """封面卡：今日標題 + 三個重點。"""
    th = THEMES[theme]
    W, H = SIZES[size]
    img = Image.new("RGB", (W, H), th["bg"])
    d = ImageDraw.Draw(img)
    pad = 70
    accent = brand.get("accent", th["series"][0])
    d.rectangle([0, 0, W, 14], fill=accent)
    d.text((pad, 70), brand.get("name", ""), font=_font(FONT_BOLD, 34), fill=accent)
    d.text((pad, 120), f"{date} {label}", font=_font(FONT_REGULAR, 30), fill=th["muted"])
    y = 230
    hfont = _font(FONT_BOLD, 76)
    for line in _wrap_px(headline, hfont, W - 2 * pad, 4):
        d.text((pad, y), line, font=hfont, fill=th["text"])
        y += 100
    y += 40
    bfont = _font(FONT_REGULAR, 34)
    for b in bullets[:4]:
        lines = _wrap_px(b, bfont, W - 2 * pad - 34, 3)
        d.ellipse([pad, y + 16, pad + 14, y + 30], fill=accent)
        for line in lines:
            d.text((pad + 34, y), line, font=bfont, fill=th["text"])
            y += 48
        y += 20
    # 底部重點數字小卡：tiles = [{label, value, delta, tone: up/down/muted}]
    if tiles:
        n = len(tiles)
        gap, box_h = 16, 150
        box_w = (W - 2 * pad - gap * (n - 1)) // n
        y0 = max(y + 20, H - 110 - box_h)
        if y0 + box_h <= H - 90:
            for i, t in enumerate(tiles):
                x0 = pad + i * (box_w + gap)
                d.rounded_rectangle([x0, y0, x0 + box_w, y0 + box_h], radius=16, fill=th["panel"])
                col = {"up": th["up"], "down": th["down"]}.get(t.get("tone"), th["muted"])
                d.text((x0 + 18, y0 + 18), t["label"], font=_font(FONT_REGULAR, 22), fill=th["muted"])
                d.text((x0 + 18, y0 + 54), t["value"], font=_font(FONT_BOLD, 34), fill=th["text"])
                d.text((x0 + 18, y0 + 102), t.get("delta", ""), font=_font(FONT_BOLD, 22), fill=col)
    d.text((pad, H - 60), brand.get("handle", ""), font=_font(FONT_REGULAR, 26), fill=th["muted"], anchor="ls")
    d.text((W - pad, H - 60), "往右滑看完整數據 →", font=_font(FONT_REGULAR, 26), fill=th["muted"], anchor="rs")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=95)
    return str(out_path)




def make_summary(title: str, rows: list[dict], conclusion: str, chart_titles: list[str], date: str, label: str,
                 brand: dict, theme: str, out_path: Path, size: str = "4:5", prev_date: str | None = None,
                 lang: str = "zh") -> str:
    """總整理圖卡：以數據為主的一頁看板。

    版面：品牌列 → 標題 → 三個主數字大卡 → 其餘數據兩欄表格（名稱｜數值｜變化）→ 總結 → 本篇圖表 → 頁尾。
    先試排一次量出剩餘高度，再等比放大列高、大卡與間距，讓內容填滿版面、不留大片空白。
    英文版（lang="en"）所有文字換成英文；總結有中文時不放。
    """
    from . import i18n
    en = lang == "en"
    T = (lambda x: i18n.tr(x)) if en else (lambda x: x)
    th = THEMES[theme]
    W, H = SIZES[size]
    small = size == "1:1"
    pad = 56
    tw = W - 2 * pad
    accent = brand.get("accent", th["series"][0])
    R, B = FONT_REGULAR, FONT_BOLD
    footer_top = H - 84

    def chg_color(t: str):
        return th["up"] if "▲" in t else th["down"] if "▼" in t else th["muted"]

    def fit(text: str, f, w: int) -> str:
        return (_wrap_px(text, f, max(20, int(w)), 1) or [""])[0]

    def show_chg(t: str) -> str:
        t = (t or "").strip()
        if not t or t in ("—", "相同") or "→" in t:
            return ""
        return T(t) if en else t.replace(" 個百分點", " 百分點").replace(" 個基點", " 基點")

    seen, data = set(), []
    for r in rows:
        if r.get("cur") not in (None, "", "—") and r["name"] not in seen:
            seen.add(r["name"])
            data.append(r)
    hero, rest = data[:3], data[3:]
    concl = T(conclusion or "")
    if en and re.search(r"[\u4e00-\u9fff]", concl):
        concl = ""
    cf = _font(B, 24)
    concl_lines = _wrap_px(concl, cf, tw - 44, 3 if not small else 2) if concl else []

    def draw(d, sc: float) -> int:
        """sc＝放大比例（1＝最緊湊）。回傳內容最底的 y。"""
        d.rectangle([0, 0, W, 10], fill=accent)
        d.text((pad, 34), T(brand.get("name", "")), font=_font(B, 26), fill=accent)
        d.text((W - pad, 38), f"{date}  ·  {T(label)}", font=_font(R, 22), fill=th["muted"], anchor="ra")
        y = 92
        d.text((pad, y), "SUMMARY" if en else "總整理", font=_font(B, 22), fill=th["muted"])
        y += 34
        tfont = _font(B, 40 if not small else 36)
        for line in _wrap_px(title, tfont, tw, 2):
            d.text((pad, y), line, font=tfont, fill=th["text"])
            y += 54 if not small else 48
        y += int(18 * sc)

        if hero:  # 主數字大卡
            gap, bh = 14, int(132 * min(sc, 1.35))
            bw = (tw - gap * (len(hero) - 1)) // len(hero)
            vf = _font(B, int(40 * min(sc, 1.25)))
            for i, r in enumerate(hero):
                cx = pad + i * (bw + gap)
                d.rounded_rectangle([cx, y, cx + bw, y + bh], radius=14, fill=th["panel"])
                d.rectangle([cx, y + 14, cx + 4, y + bh - 14], fill=accent)
                d.text((cx + 22, y + 16), fit(T(r["name"]), _font(R, 21), bw - 40), font=_font(R, 21), fill=th["muted"])
                d.text((cx + 22, y + bh // 2 + 2), fit(T(str(r["cur"])), vf, bw - 40), font=vf, fill=th["text"],
                       anchor="lm")
                c = show_chg(r.get("text", ""))
                if c:
                    d.text((cx + 22, y + bh - 16), fit(c, _font(B, 20), bw - 40), font=_font(B, 20),
                           fill=chg_color(c), anchor="ls")
            y += bh + int(26 * sc)

        if rest:  # 數據表：兩欄、斑馬紋
            head = ("KEY DATA" if en else "關鍵數據") + (
                (f"  ·  vs {prev_date[5:].replace('-', '/')}" if en else f"（較 {prev_date[5:].replace('-', '/')}）")
                if prev_date else "")
            d.text((pad, y), head, font=_font(B, 22), fill=th["muted"])
            y += 38
            rh = int(50 * sc)
            per_col = (len(rest) + 1) // 2
            cw = (tw - 24) // 2
            nf, vf, gf = _font(R, 21), _font(B, 24), _font(R, 18)
            chgs = [show_chg(r.get("text", "")) for r in rest]
            cwid = min(170, max([int(gf.getlength(c)) for c in chgs if c] or [0]) + 12) if any(chgs) else 0
            for i, (r, c) in enumerate(zip(rest, chgs)):
                col, row = divmod(i, per_col)
                cx, cy = pad + col * (cw + 24), y + row * rh
                mid = cy + (rh - 4) // 2
                if row % 2 == 0:
                    d.rounded_rectangle([cx, cy, cx + cw, cy + rh - 4], radius=8, fill=th["panel"])
                cw_this = cwid if c else 0
                v = fit(T(str(r["cur"])), vf, cw - 150 - cw_this)
                vw = vf.getlength(v)
                d.text((cx + 14, mid), fit(T(r["name"]), nf, cw - vw - cw_this - 44), font=nf, fill=th["muted"],
                       anchor="lm")
                d.text((cx + cw - 14 - cw_this, mid), v, font=vf, fill=th["text"], anchor="rm")
                if c:
                    d.text((cx + cw - 12, mid), fit(c, gf, cwid - 4), font=gf, fill=chg_color(c), anchor="rm")
            y += per_col * rh + int(22 * sc)

        if concl_lines:  # 總結
            d.text((pad, y), "BOTTOM LINE" if en else "總結", font=_font(B, 22), fill=th["muted"])
            y += 36
            lh = int(36 * min(sc, 1.15))
            d.rounded_rectangle([pad, y, W - pad, y + len(concl_lines) * lh + 22], radius=14, outline=accent, width=2)
            yy = y + 11
            for line in concl_lines:
                d.text((pad + 22, yy), line, font=cf, fill=th["text"])
                yy += lh
            y += len(concl_lines) * lh + 22 + int(22 * sc)

        if chart_titles:  # 本篇圖表
            d.text((pad, y), "IN THIS POST" if en else "本篇圖表", font=_font(B, 20), fill=th["muted"])
            y += 32
            x, f = pad, _font(R, 19)
            for t in chart_titles:
                t = T(t)
                w = int(f.getlength(t)) + 28
                if x + w > W - pad:
                    y += 44
                    x = pad
                d.rounded_rectangle([x, y, x + w, y + 34], radius=17, outline=th["grid"], width=2)
                d.text((x + 14, y + 17), t, font=f, fill=th["text"], anchor="lm")
                x += w + 10
            y += 34
        return y

    # 試排：找出能填滿版面的放大比例
    probe = ImageDraw.Draw(Image.new("RGB", (W, H)))
    base = draw(probe, 1.0)
    sc = 1.0
    if base < footer_top - 40:
        lo, hi = 1.0, 1.8
        for _ in range(10):
            mid = (lo + hi) / 2
            if draw(probe, mid) <= footer_top - 24:
                lo = mid
            else:
                hi = mid
        sc = lo

    img = Image.new("RGB", (W, H), th["bg"])
    d = ImageDraw.Draw(img)
    draw(d, sc)
    d.line([pad, H - 70, W - pad, H - 70], fill=th["grid"], width=1)
    d.text((pad, H - 30), brand.get("handle", ""), font=_font(R, 22), fill=th["muted"], anchor="ls")
    d.text((W - pad, H - 30), "For reference only. Not investment advice." if en else "僅供參考，非投資建議",
           font=_font(R, 20), fill=th["muted"], anchor="rs")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=95)
    return str(out_path)
