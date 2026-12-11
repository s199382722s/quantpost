"""量化週報圖表：訊號總覽、類股輪動（RRG、熱力表）、因子、動能、市場寬度、風險偏好、波動度、季節性。

配色：熱力表是「發散」配色（漲＝綠、跌＝紅、0 附近接近底色），每格都印出帶正負號的數字，顏色只是輔助；
線圖用分類色（固定順序）並直接標註；季節性只用一個顏色強調本月，其他月份用中性灰。
"""
from __future__ import annotations

from datetime import datetime

import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb

from .charts import DPI, W, _fig, _save, _title
from .earnings_charts import _cut, _table
from .macro_charts import BOLD


def _foot(fig, th, brand, src="Yahoo Finance、Wikipedia（成分股）"):
    fig.text(0.04, 0.02, f"資料來源：{src}｜{brand.get('watermark', '')}", color=th["muted"], fontsize=10)


def _sg(v, d=1, suffix="%"):
    if v is None:
        return "—"
    return f"{'▲' if v > 0 else '▼' if v < 0 else '■'} {v:+.{d}f}{suffix}"


def _mix(a: str, b: str, t: float) -> tuple:
    ca, cb = to_rgb(a), to_rgb(b)
    return tuple(ca[i] + (cb[i] - ca[i]) * t for i in range(3))


# ── 訊號總覽 ─────────────────────────────────────────────────────────

def _status(th, st):
    if st is None:
        return "◆ 風格", th["series"][0]
    return {1: ("▲ 偏多", th["up"]), 0: ("■ 中性", th["muted"]), -1: ("▼ 偏空", th["down"])}[st]


def signal_table(snap, th, brand, path):
    sg = snap["signals"]
    cols = [(0.04, "指標", "left"), (0.17, "讀數", "left"), (0.45, "訊號", "left"), (0.54, "解讀", "left")]
    rows = []
    for x in sg["items"]:
        lab, c = _status(th, x["status"])
        rows.append([(x["name"], None, True), (x["value"], None), (lab, c, True), (_cut(x["note"], 34), th["muted"])])
    sub = f"{snap['asof']}｜綜合判斷：{sg['overall']}（{sg['pos']} 項偏多、{sg['neu']} 項中性、{sg['neg']} 項偏空）"
    return _table(th, brand, "量化訊號總覽", sub, cols, rows, path,
                  note="門檻為常用經驗值；訊號描述現況，不是買賣建議", src="Yahoo Finance、Wikipedia（成分股）")


# ── 動能 ─────────────────────────────────────────────────────────────

def _mom_table(rows, th, brand, title, subtitle, path):
    cols = [(0.04, "#", "left"), (0.075, "公司", "left"), (0.39, "類股", "left"), (0.60, "12-1 報酬", "right"),
            (0.70, "年化波動", "right"), (0.80, "風險調整", "right"), (0.895, "近 1 月", "right"),
            (0.965, "200日線", "right")]
    body = [[(str(i + 1), th["muted"]), (f"{r['ticker']}  {_cut(r['name'], 17)}", None, True), (r["sector"], th["muted"]),
             (f"{r['mom']:+.0f}%", None), (f"{r['vol']:.0f}%", th["muted"]), (f"{r['score']:+.2f}", None, True),
             (f"{r['r1m']:+.1f}%", th["muted"]), ("✓ 站上" if r["above200"] else "✗ 跌破",
                                                  th["text"] if r["above200"] else th["muted"])]
            for i, r in enumerate(rows)]
    return _table(th, brand, title, subtitle, cols, body, path,
                  note="風險調整＝12-1 報酬 ÷ 年化波動；12-1＝過去 12 個月報酬扣掉最近 1 個月",
                  src="Yahoo Finance、Wikipedia（成分股）")


def momentum_leaders(snap, th, brand, path):
    m = snap["momentum"]
    sec = "、".join(f"{x['sector']} {x['count']}" for x in m["top_decile_sectors"][:3])
    return _mom_table(m["top"], th, brand, "動能領先股（風險調整）",
                      f"S&P 500 成分股 {m['universe']} 家｜前 10% 以{sec} 家最多", path)


