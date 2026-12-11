"""個股分析圖表：綜合評分、股價與均線、相對強弱、本益比區間、年度基本面、分析師目標價、回檔。

配色：分類色固定順序（本股＝series[0]、大盤＝series[1]、類股＝series[2]）；漲跌與評分用狀態色並附文字；
單一 y 軸；數字一律用文字色。
"""
from __future__ import annotations

from datetime import datetime

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

from .charts import DPI, W, _fig, _save, _title, content_top
from .earnings import fmt_money
from .earnings_charts import _foot, _table
from .macro_charts import BOLD, _panel


def _dates(rows):
    return [datetime.strptime(r, "%Y-%m-%d") for r in rows]


def _xfmt(ax, th, d=None):
    if d:
        ax.set_xlim(d[0], d[-1])
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%y/%m"))
    ax.tick_params(axis="x", colors=th["muted"], labelsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)


def _end_labels(ax, th, x, items, span):
    """items: [(y, 文字, 顏色)]，在右端直接標註，避免重疊。"""
    items = sorted(items, key=lambda i: i[0])
    ys = [i[0] for i in items]
    for j in range(1, len(ys)):
        ys[j] = max(ys[j], ys[j - 1] + span * 0.065)
    for (y, t, c), yl in zip(items, ys):
        ax.plot([x], [y], "o", ms=7, color=c, markeredgecolor=th["bg"], markeredgewidth=2, zorder=4, clip_on=False)
        ax.annotate(t, (x, yl), xytext=(12, 0), textcoords="offset points", va="center", fontsize=11,
                    color=th["text"], annotation_clip=False)


# ── 1. 綜合評分 ─────────────────────────────────────────────

def scorecard(snap, th, brand, path):
    tone_c = {"up": th["up"], "down": th["down"], "flat": th["muted"]}
    icon = {"up": "▲", "down": "▼", "flat": "■"}
    cols = [(0.04, "面向", "left"), (0.15, "判斷", "left"), (0.27, "依據", "left")]
    rows = [[(c["name"], None, True), (f"{icon[c['tone']]} {c['verdict']}", tone_c[c["tone"]], True),
             (c["why"][:46] + ("…" if len(c["why"]) > 46 else ""), th["muted"])] for c in snap["score"]]
    sub = f"{snap['asof']} 收盤 ${snap['price']:,.2f}｜{snap.get('sector_zh') or snap.get('sector', '')}｜市值 {fmt_money(snap.get('cap'))}"
    return _table(th, brand, f"{snap['symbol']} {snap['name']}：個股體檢", sub, cols, rows, path,
                  note="判斷依常用門檻自動產生，描述現況，不是買賣建議", src="Yahoo Finance")


# ── 2. 股價與均線 ────────────────────────────────────────────

def price_chart(snap, th, brand, path):
    px, te = snap["px"], snap["tech"]
    d = _dates([r[0] for r in px])
    fig, ax = _fig(th, 6.4)
    fig.subplots_adjust(left=0.08, right=0.84, top=0.80, bottom=0.10)
    series = [(1, "股價", th["series"][0], 2.2), (2, "50 日線", th["series"][1], 1.6), (3, "200 日線", th["series"][2], 1.6)]
    ends = []
    for k, name, c, lw in series:
        ys = [r[k] if r[k] is not None else float("nan") for r in px]
        ax.plot(d, ys, color=c, lw=lw, zorder=3 if k == 1 else 2)
        if ys[-1] == ys[-1]:
            ends.append((ys[-1], f"{name} ${ys[-1]:,.2f}", c))
    for v, lab in ((te["hi52"], "52 週高"), (te["lo52"], "52 週低")):
        ax.axhline(v, color=th["muted"], lw=1, ls=(0, (4, 4)), zorder=1)
        ax.text(d[0], v, f" {lab} ${v:,.2f} ", color=th["muted"], fontsize=10, va="center",
                bbox={"facecolor": th["bg"], "edgecolor": "none", "pad": 1}, zorder=2)
    lo, hi = ax.get_ylim()
    _end_labels(ax, th, d[-1], ends, hi - lo)
    _xfmt(ax, th, d)
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:,.0f}")
    sub = f"近一年日線｜{te.get('trend', '')}｜距 50 日線 {te['vs50']:+.1f}%、200 日線 {te['vs200']:+.1f}%｜RSI {te['rsi']:.0f}"
    if te.get("cross"):
        sub += f"｜{te['cross']['date'][5:].replace('-', '/')} {te['cross']['type']}"
    _title(fig, th, f"{snap['symbol']} 股價與均線", sub)
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 3. 相對強弱 ─────────────────────────────────────────────

