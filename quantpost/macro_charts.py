"""總經圖表：經濟日曆表、指標儀表板、通膨、就業、利率、焦點事件。

配色：線圖用分類色（固定順序），就業增減用綠/紅並附正負號；
「高於/低於預期」只用文字與 ▲▼ 表示，不上漲跌色（通膨高於預期不代表「好」）。
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

from .charts import DPI, FONT_BOLD, W, _fig, _footer, _save, _title, content_top

BOLD = lambda size: font_manager.FontProperties(fname=FONT_BOLD, size=size)  # noqa: E731


def _foot(fig, th, brand):
    fig.text(0.04, 0.02, f"資料來源：FRED、Nasdaq、經濟日曆｜{brand.get('watermark', '')}", color=th["muted"], fontsize=10)


def _panel(fig, th, x, y, w, h):
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.012",
                                      transform=fig.transFigure, facecolor=th["panel"], edgecolor="none"))


def _surprise_txt(e: dict) -> str:
    s = e.get("surprise")
    if s is None:
        return ""
    if abs(s) < 1e-9:
        return "■ 符合預期"
    return "▲ 高於預期" if s > 0 else "▼ 低於預期"


def calendar_table(events: list[dict], th: dict, brand: dict, title: str, subtitle: str, path: Path) -> str:
    rows = events[:14]
    n = max(len(rows), 1)
    h = 2.0 + 0.52 * n
    fig = plt.figure(figsize=(W, h), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, title, subtitle)
    top = 1 - 1.35 / h
    row_h = 0.52 / h
    cols = [(0.04, "時間（台灣）"), (0.20, "事件"), (0.60, "預期"), (0.71, "前值"), (0.82, "實際")]
    for x, label in cols:
        fig.text(x, top, label, color=th["muted"], fontsize=11, va="center")
    for i, e in enumerate(rows):
        y = top - (i + 1) * row_h
        if i % 2 == 0:
            _panel(fig, th, 0.03, y - row_h / 2, 0.94, row_h)
        dot = "●●" if e["impact"] == "High" else "●"
        fig.text(0.04, y, f"{e['weekday_tw']} {e['tw_time']}", color=th["text"], fontsize=12, va="center")
        fig.text(0.20, y, f"{e['title_zh'][:28]}", color=th["text"], fontsize=13, va="center")
        fig.text(0.555, y, dot, color=th["series"][1] if e["impact"] == "High" else th["muted"], fontsize=9,
                 va="center", ha="right")
        fig.text(0.60, y, e["forecast"] or "—", color=th["text"], fontsize=12, va="center")
        fig.text(0.71, y, e["previous"] or "—", color=th["muted"], fontsize=12, va="center")
        act = e["actual"] or ("待公布" if not e.get("released") else "—")
        fig.text(0.82, y, act, color=th["text"], va="center", fontproperties=BOLD(13) if e["actual"] else None,
                 fontsize=12)
        if e.get("surprise") is not None:
            fig.text(0.965, y, _surprise_txt(e), color=th["muted"], fontsize=10, va="center", ha="right")
    if not events:
        fig.text(0.5, top - row_h, "本期間沒有重要經濟數據", color=th["muted"], fontsize=14, ha="center")
    fig.text(0.96, 0.02, "●● 高影響　● 中影響", color=th["muted"], fontsize=10, ha="right")
    _foot(fig, th, brand)
    return _save(fig, path)


def _spark(ax, values, color, th):
    ax.plot(range(len(values)), values, color=color, lw=1.8)
    ax.scatter([len(values) - 1], [values[-1]], s=16, color=color, zorder=3)
    ax.set_axis_off()
    ax.set_zorder(5)  # 圖卡底板是 figure patch，要把小走勢圖畫在它上面


def dashboard(snap: dict, th: dict, brand: dict, path: Path) -> str:
    keys = ["cpi_yoy", "core_pce_yoy", "unrate", "nfp", "claims", "fed_funds", "us10y", "spread_10y2y"]
    items = [snap["indicators"][k] for k in keys if k in snap["indicators"]]
    fig = plt.figure(figsize=(W, 7.4), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, "總經儀表板", f"{snap['asof']}｜各指標最新公布值與近 3 年走勢")
    for i, it in enumerate(items):
        col, row = i % 4, i // 4
        x0, y0, w, h = 0.04 + col * 0.235, 0.47 - row * 0.40, 0.215, 0.36
        _panel(fig, th, x0, y0, w, h)
        fig.text(x0 + 0.015, y0 + h - 0.035, it["name_zh"], color=th["muted"], fontsize=11, va="top")
        fig.text(x0 + 0.015, y0 + h - 0.09, it["fmt"].format(it["latest"]["value"]), color=th["text"], va="top",
                 fontproperties=BOLD(21))
        ld = datetime.fromisoformat(it["latest"]["date"])
        period = ld.strftime("%Y/%m") if it["series"] not in ("DGS10", "DGS2", "T10Y2Y", "DFEDTARU", "ICSA") \
            else ld.strftime("%m/%d")
        fig.text(x0 + 0.015, y0 + h - 0.175, f"{period}　前值 {it['fmt'].format(it['prev']['value'])}",
                 color=th["muted"], fontsize=10, va="top")
        ax = fig.add_axes([x0 + 0.015, y0 + 0.025, w - 0.03, 0.12])
        _spark(ax, it["history"]["values"], th["series"][0], th)
    _foot(fig, th, brand)
    return _save(fig, path)


def _lines(snap, keys, th, brand, title, subtitle, path, ref=None, ref_label=""):
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.07, right=0.78, top=0.82, bottom=0.12)
    ends = []
    for i, k in enumerate(keys):
        it = snap["indicators"].get(k)
        if not it:
            continue
        xs = [datetime.fromisoformat(d) for d in it["history"]["dates"]]
        ys = it["history"]["values"]
        c = th["series"][i]
        ax.plot(xs, ys, color=c, lw=2, zorder=3, drawstyle="steps-post" if k == "fed_funds" else "default")
        ax.scatter([xs[-1]], [ys[-1]], s=40, color=c, edgecolor=th["bg"], linewidth=2, zorder=4)
        ends.append([xs[-1], ys[-1], ys[-1], f"{it['name_zh']} {it['fmt'].format(ys[-1])}"])
    if ref is not None:
        ax.axhline(ref, color=th["muted"], lw=1, ls=(0, (3, 3)))
        ax.text(ax.get_xlim()[0], ref, f" {ref_label}", color=th["muted"], fontsize=10, va="bottom")
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * 0.065
    ends.sort(key=lambda e: e[1])
    for j in range(1, len(ends)):
        ends[j][2] = max(ends[j][2], ends[j - 1][2] + gap)
    x0, x1 = ax.get_xlim()
    for x, y, yl, text in ends:
        tx = plt.matplotlib.dates.date2num(x) + (x1 - x0) * 0.02
        ax.annotate(text, (x, y), xytext=(tx, yl), textcoords="data", va="center", color=th["text"],
                    fontsize=11, annotation_clip=False)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.1f}%")
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%Y/%m"))
    _title(fig, th, title, subtitle)
    _foot(fig, th, brand)
    return _save(fig, path)


# ── 長期版（參考 Macrotrends）：2000 年起＋衰退期灰底＋右側年度表 ─────────────

def _has_long(snap, keys):
    return all("long" in (snap["indicators"].get(k) or {}) for k in keys if k in snap["indicators"])


def _rec(ax, snap, th):
    for a, b in snap.get("recessions") or []:
        ax.axvspan(datetime.fromisoformat(a), datetime.fromisoformat(b), color=th["muted"], alpha=0.16, lw=0, zorder=0)


def _axes(fig, th, rect):
    ax = fig.add_axes(rect)
    ax.set_facecolor(th["bg"])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(th["grid"])
    ax.tick_params(colors=th["muted"], labelsize=11, length=0)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    return ax


def _years_axis(ax, th, x0, x1):
    ax.set_xlim(x0, x1)
    ax.xaxis.set_major_locator(plt.matplotlib.dates.YearLocator(base=4))
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%Y"))


def _long_lines(snap, keys, short, th, brand, title, subtitle, path, ref=None, ref_label="", fmt="{:.1f}%"):
    from .stock_charts import _side_table
    fig = plt.figure(figsize=(W, 6.9), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    ax = _axes(fig, th, [0.07, 0.11, 0.53, 0.62])
    _rec(ax, snap, th)
    ends, used = [], []
    x0 = x1 = None
    for i, k in enumerate(keys):
        it = snap["indicators"].get(k)
        if not it:
            continue
        xs = [datetime.fromisoformat(d) for d in it["long"]["dates"]]
        ys = it["long"]["values"]
        c = th["series"][i]
        ax.plot(xs, ys, color=c, lw=1.8, zorder=3, drawstyle="steps-post" if k == "fed_funds" else "default")
        ax.scatter([xs[-1]], [ys[-1]], s=36, color=c, edgecolor=th["bg"], linewidth=2, zorder=4)
        ends.append([ys[-1], f"{short[i]} {fmt.format(ys[-1])}", c])
        used.append((i, k, it))
        x0 = min(x0 or xs[0], xs[0])
        x1 = max(x1 or xs[-1], xs[-1])
    if ref is not None:
        ax.axhline(ref, color=th["muted"], lw=1, ls=(0, (3, 3)))
        ax.text(x0, ref, f" {ref_label}", color=th["muted"], fontsize=10, va="bottom")
    _years_axis(ax, th, x0, x1)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    # 圖例：放在圖框上方一排（不壓到線），線段色塊＋文字，不只靠顏色辨識
    xpos = 0.0
    for yv, text, c in ends:
        ax.plot([xpos, xpos + 0.035], [1.05, 1.05], transform=ax.transAxes, color=c, lw=3, clip_on=False,
                solid_capstyle="butt")
        ax.text(xpos + 0.045, 1.05, text, transform=ax.transAxes, color=th["text"], fontsize=11, va="center")
        xpos += 0.06 + 0.024 * len(text)
    # 右側年度表
    years = sorted({y for _, _, it in used for y, _ in it["annual"]})[-12:][::-1]
    look = {k: dict(map(tuple, it["annual"])) for _, k, it in used}
    head = [("年度", "left")] + [(short[i], "right") for i, _, _ in used]
    rows = [[(f"{y}{'*' if y == years[0] and datetime.now().year == y else ''}", None)] +
            [(fmt.format(look[k][y]) if y in look[k] else "—", None) for _, k, _ in used] for y in years]
    _side_table(fig, th, 0.66, 0.96, content_top(fig), head, rows, row_h=0.048, fs=10.5, widths=[0.8] + [1] * len(used))
    note = "基金利率為年底值，殖利率為全年平均" if "fed_funds" in keys else "年度數字為全年平均"
    fig.text(0.66, 0.09, f"{note}；* 今年以來\n灰底為美國經濟衰退期（NBER）", color=th["muted"], fontsize=9.5)
    _title(fig, th, title, subtitle)
    _foot(fig, th, brand)
    return _save(fig, path)


def inflation(snap, th, brand, path):
    keys = ["cpi_yoy", "core_cpi_yoy", "core_pce_yoy"]
    if _has_long(snap, keys):
        return _long_lines(snap, keys, ["CPI", "核心 CPI", "核心 PCE"], th, brand, "通膨長期走勢（2000 年起）",
                           "年增率；虛線為聯準會 2% 目標（以 PCE 衡量）", path, ref=2.0, ref_label="2% 目標")
    return _lines(snap, ["cpi_yoy", "core_cpi_yoy", "core_pce_yoy"], th, brand, "通膨走勢",
                  "年增率；虛線為聯準會 2% 目標（以 PCE 衡量）", path, ref=2.0, ref_label="2% 目標")


def rates(snap, th, brand, path):
    keys = ["fed_funds", "us2y", "us10y"]
    if _has_long(snap, keys):
        return _long_lines(snap, keys, ["基金利率", "2 年債", "10 年債"], th, brand, "利率長期走勢（2000 年起）",
                           "聯邦基金利率上限（2008 年底起）vs. 2 年、10 年期公債殖利率（月底值）", path, fmt="{:.2f}%")
    return _lines(snap, ["fed_funds", "us2y", "us10y"], th, brand, "利率走勢",
                  "聯邦基金利率上限 vs. 2 年、10 年期公債殖利率（月底值）", path)


def labor(snap, th, brand, path):
    if _has_long(snap, ["unrate", "nfp"]) and "unrate" in snap["indicators"]:
        return _labor_long(snap, th, brand, path)
    it = snap["indicators"]["nfp"]
    xs = [datetime.fromisoformat(d) for d in it["history"]["dates"]][-24:]
    ys = it["history"]["values"][-24:]
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.08, right=0.96, top=0.82, bottom=0.12)
    colors = [th["up"] if v >= 0 else th["down"] for v in ys]
    ax.bar(xs, ys, width=20, color=colors, zorder=2)
    ax.axhline(0, color=th["muted"], lw=1, zorder=3)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:+,.0f}K")
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%Y/%m"))
    ax.annotate(f"{xs[-1]:%Y/%m}　{ys[-1]:+,.0f}K", (xs[-1], ys[-1]), xytext=(0, 10 if ys[-1] >= 0 else -16),
                textcoords="offset points", ha="right", color=th["text"], fontsize=12)
    u = snap["indicators"].get("unrate")
    sub = "每月新增就業人數（千人）"
    if u:
        sub += f"｜失業率 {u['latest']['value']:.1f}%（前值 {u['prev']['value']:.1f}%）"
    _title(fig, th, "就業市場：非農新增就業", sub)
    _foot(fig, th, brand)
    return _save(fig, path)


def focus_events(snap: dict, th: dict, brand: dict, path: Path) -> str:
    evs = snap["focus"][:6]
    h = 2.2 + 1.25 * max(len(evs), 1)
    fig = plt.figure(figsize=(W, h), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, "焦點事件與市場反應", "過去 7 天已公布的高影響數據；市場反應為公布當天收盤變化")
    top = 1 - 1.5 / h
    bh = 1.1 / h
    for i, e in enumerate(evs):
        y0 = top - (i + 1) * (bh + 0.12 / h)
        _panel(fig, th, 0.04, y0, 0.92, bh)
        fig.text(0.06, y0 + bh - 0.2 / h, f"{e['title_zh']}", color=th["text"], va="top", fontproperties=BOLD(15))
        fig.text(0.06, y0 + 0.18 / h, f"{e['weekday_tw']} {e['tw_time']}（台灣）", color=th["muted"], fontsize=10)
        for j, (lab, val) in enumerate((("前值", e["previous"]), ("預期", e["forecast"]), ("實際", e["actual"]))):
            x = 0.40 + j * 0.10
            fig.text(x, y0 + bh - 0.22 / h, lab, color=th["muted"], fontsize=10, va="top")
            fig.text(x, y0 + 0.2 / h, val or "—", color=th["text"], fontsize=14,
                     fontproperties=BOLD(14) if lab == "實際" and val else None)
        if e.get("surprise") is not None:
            fig.text(0.70, y0 + bh - 0.22 / h, _surprise_txt(e), color=th["muted"], fontsize=10, va="top")
        r = e.get("reaction")
        same_day_before = any(o["date_et"] == e["date_et"] for o in evs[:i])
        if same_day_before:
            fig.text(0.94, y0 + bh / 2, "（同日）", color=th["muted"], fontsize=11, va="center", ha="right")
        elif r:
            txt = (f"標普 {r['spx_pct']:+.2f}%\n10Y {r['us10y_bp']:+.1f}bp\n美元 {r['dxy_pct']:+.2f}%")
            fig.text(0.94, y0 + bh / 2, txt, color=th["text"], fontsize=11, va="center", ha="right", linespacing=1.4)
        else:
            fig.text(0.94, y0 + bh / 2, "市場反應\n待收盤", color=th["muted"], fontsize=11, va="center", ha="right")
    if not evs:
        fig.text(0.5, top - bh, "過去 7 天沒有已公布的高影響數據", color=th["muted"], fontsize=14, ha="center")
    _foot(fig, th, brand)
    return _save(fig, path)


def _labor_long(snap, th, brand, path):
    from .stock_charts import _side_table
    u, n = snap["indicators"]["unrate"], snap["indicators"]["nfp"]
    fig = plt.figure(figsize=(W, 7.6), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    ax = _axes(fig, th, [0.07, 0.47, 0.53, 0.32])
    _rec(ax, snap, th)
    xs = [datetime.fromisoformat(d) for d in u["long"]["dates"]]
    ys = u["long"]["values"]
    ax.plot(xs, ys, color=th["series"][0], lw=1.8, zorder=3)
    ax.scatter([xs[-1]], [ys[-1]], s=36, color=th["series"][0], edgecolor=th["bg"], linewidth=2, zorder=4)
    ax.annotate(f"{ys[-1]:.1f}%", (xs[-1], ys[-1]), xytext=(6, 8), textcoords="offset points", fontsize=11,
                color=th["text"], annotation_clip=False, fontproperties=BOLD(11))
    _years_axis(ax, th, xs[0], xs[-1])
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    ax.text(0, 1.04, "失業率（2000 年起；灰底為經濟衰退期）", transform=ax.transAxes, color=th["muted"], fontsize=10.5)
    ax2 = _axes(fig, th, [0.07, 0.10, 0.53, 0.26])
    bx = [datetime.fromisoformat(d) for d in n["history"]["dates"]][-24:]
    by = n["history"]["values"][-24:]
    ax2.bar(bx, by, width=20, color=[th["up"] if v >= 0 else th["down"] for v in by], zorder=2)
    ax2.axhline(0, color=th["muted"], lw=1, zorder=3)
    ax2.yaxis.set_major_formatter(lambda v, _: f"{v:+,.0f}K")
    ax2.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%y/%m"))
    ax2.annotate(f"{bx[-1]:%Y/%m}　{by[-1]:+,.0f}K", (bx[-1], by[-1]), xytext=(0, 8 if by[-1] >= 0 else -14),
                 textcoords="offset points", ha="right", color=th["text"], fontsize=11)
    ax2.text(0, 1.05, "非農新增就業（近 24 個月，千人）", transform=ax2.transAxes, color=th["muted"], fontsize=10.5)
    ua, na = dict(map(tuple, u["annual"])), dict(map(tuple, n["annual"]))
    years = sorted(set(ua) | set(na))[-12:][::-1]
    now = datetime.now().year

    def nf(v):
        if v is None:
            return ("—", None)
        return (f"{'▲' if v > 0 else '▼'} {v / 1000:+.2f}M" if abs(v) >= 1000 else f"{'▲' if v > 0 else '▼'} {v:+,.0f}K",
                th["up"] if v > 0 else th["down"])
    rows = [[(f"{y}{'*' if y == now else ''}", None), (f"{ua[y]:.1f}%" if y in ua else "—", None), nf(na.get(y))]
            for y in years]
    _side_table(fig, th, 0.66, 0.96, content_top(fig), [("年度", "left"), ("失業率", "right"), ("全年新增就業", "right")], rows,
                row_h=0.044, fs=10.5, widths=[0.8, 1, 1.4])
    fig.text(0.66, 0.08, "失業率為全年平均；新增就業為全年合計\n* 今年以來", color=th["muted"], fontsize=9.5)
    sub = f"失業率 {u['latest']['value']:.1f}%（前值 {u['prev']['value']:.1f}%）｜2000 年以來平均 {u['avg_since_2000']:.1f}%"
    _title(fig, th, "就業市場：失業率長期走勢與非農新增就業", sub)
    _foot(fig, th, brand)
    return _save(fig, path)
