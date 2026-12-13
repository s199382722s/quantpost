"""用 matplotlib 產生發文用的 PNG 圖表（深色 / 淺色兩套主題）。

配色原則（dataviz）：綠漲紅跌但數字前一律加 ▲▼ 與正負號，顏色不單獨承載意義；
細線條、淡格線、單一 y 軸、直接標註數值。
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

from .config import FONT_BOLD, FONT_REGULAR, INDICES, THEMES  # noqa: E402

font_manager.fontManager.addfont(FONT_REGULAR)
font_manager.fontManager.addfont(FONT_BOLD)
_FAMILY = font_manager.FontProperties(fname=FONT_REGULAR).get_name()
plt.rcParams["font.family"] = [_FAMILY, "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["text.parse_math"] = False  # 美元符號 $ 不當成數學式

W, DPI = 10.8, 150  # 寬 10.8 吋 × 150 dpi = 1620 px，社群與部落格都清楚
# 輸出解析度倍率：精簡版個股（S&P 500 全面涵蓋）用 0.8 → 寬 1296 px，網頁上一樣清楚、檔案小約三成
from contextvars import ContextVar  # noqa: E402
SCALE: ContextVar[float] = ContextVar("SCALE", default=1.0)
COLORS: ContextVar[int] = ContextVar("COLORS", default=256)  # 精簡版用 64 色，再小約兩成


def signed(v: float | None, digits: int = 2, suffix: str = "%") -> str:
    if v is None:
        return "—"
    arrow = "▲" if v > 0 else "▼" if v < 0 else "■"
    return f"{arrow} {v:+.{digits}f}{suffix}"


def _color(th: dict, v: float | None) -> str:
    if v is None or abs(v) < 1e-9:
        return th["flat"]
    return th["up"] if v > 0 else th["down"]


def _fig(th: dict, h: float):
    fig, ax = plt.subplots(figsize=(W, h), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    ax.set_facecolor(th["bg"])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(th["grid"])
    ax.tick_params(colors=th["muted"], labelsize=12, length=0)
    return fig, ax


def _title(fig, th: dict, title: str, subtitle: str = "") -> None:
    # 以「英吋」換算位置，矮圖與高圖的標題間距都一致
    h = fig.get_size_inches()[1]
    # 研究報告式頁首：左上角短色條＋整幅細分隔線
    fig.add_artist(plt.Line2D([0.04, 0.96], [1 - 0.06 / h, 1 - 0.06 / h], transform=fig.transFigure,
                              color=th["grid"], lw=1))
    fig.add_artist(plt.Line2D([0.04, 0.10], [1 - 0.06 / h, 1 - 0.06 / h], transform=fig.transFigure,
                              color=th["series"][0], lw=4, solid_capstyle="butt"))
    fig.text(0.04, 1 - 0.22 / h, title, color=th["text"], fontsize=20, fontweight="bold", va="top",
             fontproperties=font_manager.FontProperties(fname=FONT_BOLD, size=20))
    if subtitle:
        fig.text(0.04, 1 - 0.59 / h, subtitle, color=th["muted"], fontsize=12, va="top")


def _footer(fig, th: dict, brand: dict) -> None:
    fig.text(0.04, 0.02, f"資料來源：Yahoo Finance｜{brand.get('watermark', '')}", color=th["muted"],
             fontsize=10, va="bottom")


# ── 統一版面：圖表區塊與標題左緣對齊，上下留白固定（以英吋計，不受圖高影響）──
LEFT = 0.04          # 與標題、資料來源同一條左緣
TOP_IN = 1.18        # 圖表區塊（含刻度與小標）頂端距離圖片頂端
BOTTOM_IN = 0.50     # 圖表區塊底端距離圖片底端（下方留給資料來源）


def content_top(fig) -> float:
    """側欄表格、註記等要和圖表區塊頂端對齊時用。"""
    return 1 - TOP_IN / fig.get_size_inches()[1]


def tidy(fig) -> None:
    """把所有座標軸（連同刻度文字、軸內小標）整體對齊：左緣貼齊標題、上下留白一致。
    右緣不動（右側常有表格或標註）。有面板底色或關閉座標軸的版面（儀表板、表格）不處理。"""
    axes = [a for a in fig.axes if a.get_visible()]
    if not axes or fig.patches or getattr(fig, "_tidy", True) is False or not all(a.axison for a in axes):
        return
    h = fig.get_size_inches()[1]
    top, bottom = content_top(fig), BOTTOM_IN / h
    for _ in range(3):
        r = fig.canvas.get_renderer()
        boxes = [a.get_tightbbox(r).transformed(fig.transFigure.inverted()) for a in axes]
        ul, ub = min(b.x0 for b in boxes), min(b.y0 for b in boxes)
        ut = max(b.y1 for b in boxes)
        R = max(a.get_position().x1 for a in axes)
        if abs(ul - LEFT) < 0.002 and abs(ub - bottom) < 0.002 and abs(ut - top) < 0.002:
            break
        kx = (R - LEFT) / (R - ul) if R > ul else 1
        ky = (top - bottom) / (ut - ub) if ut > ub else 1
        for a in axes:
            p = a.get_position()
            x0 = R - (R - p.x0) * kx
            x1 = R - (R - p.x1) * kx
            y0 = bottom + (p.y0 - ub) * ky
            y1 = bottom + (p.y1 - ub) * ky
            a.set_position([x0, y0, x1 - x0, y1 - y0])


def _save(fig, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    from . import i18n
    if i18n.is_en():
        i18n.apply(fig)
    try:
        tidy(fig)
    except Exception:  # noqa: BLE001  版面微調失敗不影響出圖
        pass
    if i18n.is_en():
        try:
            i18n.declutter(fig)
        except Exception:  # noqa: BLE001
            pass
    fig.savefig(path, facecolor=fig.get_facecolor(), dpi=DPI * SCALE.get())
    plt.close(fig)
    _shrink_png(path)
    return str(path)


def _shrink_png(path: Path) -> None:
    """圖表只有少數幾種顏色：轉成 256 色調色盤 PNG，檔案約小 60%，肉眼看不出差別（雲端 500 檔個股才放得下）。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            q = im.convert("RGB").quantize(colors=COLORS.get(), method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        q.save(path, "PNG", optimize=True)
    except Exception:  # noqa: BLE001  壓縮失敗就保留原檔
        pass


def bar_pct(rows: list[dict], label_key: str, th: dict, brand: dict, title: str, subtitle: str,
            path: Path, value_key: str = "pct") -> str:
    """水平長條：漲跌幅排序（類股、七巨頭、指數）。"""
    rows = list(reversed(rows))  # 最大值畫在最上面
    n = len(rows)
    fig, ax = _fig(th, max(4.2, 0.62 * n + 2.0))
    fig.subplots_adjust(left=0.24, right=0.86, top=0.84, bottom=0.10)
    vals = [r[value_key] or 0 for r in rows]
    ax.barh(range(n), vals, height=0.62, color=[_color(th, v) for v in vals], zorder=2)
    ax.axvline(0, color=th["muted"], lw=1, zorder=3)
    ax.set_yticks(range(n), [r[label_key] for r in rows], color=th["text"], fontsize=13)
    span = max(abs(min(vals)), abs(max(vals)), 0.5)
    lo, hi = min(min(vals), 0), max(max(vals), 0)
    pad = span * 0.42  # 留給數值標籤（最長的負值標籤不能壓到左側名稱）
    ax.set_xlim(lo - (pad if lo < 0 else span * 0.08), hi + (pad if hi > 0 else span * 0.08))
    ax.xaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.xaxis.set_major_formatter(lambda x, _: f"{x:+.1f}%")
    for i, v in enumerate(vals):
        ax.text(v + (span * 0.04 if v >= 0 else -span * 0.04), i, signed(v),
                va="center", ha="left" if v >= 0 else "right", color=th["text"], fontsize=12)
    _title(fig, th, title, subtitle)
    _footer(fig, th, brand)
    return _save(fig, path)


def index_table(snap: dict, th: dict, brand: dict, path: Path) -> str:
    """四大指數「大數字」卡片：收盤、漲跌點、漲跌幅、近5日、今年以來。"""
    rows = snap["indices"]
    fig = plt.figure(figsize=(W, 6.2), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, "美股四大指數", f"{snap['asof']} 收盤")
    n = len(rows)
    for i, r in enumerate(rows):
        col, row = i % 2, i // 2
        x0, y0, w, h = 0.04 + col * 0.475, 0.50 - row * 0.40, 0.445, 0.34
        box = FancyBboxPatch((x0, y0), w, h, boxstyle="round,pad=0,rounding_size=0.015",
                             transform=fig.transFigure, facecolor=th["panel"], edgecolor="none")
        fig.patches.append(box)
        c = _color(th, r["pct"])
        fig.text(x0 + 0.025, y0 + h - 0.05, f"{r['name_zh']}  {r['name']}", color=th["muted"], fontsize=13, va="top")
        fig.text(x0 + 0.025, y0 + h - 0.115, f"{r['close']:,.2f}", color=th["text"], va="top",
                 fontproperties=font_manager.FontProperties(fname=FONT_BOLD, size=28))
        fig.text(x0 + 0.025, y0 + 0.055, f"{signed(r['pct'])}  ({r['chg']:+,.2f})", color=c, fontsize=15,
                 va="bottom", fontproperties=font_manager.FontProperties(fname=FONT_BOLD, size=15))
        fig.text(x0 + w - 0.025, y0 + 0.055, f"5日 {r['pct_5d']:+.2f}%\n今年 {(r['ytd'] or 0):+.2f}%",
                 color=th["muted"], fontsize=11, ha="right", va="bottom", linespacing=1.5)
    _ = n
    _footer(fig, th, brand)
    return _save(fig, path)


def index_trend(snap: dict, th: dict, brand: dict, path: Path) -> str:
    """近一個月走勢，以首日 = 100 標準化（避免雙 y 軸）。"""
    tr = snap["index_trend"]
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.07, right=0.80, top=0.82, bottom=0.14)
    x = list(range(len(tr["dates"])))
    ends = []
    for i, (t, ys) in enumerate(tr["series"].items()):
        color = th["series"][i % len(th["series"])]
        ax.plot(x, ys, color=color, lw=2, zorder=3)
        ax.scatter([x[-1]], [ys[-1]], s=40, color=color, edgecolor=th["bg"], linewidth=2, zorder=4)
        ends.append([ys[-1], ys[-1], f"{INDICES[t][1]} {ys[-1] - 100:+.1f}%", color])
    # 直接標註終點，並把太靠近的標籤推開，避免重疊
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * 0.075
    ends.sort(key=lambda e: e[0])
    for k in range(1, len(ends)):
        ends[k][1] = max(ends[k][1], ends[k - 1][1] + gap)
    shift = max(0.0, ends[-1][1] - hi + gap / 2)
    for e in ends:
        e[1] -= shift
    for k in range(len(ends) - 2, -1, -1):
        ends[k][1] = min(ends[k][1], ends[k + 1][1] - gap)
    for y_real, y_lab, text, color in ends:
        ax.annotate(text, (x[-1], y_real), xytext=(x[-1] + len(x) * 0.07, y_lab), textcoords="data",
                    va="center", color=th["text"], fontsize=12, annotation_clip=False,
                    arrowprops={"arrowstyle": "-", "color": color, "lw": 1} if abs(y_lab - y_real) > gap * 0.3 else None)
    ax.axhline(100, color=th["muted"], lw=1, ls=(0, (3, 3)), zorder=2)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    step = max(1, len(tr["dates"]) // 6)
    ax.set_xticks(list(x)[::step], tr["dates"][::step])
    _title(fig, th, "近一個月指數走勢", "以首日 = 100 標準化，便於比較相對強弱")
    _footer(fig, th, brand)
    return _save(fig, path)


def breadth(snap: dict, th: dict, brand: dict, path: Path) -> str:
    b = snap["breadth"]
    fig = plt.figure(figsize=(W, 5.6), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    u = "家" if b.get("unit") == "company" else "檔"
    sub = f"{snap['asof']}｜成分股 {b.get('members', b['count'])} {u}" + ("（以公司計）" if u == "家" else "")
    if b.get("count") and b.get("members") and b["count"] != b["members"]:
        sub += f"｜有報價 {b['count']} {u}"
    _title(fig, th, "S&P 500 市場廣度", sub)
    # 上漲 / 下跌家數：單一比例條（兩段之間留 2px 縫）
    ax = fig.add_axes([0.04, 0.58, 0.92, 0.13])
    ax.set_axis_off()
    total = b["advancers"] + b["decliners"] + b["unchanged"]
    a, d = b["advancers"] / total, b["decliners"] / total
    ax.barh(0, a, color=th["up"], height=1)
    ax.barh(0, d, left=1 - d, color=th["down"], height=1)
    ax.set_xlim(0, 1)
    fig.text(0.04, 0.75, f"▲ 上漲 {b['advancers']} {u}", color=th["text"], fontsize=15)
    if b.get("unchanged"):
        fig.text(0.5, 0.75, f"■ 平盤 {b['unchanged']} {u}", color=th["muted"], fontsize=13, ha="center")
    fig.text(0.96, 0.75, f"下跌 {b['decliners']} {u} ▼", color=th["text"], fontsize=15, ha="right")
    stats = [
        ("站上 50 日線", f"{b['above_50dma']:.1f}%"),
        ("站上 200 日線", f"{b['above_200dma']:.1f}%"),
        ("創 52 週新高", f"{b['new_52w_high']} {u}"),
        ("創 52 週新低", f"{b['new_52w_low']} {u}"),
    ]
    for i, (k, v) in enumerate(stats):
        x0 = 0.04 + i * 0.235
        fig.patches.append(FancyBboxPatch((x0, 0.12), 0.215, 0.32, boxstyle="round,pad=0,rounding_size=0.015",
                                          transform=fig.transFigure, facecolor=th["panel"], edgecolor="none"))
        fig.text(x0 + 0.02, 0.38, k, color=th["muted"], fontsize=12, va="top")
        fig.text(x0 + 0.02, 0.17, v, color=th["text"], va="bottom",
                 fontproperties=font_manager.FontProperties(fname=FONT_BOLD, size=22))
    _footer(fig, th, brand)
    return _save(fig, path)


def movers(snap: dict, th: dict, brand: dict, path: Path) -> str:
    b = snap["breadth"]
    rows = b["top_gainers"] + b["top_losers"]
    for r in rows:
        r["label"] = f"{r['ticker']}  {r['name'][:18]}"
    return bar_pct(rows, "label", th, brand, "S&P 500 漲跌幅排行", f"{snap['asof']}｜前五強與前五弱", path)


def cross_asset(snap: dict, th: dict, brand: dict, path: Path) -> str:
    rows = snap["cross_asset"]
    fig = plt.figure(figsize=(W, 6.2), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, "跨資產觀察", f"{snap['asof']}｜利率、美元、商品、加密貨幣")
    for i, r in enumerate(rows):
        col, row = i % 3, i // 3
        x0, y0, w, h = 0.04 + col * 0.31, 0.47 - row * 0.38, 0.29, 0.33
        fig.patches.append(FancyBboxPatch((x0, y0), w, h, boxstyle="round,pad=0,rounding_size=0.015",
                                          transform=fig.transFigure, facecolor=th["panel"], edgecolor="none"))
        if r["mode"] == "bp":
            chg_txt, cv = signed(r["chg_bp"], 1, " bp"), r["chg_bp"]
        elif r["mode"] == "pt":
            chg_txt, cv = f"{signed(r['chg'], 2, '')}  ({r['pct']:+.1f}%)", r["chg"]
        else:
            chg_txt, cv = signed(r["pct"]), r["pct"]
        # 殖利率、VIX 上升不一定是「好」，仍沿用漲跌色但數字附符號
        fig.text(x0 + 0.02, y0 + h - 0.045, r["name_zh"], color=th["muted"], fontsize=12, va="top")
        fig.text(x0 + 0.02, y0 + h - 0.11, r["fmt"].format(r["close"]), color=th["text"], va="top",
                 fontproperties=font_manager.FontProperties(fname=FONT_BOLD, size=22))
        fig.text(x0 + 0.02, y0 + 0.04, chg_txt, color=_color(th, cv), fontsize=13, va="bottom")
    _footer(fig, th, brand)
    return _save(fig, path)