def momentum_laggards(snap, th, brand, path):
    m = snap["momentum"]
    return _mom_table(m["bottom"], th, brand, "動能落後股（風險調整）",
                      f"S&P 500 成分股｜12-1 報酬中位數 {m['median']:+.1f}%", path)


def momentum_deciles(snap, th, brand, path):
    """兩張並排小圖：1 個月、3 個月前依動能分組後，各組之後的平均報酬。"""
    d = snap["momentum"]["deciles"]
    fig, axes = plt.subplots(1, 2, figsize=(W, 6.2), dpi=DPI, sharey=True)
    fig.patch.set_facecolor(th["bg"])
    fig.subplots_adjust(left=0.08, right=0.97, top=0.76, bottom=0.14, wspace=0.08)
    allv = d["1M"]["avg"] + d["3M"]["avg"]
    span = max(abs(v) for v in allv)
    for ax, key, label in ((axes[0], "1M", "過去 1 個月"), (axes[1], "3M", "過去 3 個月")):
        x = d[key]
        ax.set_facecolor(th["bg"])
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(th["grid"])
        ax.tick_params(colors=th["muted"], labelsize=11, length=0)
        vals = x["avg"]
        ax.bar(range(1, 11), vals, width=0.66, color=[_color_of(th, v) for v in vals], zorder=2)
        ax.axhline(0, color=th["muted"], lw=1, zorder=3)
        for k, v in enumerate(vals, start=1):
            ax.text(k, v + (span * 0.04 if v >= 0 else -span * 0.04), f"{v:+.1f}", ha="center",
                    va="bottom" if v >= 0 else "top", fontsize=9, color=th["text"])
        ax.set_xticks(range(1, 11), ["最弱", "2", "3", "4", "5", "6", "7", "8", "9", "最強"], fontsize=10)
        ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}%")
        ax.set_ylim(-span * 1.3, span * 1.3)
        sp = x["spread"]
        ax.set_title(f"{label}（{x['since'][5:].replace('-', '/')} 分組）｜最強－最弱 {sp:+.1f} 個百分點",
                     color=th["text"], fontsize=12, loc="left", pad=10)
    _title(fig, th, "動能因子檢驗",
           "依 12-1 動能把成分股分成 10 組，看分組之後各組的平均報酬｜價差為正＝動能延續，為負＝動能反轉")
    _foot(fig, th, brand)
    return _save(fig, path)


def _color_of(th, v):
    return th["flat"] if abs(v) < 1e-9 else th["up"] if v > 0 else th["down"]


# ── 熱力表 ───────────────────────────────────────────────────────────

def _heat(rows, th, brand, title, subtitle, path, unit="%", note=""):
    keys = [("1W", "1 週"), ("1M", "1 個月"), ("3M", "3 個月"), ("6M", "6 個月"), ("YTD", "今年以來")]
    n = len(rows)
    h = 2.2 + 0.56 * n
    fig = plt.figure(figsize=(W, h), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, title, subtitle)
    top = 1 - 1.4 / h
    row_h = 0.56 / h
    x0, cw = 0.30, 0.134
    for j, (_, label) in enumerate(keys):
        fig.text(x0 + cw * j + cw / 2, top, label, color=th["muted"], fontsize=11, ha="center", va="center")
    caps = {k: max([abs(r[k]) for r in rows if r.get(k) is not None] + [0.5]) for k, _ in keys}
    for i, r in enumerate(rows):
        y = top - (i + 1) * row_h
        fig.text(0.04, y, r["name"], color=th["text"], fontsize=13, va="center")
        fig.text(0.255, y, r["ticker"], color=th["muted"], fontsize=10, va="center", ha="right")
        for j, (k, _) in enumerate(keys):
            v = r.get(k)
            if v is None:
                face = th["panel"]
            else:
                s = min(abs(v) / caps[k], 1.0)
                face = _mix(th["panel"], th["up"] if v > 0 else th["down"], 0.12 + 0.5 * s) if abs(v) >= 0.05 \
                    else th["panel"]
            fig.patches.append(plt.Rectangle((x0 + cw * j + 0.003, y - row_h / 2 + 0.003 / h * 10),
                                             cw - 0.006, row_h - 0.006 / h * 10, transform=fig.transFigure,
                                             facecolor=face, edgecolor="none"))
            txt = "—" if v is None else (f"0.0{unit}" if abs(v) < 0.05 else f"{v:+.1f}{unit}")
            fig.text(x0 + cw * j + cw / 2, y, txt, color=th["text"],
                     ha="center", va="center", fontsize=12)
    if note:
        fig.text(0.96, 0.02, note, color=th["muted"], fontsize=10, ha="right")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def sector_heat(snap, th, brand, path):
    return _heat(snap["sectors"], th, brand, "類股輪動", f"{snap['asof']}｜11 大類股 SPDR ETF 報酬，依近 1 個月排序",
                 path, note="綠＝上漲、紅＝下跌，顏色越深幅度越大（各欄分開比較）")