def relative_chart(snap, th, brand, path):
    d = _dates(snap["rel_dates"])
    te = snap["tech"]
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.07, right=0.83, top=0.80, bottom=0.10)
    names = {snap["symbol"]: snap["symbol"], "SPY": "大盤 SPY"}
    if te.get("etf"):
        names[te["etf"]] = f"{te['etf_zh']}類股 {te['etf']}"
    ends = []
    for i, (k, ys) in enumerate(snap["rel_px"].items()):
        c = th["series"][i]
        ys = [v if v is not None else float("nan") for v in ys]
        ax.plot(d, ys, color=c, lw=2.2 if i == 0 else 1.6, zorder=3 - i * 0.1)
        last = next(v for v in reversed(ys) if v == v)
        ends.append((last, f"{names.get(k, k)} {last - 100:+.0f}%", c))
    ax.axhline(100, color=th["muted"], lw=1, zorder=1)
    lo, hi = ax.get_ylim()
    _end_labels(ax, th, d[-1], ends, hi - lo)
    _xfmt(ax, th, d)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}")
    r = te["rel"].get("SPY", {})
    bits = [f"{k} {r[k]:+.1f}" for k in ("1M", "3M", "6M", "1Y") if r.get(k) is not None]
    _title(fig, th, f"{snap['symbol']} 相對強弱", "近一年起點＝100｜相對大盤（百分點）：" + "、".join(bits))
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 4. 估值：本益比區間 ──────────────────────────────────────

def pe_band(snap, th, brand, path):
    ph = snap["valuation"]["pe_hist"]
    va = snap["valuation"]
    d = _dates([r[0] for r in ph["series"]])
    ys = [r[1] for r in ph["series"]]
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.07, right=0.83, top=0.80, bottom=0.10)
    ax.axhspan(ph["p25"], ph["p75"], color=th["series"][0], alpha=0.10, lw=0, zorder=1)
    ax.axhline(ph["med"], color=th["muted"], lw=1, ls=(0, (4, 4)), zorder=2)
    ax.plot(d, ys, color=th["series"][0], lw=2.2, zorder=3)
    ax.plot([d[-1]], [ys[-1]], "o", ms=8, color=th["series"][0], markeredgecolor=th["bg"], markeredgewidth=2, zorder=4)
    lo, hi = ax.get_ylim()
    items = [(ys[-1], f"目前 {ph['cur']:.1f} 倍", th["series"][0])]
    labs = [(ph["med"], f"中位數 {ph['med']:.1f}"), (ph["p75"], f"75 分位 {ph['p75']:.1f}"),
            (ph["p25"], f"25 分位 {ph['p25']:.1f}")]
    span = hi - lo
    placed = []
    for y, t in sorted([(items[0][0], items[0][1])] + labs, key=lambda i: i[0]):
        yl = y if not placed else max(y, placed[-1] + span * 0.07)
        placed.append(yl)
        ax.text(d[-1], yl, f"  {t}", color=th["text"] if t.startswith("目前") else th["muted"], fontsize=11,
                va="center", ha="left", clip_on=False,
                fontproperties=BOLD(11) if t.startswith("目前") else None)
    _xfmt(ax, th, d)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}x")
    extra = []
    if va.get("pe_fwd"):
        extra.append(f"預估本益比 {va['pe_fwd']:.1f} 倍")
    if va.get("peg"):
        extra.append(f"PEG {va['peg']:.2f}")
    pos = "歷史最低區" if ph["pct"] <= 5 else "歷史最高區" if ph["pct"] >= 95 else f"{ph['pct']}% 分位"
    sub = f"股價 ÷ 近四季調整後 EPS 合計｜目前位於{pos}；色帶為 25–75 分位"
    if extra:
        sub += "｜" + "、".join(extra)
    _title(fig, th, f"{snap['symbol']} 本益比歷史區間", sub)
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 5. 估值與體質數字表 ──────────────────────────────────────