def factor_heat(snap, th, brand, path):
    spy = snap["spy"]
    sub = f"相對標普500（SPY）的超額報酬，單位：百分點｜SPY 本身：1 個月 {spy['1M']:+.1f}%、今年 {spy['YTD']:+.1f}%"
    return _heat(snap["factors"], th, brand, "因子表現", sub, path, unit="",
                 note="正值＝跑贏 SPY；動能 MTUM、品質 QUAL、價值 VLUE、低波動 USMV、小型股 IWM、等權重 RSP")


# ── 線圖 ─────────────────────────────────────────────────────────────

def _two_lines(dates, series, th, brand, title, subtitle, path, ref=None, fmt="{:.0f}%", src="Yahoo Finance"):
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.07, right=0.80, top=0.80, bottom=0.12)
    xs = [datetime.fromisoformat(d) for d in dates]
    ends = []
    for i, (label, ys) in enumerate(series):
        c = th["series"][i]
        ax.plot(xs, ys, color=c, lw=2, zorder=3)
        ax.scatter([xs[-1]], [ys[-1]], s=40, color=c, edgecolor=th["bg"], linewidth=2, zorder=4)
        ends.append([ys[-1], ys[-1], f"{label} {fmt.format(ys[-1])}", c])
    if ref is not None:
        ax.axhline(ref, color=th["muted"], lw=1, ls=(0, (3, 3)), zorder=2)
    lo, hi = ax.get_ylim()
    ends.sort(key=lambda e: e[0])
    for j in range(1, len(ends)):
        ends[j][1] = max(ends[j][1], ends[j - 1][1] + (hi - lo) * 0.07)
    x1 = plt.matplotlib.dates.date2num(xs[-1]) + (plt.matplotlib.dates.date2num(xs[-1]) -
                                                  plt.matplotlib.dates.date2num(xs[0])) * 0.02
    span = plt.matplotlib.dates.date2num(xs[-1]) - plt.matplotlib.dates.date2num(xs[0])
    for y, yl, t, c in ends:  # 色塊標識系列、文字用文字色
        ax.annotate("━", (xs[-1], y), xytext=(x1, yl), textcoords="data", va="center", fontsize=11,
                    color=c, annotation_clip=False)
        ax.annotate(t, (xs[-1], y), xytext=(x1 + span * 0.035, yl), textcoords="data", va="center", fontsize=11,
                    color=th["text"], annotation_clip=False)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: fmt.format(v))
    ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%Y/%m"))
    _title(fig, th, title, subtitle)
    _foot(fig, th, brand, src)
    return _save(fig, path)