def metrics_table(snap, th, brand, path):
    va, fu, ri = snap["valuation"], snap["fund"], snap["risk"]
    x = lambda v, f="{:.1f}", s="": "—" if v is None else f.format(v) + s  # noqa: E731
    left = [("本益比（近四季）", x(va.get("pe_ttm"), "{:.1f}", " 倍")), ("預估本益比", x(va.get("pe_fwd"), "{:.1f}", " 倍")),
            ("股價營收比", x(va.get("ps"), "{:.1f}", " 倍")), ("EV / EBITDA", x(va.get("ev_ebitda"), "{:.1f}", " 倍")),
            ("PEG", x(va.get("peg"), "{:.2f}")), ("自由現金流殖利率", x(va.get("fcf_yield"), "{:.1f}", "%")),
            ("殖利率", x(va.get("div_yield"), "{:.2f}", "%"))]
    nc = fu.get("net_cash")
    right = [("營收年增", x(fu.get("rev_growth"), "{:+.1f}", "%")), ("毛利率", x(fu.get("gross_margin"), "{:.1f}", "%")),
             ("營業利益率", x(fu.get("op_margin"), "{:.1f}", "%")), ("ROE", x(fu.get("roe"), "{:.1f}", "%")),
             ("自由現金流", fmt_money(fu.get("fcf")) if fu.get("fcf") else "—"),
             ("淨現金" if (nc or 0) >= 0 else "淨負債", fmt_money(abs(nc)) if nc is not None else "—"),
             ("年化波動／Beta", f"{ri['vol']:.0f}% ／ {ri.get('beta') or ri.get('beta_yf') or 0:.2f}")]
    n = max(len(left), len(right))
    h = 2.3 + 0.5 * n
    fig = plt.figure(figsize=(W, h), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, f"{snap['symbol']} 估值與財務體質", "估值看「貴不貴」，體質看「撐不撐得住」｜近四季（TTM）數字")
    top = 1 - 1.38 / h
    row_h = 0.5 / h
    for x0, head in ((0.04, "估值"), (0.53, "獲利與體質")):
        fig.text(x0, top, head, color=th["muted"], fontsize=11, va="center")
    for col, (x0, rows) in enumerate(((0.04, left), (0.53, right))):
        for i, (k, v) in enumerate(rows):
            y = top - (i + 1) * row_h
            if i % 2 == 0:
                _panel(fig, th, x0 - 0.01, y - row_h / 2, 0.44, row_h)
            fig.text(x0, y, k, color=th["text"], fontsize=12, va="center")
            fig.text(x0 + 0.42, y, v, color=th["text"], va="center", ha="right", fontproperties=BOLD(13))
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 6. 年度基本面 ────────────────────────────────────────────

def fundamentals_chart(snap, th, brand, path):
    ys = snap["fund"]["years"]
    fig, ax = _fig(th, 6.4)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.78, bottom=0.12)
    keys = [("revenue", "營收"), ("net", "淨利"), ("fcf", "自由現金流")]
    w = 0.26
    for j, (k, name) in enumerate(keys):
        vals = [(y.get(k) or 0) / 1e9 for y in ys]
        xs = [i + (j - 1) * (w + 0.02) for i in range(len(ys))]
        ax.bar(xs, vals, width=w, color=th["series"][j], zorder=2, label=name)
        for xx, v in zip(xs, vals):
            if k == "revenue":
                ax.text(xx, v, f"{v:,.0f}" if v >= 10 else f"{v:,.1f}", ha="center", va="bottom", fontsize=10, color=th["text"])
    labels = [f"FY{y['fy'][2:4]}" + (f"\n營收 {y['rev_yoy']:+.0f}%" if y.get("rev_yoy") is not None else "") for y in ys]
    ax.set_xticks(range(len(ys)), labels, color=th["muted"], fontsize=11)
    ax.axhline(0, color=th["muted"], lw=1, zorder=3)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:,.0f}B")
    ax.legend(loc="upper left", frameon=False, labelcolor=th["text"], fontsize=11, ncol=3)
    lo, hi = ax.get_ylim()
    ax.set_ylim(lo, hi * 1.12)
    fu = snap["fund"]
    sub = "會計年度，單位十億美元"
    if fu.get("rev_cagr3") is not None:
        sub += f"｜近三年營收年複合成長 {fu['rev_cagr3']:+.0f}%"
    if fu.get("fcf_margin") is not None:
        sub += f"｜自由現金流率 {fu['fcf_margin']:.0f}%"
    _title(fig, th, f"{snap['symbol']} 年度營收、淨利與自由現金流", sub)
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 7. 分析師目標價與評等 ─────────────────────────────────────

def analyst_chart(snap, th, brand, path):
    an = snap["analyst"]
    price = snap["price"]
    fig = plt.figure(figsize=(W, 6.4), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    # 上：目標價區間
    ax = fig.add_axes([0.06, 0.50, 0.90, 0.22])
    ax.set_facecolor(th["bg"])
    for s in ax.spines.values():
        s.set_visible(False)
    lo, hi = min(an["low"], price), max(an["high"], price)
    pad = (hi - lo) * 0.08
    ax.set_xlim(lo - pad, hi + pad)
    ax.set_ylim(-1, 1)
    ax.plot([an["low"], an["high"]], [0, 0], color=th["grid"], lw=10, solid_capstyle="round", zorder=1)
    ax.plot([an["low"], an["high"]], [0, 0], color=th["series"][0], lw=3, zorder=2)
    marks = [(an["low"], f"最低\n${an['low']:,.0f}", -1), (an["mean"], f"平均\n${an['mean']:,.0f}", 1),
             (an["high"], f"最高\n${an['high']:,.0f}", -1)]
    for v, t, side in marks:
        ax.plot([v], [0], "o", ms=9, color=th["series"][0], markeredgecolor=th["bg"], markeredgewidth=2, zorder=3)
        ax.text(v, 0.42 * side, t, ha="center", va="bottom" if side > 0 else "top", fontsize=11, color=th["text"])
    ax.plot([price], [0], "D", ms=11, color=th["text"], markeredgecolor=th["bg"], markeredgewidth=2, zorder=4)
    near_mean = abs(price - an["mean"]) < (hi - lo) * 0.15
    ax.text(price, -0.42 if near_mean else 0.42, f"現價\n${price:,.2f}", ha="center",
            va="top" if near_mean else "bottom", fontproperties=BOLD(11), color=th["text"])
    ax.set_xticks([])
    ax.set_yticks([])
    fig._tidy = False  # 這張的小標用整張圖座標排版，不做自動對齊
    fig.text(0.04, 0.76, "12 個月目標價區間", color=th["muted"], fontsize=12)
    # 下：評等分布（近 4 個月）
    dist = list(reversed(an.get("dist") or []))
    fig.text(0.04, 0.40, "評等分布（近 4 個月）", color=th["muted"], fontsize=12)
    if dist:
        ax2 = fig.add_axes([0.14, 0.10, 0.70, 0.27])
        ax2.set_facecolor(th["bg"])
        for s in ax2.spines.values():
            s.set_visible(False)
        cats = [("strongBuy", "強力買進"), ("buy", "買進"), ("hold", "持有"), ("sell", "賣出"), ("strongSell", "強力賣出")]
        colors = [th["up"], th["up"], th["flat"], th["down"], th["down"]]
        alphas = [1, 0.55, 1, 0.55, 1]
        label_p = {"0m": "本月", "-1m": "1 個月前", "-2m": "2 個月前", "-3m": "3 個月前"}
        for i, dd in enumerate(dist):
            left = 0
            for (k, name), c, a in zip(cats, colors, alphas):
                v = dd[k] / dd["total"] * 100 if dd["total"] else 0
                if v > 0:
                    ax2.barh(i, v, left=left, height=0.62, color=c, alpha=a, edgecolor=th["bg"], linewidth=2)
                    if v >= 7:
                        ax2.text(left + v / 2, i, str(dd[k]), ha="center", va="center", fontsize=10,
                                 color="#ffffff" if a == 1 else th["text"])
                left += v
            ax2.text(101, i, f"看多 {dd['bull']}%", va="center", fontsize=11, color=th["text"])
        ax2.set_yticks(range(len(dist)), [label_p.get(dd["period"], dd["period"]) for dd in dist],
                       color=th["muted"], fontsize=11)
        ax2.set_xticks([])
        ax2.set_xlim(0, 100)
        ax2.tick_params(length=0)
        hs = [plt.Rectangle((0, 0), 1, 1, color=c, alpha=a) for c, a in zip(colors, alphas)]
        fig.legend(hs, [n for _, n in cats], loc="lower right", bbox_to_anchor=(0.97, 0.39), ncol=5, frameon=False,
                   labelcolor=th["text"], fontsize=10, handlelength=1, columnspacing=1)
    sub = f"{an['n']} 位分析師｜平均目標價較現價 {an['upside']:+.1f}%｜共識評等「{an['key_zh']}」"
    if an.get("bull_chg"):
        sub += f"｜看多比例近 3 個月 {an['bull_chg']:+d} 個百分點"
    _title(fig, th, f"{snap['symbol']} 分析師目標價與評等", sub)
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 8. 回檔 ──────────────────────────────────────────────────

def drawdown_chart(snap, th, brand, path):
    ri = snap["risk"]
    d = _dates([r[0] for r in ri["dd_series"]])
    v = [r[1] for r in ri["dd_series"]]
    fig, ax = _fig(th, 5.6)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.78, bottom=0.11)
    ax.fill_between(d, v, 0, color=th["down"], alpha=0.18, lw=0, zorder=1)
    ax.plot(d, v, color=th["down"], lw=1.8, zorder=2)
    i = v.index(min(v))
    ax.plot([d[i]], [v[i]], "o", ms=8, color=th["down"], markeredgecolor=th["bg"], markeredgewidth=2, zorder=3)
    ax.annotate(f"最大回檔 ▼ {v[i]:.1f}%（{ri['mdd_date'][5:].replace('-', '/')}）", (d[i], v[i]), xytext=(10, -4),
                textcoords="offset points", fontsize=11, color=th["text"], va="top",
                ha="right" if i > len(v) * 0.7 else "left")
    ax.axhline(0, color=th["muted"], lw=1)
    _xfmt(ax, th)
    ax.yaxis.set_major_formatter(lambda y, _: f"{y:.0f}%")
    ax.set_ylim(min(v) * 1.2 - 2, 3)
    sub = f"距近一年高點的跌幅｜目前 {ri['dd_now']:+.1f}%｜年化波動 {ri['vol']:.0f}%（大盤 {ri.get('spy_vol', 0):.0f}%）"
    if ri.get("beta"):
        sub += f"｜Beta {ri['beta']:.2f}"
    _title(fig, th, f"{snap['symbol']} 回檔與風險", sub)
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