def breadth_chart(snap, th, brand, path):
    """上：站上 50／200 日線比例；下：每日淨新高（新高家數－新低家數）。兩張小圖共用時間軸，各自一個 y 軸。"""
    h = snap["health"]
    lt = h["latest"]
    xs = [datetime.fromisoformat(d) for d in h["dates"]]
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(W, 7.6), dpi=DPI, sharex=True,
                                 gridspec_kw={"height_ratios": [2.2, 1], "hspace": 0.12})
    fig.patch.set_facecolor(th["bg"])
    fig.subplots_adjust(left=0.08, right=0.80, top=0.82, bottom=0.10)
    for a in (ax, bx):
        a.set_facecolor(th["bg"])
        for side in ("top", "right", "left"):
            a.spines[side].set_visible(False)
        a.spines["bottom"].set_color(th["grid"])
        a.tick_params(colors=th["muted"], labelsize=11, length=0)
        a.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ends = []
    for i, (label, ys) in enumerate((("站上 50 日線", h["above_50"]), ("站上 200 日線", h["above_200"]))):
        c = th["series"][i]
        ax.plot(xs, ys, color=c, lw=2, zorder=3)
        ax.scatter([xs[-1]], [ys[-1]], s=40, color=c, edgecolor=th["bg"], linewidth=2, zorder=4)
        ends.append([ys[-1], ys[-1], f"{label} {ys[-1]:.0f}%", c])
    ax.axhline(50, color=th["muted"], lw=1, ls=(0, (3, 3)), zorder=2)
    lo, hi = ax.get_ylim()
    ends.sort(key=lambda e: e[0])
    for j in range(1, len(ends)):
        ends[j][1] = max(ends[j][1], ends[j - 1][1] + (hi - lo) * 0.09)
    n0, n1 = plt.matplotlib.dates.date2num(xs[0]), plt.matplotlib.dates.date2num(xs[-1])
    for y, yl, t, c in ends:
        ax.annotate("━", (xs[-1], y), xytext=(n1 + (n1 - n0) * 0.02, yl), textcoords="data", va="center",
                    fontsize=11, color=c, annotation_clip=False)
        ax.annotate(t, (xs[-1], y), xytext=(n1 + (n1 - n0) * 0.055, yl), textcoords="data", va="center",
                    fontsize=11, color=th["text"], annotation_clip=False)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    net = h["net_highs"]
    bx.bar(xs, net, width=1.0, color=[_color_of(th, v) for v in net], zorder=2)
    bx.axhline(0, color=th["muted"], lw=1, zorder=3)
    bx.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}")
    bx.text(1.01, 0.5, f"淨新高\n（新高－新低）\n今日 {net[-1]:+d}", transform=bx.transAxes, fontsize=11,
            color=th["text"], va="center")
    bx.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%Y/%m"))
    sub = (f"S&P 500 成分股｜一個月前：50 日 {lt['above_50_1m']:.0f}%、200 日 {lt['above_200_1m']:.0f}%"
           f"｜近 5 日新高 {h['new_highs_5d']}、新低 {h['new_lows_5d']} 檔次")
    _title(fig, th, "市場寬度", sub)
    _foot(fig, th, brand)
    return _save(fig, path)