# ── 長期（參考 Macrotrends）：長期股價、長期財報、估值比率多層圖 ─────────────

def _usd(v: float | None) -> str:
    """金額用台灣習慣的「億／兆」。"""
    if v is None:
        return "—"
    a = abs(v)
    s = "-" if v < 0 else ""
    if a >= 1e12:
        return f"{s}{a / 1e12:,.2f} 兆"
    if a >= 1e8:
        return f"{s}{a / 1e8:,.0f} 億" if a >= 1e10 else f"{s}{a / 1e8:,.1f} 億"
    return f"{s}{a / 1e4:,.0f} 萬"


def _recess(ax, snap, th, x0=None):
    for a, b in (snap.get("lt") or {}).get("recessions", []):
        da, db_ = datetime.strptime(a, "%Y-%m-%d"), datetime.strptime(b, "%Y-%m-%d")
        if x0 and db_ < x0:
            continue
        ax.axvspan(da, db_, color=th["muted"], alpha=0.16, lw=0, zorder=0)


def _side_table(fig, th, x0, x1, y_top, head, rows, row_h=0.042, title=None, fs=10.5, widths=None):
    """右側資料表。head: [(標題, ha)]；rows: [[(文字, 顏色或 None)]]。widths：各欄相對寬度。"""
    n = len(head)
    widths = widths or [1] * n
    tot, acc, xs = sum(widths), 0, []
    for wd, h in zip(widths, head):
        left = x0 + (x1 - x0) * acc / tot
        acc += wd
        xs.append(x0 + (x1 - x0) * acc / tot if h[1] == "right" else left)
    y = y_top
    if title:
        fig.text(x0, y, title, color=th["text"], fontsize=12, va="top", fontproperties=BOLD(12))
        y -= row_h * 1.1
    for (t, ha), x in zip(head, xs):
        fig.text(x, y, t, color=th["muted"], fontsize=fs - 0.5, va="top", ha=ha)
    y -= row_h * 0.75
    fig.add_artist(plt.Line2D([x0, x1], [y, y], transform=fig.transFigure, color=th["text"], lw=0.8))
    y -= row_h * 0.25
    for r in rows:
        for (t, c), x, (_, ha) in zip(r, xs, head):
            fig.text(x, y, t, color=c or th["text"], fontsize=fs, va="top", ha=ha)
        y -= row_h
        fig.add_artist(plt.Line2D([x0, x1], [y + row_h * 0.18, y + row_h * 0.18], transform=fig.transFigure,
                                  color=th["grid"], lw=0.6))
    return y


def _chg(th, v):
    if v is None:
        return ("—", th["muted"])
    return (f"{'▲' if v > 0 else '▼' if v < 0 else '■'} {v:+.1f}%", th["up"] if v > 0 else th["down"] if v < 0 else th["muted"])


def _year_axis(ax, th, d):
    ax.set_xlim(d[0], d[-1])
    span = (d[-1] - d[0]).days / 365.25
    ax.xaxis.set_major_locator(mdates.YearLocator(base=2 if span <= 12 else 4))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.tick_params(axis="x", colors=th["muted"], labelsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)


def _logy(ax, lo, hi, dense=True):
    if hi / max(lo, 1e-9) > 12:
        ax.set_yscale("log")
        from matplotlib.ticker import FuncFormatter, LogLocator
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5) if dense else (1,)))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}" if v >= 1 else f"${v:.2f}"))
        ax.yaxis.set_minor_locator(plt.NullLocator())
        return True
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:,.0f}")
    return False


def long_price(snap, th, brand, path):
    lt = snap["lt"]
    d = _dates([r[0] for r in lt["price"]])
    ys = [r[1] for r in lt["price"]]
    fig = plt.figure(figsize=(W, 6.8), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    ax = fig.add_axes([0.07, 0.11, 0.55, 0.66])
    ax.set_facecolor(th["bg"])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(th["grid"])
    ax.tick_params(colors=th["muted"], labelsize=11, length=0)
    _recess(ax, snap, th)
    ax.plot(d, ys, color=th["series"][0], lw=2, zorder=3)
    ax.plot([d[-1]], [ys[-1]], "o", ms=8, color=th["series"][0], markeredgecolor=th["bg"], markeredgewidth=2, zorder=4)
    log = _logy(ax, min(ys), max(ys))
    _year_axis(ax, th, d)
    i_hi = max(range(len(ys)), key=lambda i: ys[i])
    ax.annotate(f"高點 ${ys[i_hi]:,.0f}", (d[i_hi], ys[i_hi]), xytext=(0, 8), textcoords="offset points",
                ha="center", fontsize=10, color=th["muted"])
    # 右側：年度表（近 12 年）
    py = lt["price_years"][-12:][::-1]
    rows = [[(f"{r['year']}{'*' if r['ytd'] else ''}", None), (f"${r['close']:,.2f}", None), _chg(th, r["chg"])] for r in py]
    _side_table(fig, th, 0.67, 0.96, content_top(fig), [("年度", "left"), ("年底收盤", "right"), ("全年漲跌", "right")], rows,
                row_h=0.048)
    fig.text(0.67, 0.09, "* 今年以來；灰底為美國經濟衰退期（NBER）", color=th["muted"], fontsize=9.5)
    tot = lt["total"]
    sub = f"月收盤價（已調整分割）{'，對數刻度' if log else ''}｜{tot['since'][:4]} 年以來 {tot['x']:,.1f} 倍"
    if tot.get("cagr") is not None:
        sub += f"、年化 {tot['cagr']:+.1f}%"
    _title(fig, th, f"{snap['symbol']} 長期股價走勢（{d[0]:%Y}–{d[-1]:%Y}）", sub)
    _foot(fig, th, brand, "Yahoo Finance、FRED")
    return _save(fig, path)


def long_fin(snap, th, brand, path):
    fin = snap["lt"]["fin"]
    ys = fin["years"][-15:]
    fig = plt.figure(figsize=(W, 7.4), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    ax = fig.add_axes([0.08, 0.40, 0.52, 0.38])
    ax2 = fig.add_axes([0.08, 0.10, 0.52, 0.22])
    for a in (ax, ax2):
        a.set_facecolor(th["bg"])
        for side in ("top", "right", "left"):
            a.spines[side].set_visible(False)
        a.spines["bottom"].set_color(th["grid"])
        a.tick_params(colors=th["muted"], labelsize=10, length=0)
        a.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    x = list(range(len(ys)))
    w = 0.38
    rev = [y["revenue"] / 1e9 for y in ys]
    net = [(y.get("net") or 0) / 1e9 for y in ys]
    ax.bar([i - w / 2 - 0.01 for i in x], rev, width=w, color=th["series"][0], zorder=2, label="營收")
    ax.bar([i + w / 2 + 0.01 for i in x], net, width=w, color=th["series"][1], zorder=2, label="淨利")
    ax.axhline(0, color=th["muted"], lw=1, zorder=3)
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:,.0f}B")
    ax.set_xticks(x, [""] * len(x))
    ax.legend(loc="upper left", frameon=False, labelcolor=th["text"], fontsize=10.5, ncol=2)
    lo, hi = ax.get_ylim()
    ax.set_ylim(lo, hi * 1.12)
    ax.text(len(x) - 1 - w / 2, rev[-1], f"{rev[-1]:,.0f}" if rev[-1] >= 10 else f"{rev[-1]:,.1f}", ha="center",
            va="bottom", fontsize=10, color=th["text"])
    eps = [y.get("eps") for y in ys]
    ax2.bar(x, [e or 0 for e in eps], width=0.6, color=[th["series"][2] if (e or 0) >= 0 else th["down"] for e in eps], zorder=2)
    ax2.axhline(0, color=th["muted"], lw=1, zorder=3)
    ax2.yaxis.set_major_formatter(lambda v, _: f"${v:,.2f}" if abs(v) < 10 else f"${v:,.0f}")
    step = 1 if len(ys) <= 10 else 2
    ax2.set_xticks(x, [y["fy"][2:] if i % step == (len(ys) - 1) % step else "" for i, y in enumerate(ys)], fontsize=10)
    ax2.text(0, 1.02, "稀釋 EPS（美元，已調整分割）", transform=ax2.transAxes, color=th["muted"], fontsize=10)
    # 右側：年度表（近 10 年）
    rows = []
    for y in ys[-10:][::-1]:
        rows.append([(y["fy"], None), (_usd(y["revenue"]), None), _chg(th, y.get("rev_yoy")),
                     (f"{y['net_margin']:.0f}%" if y.get("net_margin") is not None else "—", None),
                     (f"${y['eps']:.2f}" if y.get("eps") is not None else "—", None)])
    _side_table(fig, th, 0.645, 0.97, content_top(fig), [("年度", "left"), ("營收", "right"), ("年增", "right"),
                                              ("淨利率", "right"), ("EPS", "right")], rows, row_h=0.052, fs=10,
                widths=[1.05, 1.25, 1.3, 0.85, 0.9])
    sub = f"會計年度，SEC 10-K 申報數字（GAAP）"
    if fin.get("rev_cagr"):
        sub += f"｜近 {fin['rev_cagr']['n']} 年營收年複合成長 {fin['rev_cagr']['v']:+.1f}%"
    _title(fig, th, f"{snap['symbol']} 長期營收、淨利與 EPS（{ys[0]['fy']}–{ys[-1]['fy']}）", sub)
    _foot(fig, th, brand, "SEC EDGAR")
    return _save(fig, path)


def valuation_layers(snap, th, brand, path):
    lt = snap["lt"]
    ra = lt["ratios"]
    keys = [k for k in ("pe", "ps") if k in ra]
    names = {"pe": ("本益比", "股價 ÷ 近四季稀釋 EPS"), "ps": ("股價營收比", "市值 ÷ 近四季營收"),
             "pb": ("股價淨值比", "市值 ÷ 股東權益")}
    start = min(ra[k]["series"][0][0] for k in keys)
    px = [r for r in lt["price"] if r[0] >= start]
    d0 = _dates([r[0] for r in px])
    fig = plt.figure(figsize=(W, 8.2), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    n = 1 + len(keys)
    top, bottom, gap = 0.82, 0.08, 0.05
    hgt = (top - bottom - gap * (n - 1)) / n
    axes = []
    for i in range(n):
        a = fig.add_axes([0.08, top - (i + 1) * hgt - i * gap, 0.56, hgt])
        a.set_facecolor(th["bg"])
        for side in ("top", "right", "left"):
            a.spines[side].set_visible(False)
        a.spines["bottom"].set_color(th["grid"])
        a.tick_params(colors=th["muted"], labelsize=10, length=0)
        axes.append(a)
    ax = axes[0]
    _recess(ax, snap, th, d0[0])
    ax.plot(d0, [r[1] for r in px], color=th["text"], lw=1.6, zorder=3)
    _logy(ax, min(r[1] for r in px), max(r[1] for r in px), dense=False)
    # 文字一律綁在各自的面板上（x 用整張圖座標、y 用面板座標），版面微調移動面板時文字跟著走，永遠對齊
    from matplotlib.transforms import blended_transform_factory as _blend
    from .charts import LEFT
    rowT = lambda a: _blend(fig.transFigure, a.transAxes)  # noqa: E731
    ax.text(LEFT, 1.04, "股價（月收盤）", transform=rowT(ax), color=th["muted"], fontsize=10.5)
    for a, k, c in zip(axes[1:], keys, th["series"]):
        s = ra[k]
        d = _dates([r[0] for r in s["series"]])
        v = [min(r[1], s["cap"]) for r in s["series"]]
        # 資料中斷（缺季報）超過 4 個月就斷線，不畫成一條斜線
        for i in range(len(d) - 1, 0, -1):
            if (d[i] - d[i - 1]).days > 120:
                d.insert(i, d[i - 1] + (d[i] - d[i - 1]) / 2)
                v.insert(i, float("nan"))
        _recess(a, snap, th, d0[0])
        a.plot(d, v, color=c, lw=1.8, zorder=3)
        a.axhline(s["med"], color=th["muted"], lw=1, ls=(0, (4, 4)), zorder=2)
        a.plot([d[-1]], [v[-1]], "o", ms=7, color=c, markeredgecolor=th["bg"], markeredgewidth=2, zorder=4)
        a.annotate(f"{s['cur']:.1f}x", (d[-1], v[-1]), xytext=(8, 0), textcoords="offset points", va="center",
                   fontsize=10.5, color=th["text"], annotation_clip=False, fontproperties=BOLD(10.5))
        a.yaxis.set_major_formatter(lambda y, _: f"{y:.0f}x")
        a.text(LEFT, 1.04, f"{names[k][0]}（{names[k][1]}）", transform=rowT(a), color=th["muted"], fontsize=10.5)
        a.set_ylim(0, max(x for x in v if x == x) * 1.1)
    for a in axes:
        _year_axis(a, th, d0)
    for a in axes[:-1]:
        a.tick_params(axis="x", labelbottom=False)
    axes[-1].tick_params(axis="x", pad=9)  # 年份別和最下面的「0x」擠在一起
    # 右側：估值摘要，每個比率對齊它自己的面板（小標同一條基線）；股價淨值比沒有圖，放在股價那一列
    X1, X2 = 0.70, 0.84

    def block(a, k, dy=0):
        s = ra[k]
        pos = "近年最低區" if s["pct"] <= 5 else "近年最高區" if s["pct"] >= 95 else f"{s['pct']}% 分位"
        T = rowT(a)
        kw = dict(xycoords=T, textcoords="offset points", annotation_clip=False)
        a.annotate(names[k][0], (X1, 1.04), xytext=(0, dy), color=th["muted"], fontsize=10.5, va="baseline", **kw)
        a.annotate(f"{s['cur']:.1f} 倍", (X1, 1.04), xytext=(0, dy - 7), color=th["text"], fontsize=17, va="top",
                   fontproperties=BOLD(17), **kw)
        a.annotate(pos, (X2, 1.04), xytext=(0, dy - 12), color=th["text"], fontsize=10.5, va="top", **kw)
        a.annotate(f"中位 {s['med']:.1f}｜區間 {s['lo']:.1f}–{s['hi']:.1f}", (X1, 1.04), xytext=(0, dy - 36),
                   color=th["muted"], fontsize=9.5, va="top", **kw)

    ax.text(X1, 1.04, "估值位置（近 10 年）", transform=rowT(ax), color=th["text"], fontsize=12,
            fontproperties=BOLD(12))
    if "pb" in ra:
        block(ax, "pb", dy=-26)
    for a, k in zip(axes[1:], keys):
        block(a, k)
    axes[-1].text(X1, 0, "TTM＝近四季合計（GAAP）\n虛線為 10 年中位數；灰底為經濟衰退期", transform=rowT(axes[-1]),
                  color=th["muted"], fontsize=9.5, va="bottom")
    _title(fig, th, f"{snap['symbol']} 估值歷史：股價 vs 估值比率", "上層股價、下層估值比率共用時間軸；比率越低代表相對獲利或營收越便宜")
    _foot(fig, th, brand, "Yahoo Finance、SEC EDGAR")
    return _save(fig, path)