def rrg_chart(snap, th, brand, path):
    pts = snap["rrg"]
    fig, ax = _fig(th, 8.4)
    fig.subplots_adjust(left=0.09, right=0.96, top=0.85, bottom=0.11)
    xs = [v for p in pts for v in p["tail_x"]]
    ys = [v for p in pts for v in p["tail_y"]]
    dx = max(abs(max(xs) - 100), abs(min(xs) - 100), 1) * 1.2
    dy = max(abs(max(ys) - 100), abs(min(ys) - 100), 1) * 1.2
    ax.set_xlim(100 - dx, 100 + dx)
    ax.set_ylim(100 - dy, 100 + dy)
    # 四個象限淡底色＋名稱（中性灰，不用漲跌色）
    for (x0, y0), name in (((100, 100), "領先"), ((100, 100 - dy), "轉弱"), ((100 - dx, 100 - dy), "落後"),
                           ((100 - dx, 100), "改善")):
        ax.add_patch(plt.Rectangle((x0, y0), dx, dy, facecolor=th["panel"] if name in ("領先", "落後") else th["bg"],
                                   edgecolor="none", zorder=0))
        ax.text(x0 + (dx * 0.97 if x0 >= 100 else dx * 0.03), y0 + (dy * 0.95 if y0 >= 100 else dy * 0.05), name,
                ha="right" if x0 >= 100 else "left", va="top" if y0 >= 100 else "bottom", fontsize=14,
                color=th["muted"], fontproperties=BOLD(14))
    ax.axhline(100, color=th["muted"], lw=1, zorder=1)
    ax.axvline(100, color=th["muted"], lw=1, zorder=1)
    c = th["series"][0]
    for p in pts:
        ax.plot(p["tail_x"], p["tail_y"], color=c, lw=1.2, alpha=0.35, zorder=2)
        ax.scatter(p["tail_x"][:-1], p["tail_y"][:-1], s=8, color=c, alpha=0.35, zorder=2)
        ax.scatter([p["x"]], [p["y"]], s=80, color=c, edgecolor=th["bg"], linewidth=2, zorder=4)

    _labels(fig, ax, [(p["x"], p["y"], p["name"]) for p in pts], th)
    ax.set_xlabel("相對強弱（類股 ÷ SPY，相對 10 週均值）→ 越右越強", color=th["muted"], fontsize=11)
    ax.set_ylabel("相對動能（4 週變化）→ 越上越在加速", color=th["muted"], fontsize=11)
    q = {}
    for p in pts:
        q.setdefault(p["quadrant"], []).append(p["name"])
    sub = "、".join(f"{k} {len(q[k])}" for k in ("領先", "改善", "轉弱", "落後") if q.get(k)) + " 個類股"
    _title(fig, th, "類股相對輪動（RRG）", f"週資料（平滑後），尾巴為近 4 週軌跡，通常依 改善→領先→轉弱→落後 順時針輪動｜{sub}")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def _labels(fig, ax, pts, th, fontsize=11):
    """通用標籤避讓：每個點試 8 個位置，挑第一個不和其他標籤、點重疊的；都不行就拉引線放遠一點。"""
    fig.canvas.draw()
    to_px, to_data = ax.transData.transform, ax.transData.inverted().transform
    em = fontsize * DPI / 72
    line_h, gap = em * 1.35, em * 0.7
    dots = [to_px((x, y)) for x, y, _ in pts]
    boxes: list = []

    def hit(b):
        x0, y0, x1, y1 = b
        if any(not (x1 < c[0] or x0 > c[2] or y1 < c[1] or y0 > c[3]) for c in boxes):
            return True
        return any(x0 - 8 < dx < x1 + 8 and y0 - 8 < dy < y1 + 8 for dx, dy in dots)

    for (x, y, text), (px, py) in zip(pts, dots):
        w = sum(em if ord(ch) > 0x2E80 else em * 0.55 for ch in text) + 4
        cands = [(gap, 0, "left"), (-gap, 0, "right"), (0, line_h, "center"), (0, -line_h, "center"),
                 (gap, line_h, "left"), (gap, -line_h, "left"), (-gap, line_h, "right"), (-gap, -line_h, "right"),
                 (gap * 2, line_h * 2, "left"), (-gap * 2, -line_h * 2, "right"), (gap * 2, -line_h * 2, "left"),
                 (-gap * 2, line_h * 2, "right")]
        chosen = None
        for dx, dy, ha in cands:
            bx0 = px + dx if ha == "left" else px + dx - w if ha == "right" else px - w / 2
            box = (bx0, py + dy - line_h / 2, bx0 + w, py + dy + line_h / 2)
            if not hit(box):
                chosen = (dx, dy, ha, box)
                break
        if chosen is None:
            dx, dy, ha = gap * 3, line_h * 2.5, "left"
            chosen = (dx, dy, ha, (px + dx, py + dy - line_h / 2, px + dx + w, py + dy + line_h / 2))
        dx, dy, ha, box = chosen
        boxes.append(box)
        tx, ty = to_data((px + dx, py + dy))
        far = abs(dx) > gap * 1.5 or abs(dy) > line_h * 1.5
        ax.annotate(text, (x, y), xytext=(tx, ty), textcoords="data", va="center", ha=ha, fontsize=fontsize,
                    color=th["text"], zorder=6,
                    arrowprops={"arrowstyle": "-", "color": th["muted"], "lw": 0.8} if far else None)


def risk_chart(snap, th, brand, path):
    """風險偏好小圖：四組比值，各自以 6 個月前＝100。"""
    rs = snap["risk"]
    fig, axes = plt.subplots(2, 2, figsize=(W, 7.4), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    fig.subplots_adjust(left=0.07, right=0.97, top=0.80, bottom=0.10, hspace=0.55, wspace=0.18)
    for ax, r in zip(axes.flat, rs):
        ax.set_facecolor(th["bg"])
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(th["grid"])
        ax.tick_params(colors=th["muted"], labelsize=10, length=0)
        xs = [datetime.fromisoformat(d) for d in r["dates"]]
        ax.plot(xs, r["values"], color=th["series"][0], lw=2, zorder=3)
        ax.axhline(100, color=th["muted"], lw=1, ls=(0, (3, 3)), zorder=2)
        ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
        ax.xaxis.set_major_formatter(plt.matplotlib.dates.DateFormatter("%m月"))
        lab, col = _status(th, r["status"])
        ax.set_title(f"{r['name']}｜{r['desc']}（{r['pair']}）", color=th["text"], fontsize=12, loc="left", pad=22)
        ax.text(0, 1.03, f"{lab}　近 20 日 {r['ch20']:+.1f}%　{'站上' if r['above_ma50'] else '跌破'} 50 日均線",
                transform=ax.transAxes, fontsize=10, color=col)
    on = sum(1 for r in rs if r["status"] > 0)
    _title(fig, th, "風險偏好", f"比值上升＝資金偏向風險資產｜{on}／{len(rs)} 項偏多｜以 6 個月前＝100")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def vol_chart(snap, th, brand, path):
    v = snap["vol"]
    lt = v["latest"]
    sub = (f"VIX＝選擇權隱含的預期波動；實現波動＝標普500 近 20 日實際波動（年化）"
           f"｜VIX 位於過去一年第 {lt['vix_pct_rank']} 百分位")
    return _two_lines(v["dates"], [("VIX", v["vix"]), ("實現波動", v["rv"])], th, brand, "波動度", sub, path,
                      fmt="{:.1f}")


# ── 季節性 ───────────────────────────────────────────────────────────

def season_chart(snap, th, brand, path):
    s = snap["season"]
    ms = s["months"]
    fig, ax = _fig(th, 6.4)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.80, bottom=0.12)
    vals = [m["avg"] for m in ms]
    colors = [th["series"][0] if m["month"] in (s["current"], s["next"]) else th["flat"] for m in ms]
    ax.bar(range(12), vals, width=0.62, color=colors, zorder=2)
    ax.axhline(0, color=th["muted"], lw=1, zorder=3)
    span = max(abs(v) for v in vals)
    for i, m in enumerate(ms):
        v = m["avg"]
        bold = m["month"] in (s["current"], s["next"])
        ax.text(i, v + (span * 0.05 if v >= 0 else -span * 0.05), f"{v:+.2f}%\n上漲 {m['win']}%",
                ha="center", va="bottom" if v >= 0 else "top", fontsize=10, color=th["text"] if bold else th["muted"],
                **({"fontproperties": BOLD(10)} if bold else {}))
    ax.set_ylim(min(0, min(vals)) - span * 0.45, max(vals) + span * 0.5)
    ax.set_xticks(range(12), [m["label"] for m in ms], color=th["muted"], fontsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.1f}%")
    cur = ms[s["current"] - 1]
    _title(fig, th, "標普500 季節性",
           f"{s['since']} 年以來各月平均報酬與上漲機率（藍色為本月與下個月）｜本月至今 {s['mtd']:+.2f}%，"
           f"歷史平均 {cur['avg']:+.2f}%")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)
