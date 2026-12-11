"""財報圖表：本週財報結果表、驚喜 vs 股價反應、財報行事曆；個股的 EPS、營收、利潤率、歷次財報反應、分析師預估。

配色：股價反應用綠漲紅跌並一律附 ▲▼ 與正負號；EPS 驚喜只用文字與 ▲▼（中性色）；
營收、EPS、利潤率等數量用分類色（固定順序），單一 y 軸。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .charts import DPI, W, _color, _fig, _save, _title, signed
from .earnings import fmt_cap, fmt_eps, fmt_money
from .macro_charts import BOLD, _panel


def _foot(fig, th, brand, src="Nasdaq、Yahoo Finance"):
    fig.text(0.04, 0.02, f"資料來源：{src}｜{brand.get('watermark', '')}", color=th["muted"], fontsize=10)


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _surprise(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{'▲' if v > 0 else '▼' if v < 0 else '■'} {v:+.1f}%"


def _table(th, brand, title, subtitle, cols, rows, path, empty="沒有資料", note="", src="Nasdaq、Yahoo Finance"):
    """cols: [(x, 標題, ha)]；rows: [[(文字, 顏色或 None, 粗體?) ...]]"""
    n = max(len(rows), 1)
    h = 2.1 + 0.5 * n
    fig = plt.figure(figsize=(W, h), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    _title(fig, th, title, subtitle)
    top = 1 - 1.38 / h
    row_h = 0.5 / h
    for x, label, ha in cols:
        fig.text(x, top, label, color=th["muted"], fontsize=11, va="center", ha=ha)
    for i, cells in enumerate(rows):
        y = top - (i + 1) * row_h
        if i % 2 == 0:
            _panel(fig, th, 0.03, y - row_h / 2, 0.94, row_h)
        for (x, _, ha), cell in zip(cols, cells):
            text, color, bold = (cell + (None, False))[:3] if isinstance(cell, tuple) else (cell, None, False)
            kw = {"fontproperties": BOLD(13)} if bold else {"fontsize": 12}
            fig.text(x, y, text, color=color or th["text"], va="center", ha=ha, **kw)
    if not rows:
        fig.text(0.5, top - row_h, empty, color=th["muted"], fontsize=14, ha="center", va="center")
    if note:
        fig.text(0.96, 0.02, note, color=th["muted"], fontsize=10, ha="right")
    _foot(fig, th, brand, src)
    return _save(fig, path)


# ── 財報週報 ─────────────────────────────────────────────────────────

def results_table(snap, th, brand, path):
    cols = [(0.04, "公司", "left"), (0.36, "公布（美東）", "left"), (0.62, "EPS 預期", "right"),
            (0.735, "EPS 實際", "right"), (0.845, "驚喜", "right"), (0.965, "股價反應", "right")]
    rows = []
    for r in snap["results"]:
        rx = r["reaction"]
        rows.append([
            (f"{r['symbol']}  {_cut(r['name'], 18)}", None, False),
            (f"{r['weekday_tw']} {r['timing_zh']}", th["muted"]),
            (fmt_eps(r["eps_est"]), th["muted"]),
            (fmt_eps(r["eps_act"]), None, True),
            (_surprise(r["surprise"]), None),
            (signed(rx) if rx is not None else "待開盤", _color(th, rx) if rx is not None else th["muted"], rx is not None),
        ])
    sc = snap["scorecard"]
    sub = f"{snap['past_range']}｜市值 {fmt_cap(snap['min_cap'])} 以上｜{sc['n']} 家公布、{sc['beats']} 家 EPS 優於預期"
    return _table(th, brand, "本週財報成績單", sub, cols, rows, path, "過去一週沒有大型公司公布財報",
                  note="EPS 為調整後；股價反應＝財報後第一個交易日漲跌幅")


def reaction_scatter(snap, th, brand, path):
    pts = snap["reactions"]
    fig, ax = _fig(th, 7.4)
    fig.subplots_adjust(left=0.1, right=0.95, top=0.84, bottom=0.14)
    xs = [r["surprise"] for r in pts]
    ys = [r["reaction"] for r in pts]
    ax.axhline(0, color=th["muted"], lw=1, zorder=1)
    ax.axvline(0, color=th["muted"], lw=1, zorder=1)
    ax.scatter(xs, ys, s=90, color=[_color(th, y) for y in ys], edgecolor=th["bg"], linewidth=2, zorder=3)
    xr = max(max(abs(x) for x in xs), 2) * 1.3
    yr = max(max(abs(y) for y in ys), 2) * 1.3
    ax.set_xlim(min(-xr * 0.25, min(xs) * 1.3), xr)
    ax.set_ylim(-yr, yr)
    _place_labels(fig, ax, pts, th)
    ax.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:+.0f}%")
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}%")
    ax.set_xlabel("EPS 驚喜幅度（實際 vs 預期）", color=th["muted"], fontsize=12)
    ax.set_ylabel("財報後股價反應", color=th["muted"], fontsize=12)
    q = sum(1 for x, y in zip(xs, ys) if x > 0 and y < 0)
    _title(fig, th, "財報驚喜 vs 股價反應", f"{snap['past_range']}｜{len(pts)} 家｜優於預期但股價下跌：{q} 家")
    _foot(fig, th, brand)
    return _save(fig, path)


def _place_labels(fig, ax, pts, th):
    """標籤避讓：每個點依序試 8 個位置（右、左、上、下、四個斜角），選第一個不和其他標籤、點重疊的。"""
    fig.canvas.draw()
    to_px = ax.transData.transform
    to_data = ax.transData.inverted().transform
    char_w, line_h, gap = 13.0, 30.0, 16.0  # 11pt @150dpi 的近似像素
    dots = [to_px((r["surprise"], r["reaction"])) for r in pts]
    boxes: list[tuple[float, float, float, float]] = []

    def hit(b):
        x0, y0, x1, y1 = b
        if any(not (x1 < c[0] or x0 > c[2] or y1 < c[1] or y0 > c[3]) for c in boxes):
            return True
        return any(x0 - 9 < dx < x1 + 9 and y0 - 9 < dy < y1 + 9 for dx, dy in dots)

    for r, (px, py) in sorted(zip(pts, dots), key=lambda z: -abs(z[0]["reaction"])):
        text = f"{r['symbol']} {r['reaction']:+.1f}%"
        w = len(text) * char_w + 6
        cands = [(gap, 0, "left"), (-gap, 0, "right"), (0, line_h * 0.8, "center"), (0, -line_h * 0.8, "center"),
                 (gap, line_h * 0.8, "left"), (gap, -line_h * 0.8, "left"), (-gap, line_h * 0.8, "right"),
                 (-gap, -line_h * 0.8, "right")]
        chosen = None
        for dx, dy, ha in cands:
            x0 = px + dx if ha == "left" else px + dx - w if ha == "right" else px - w / 2
            box = (x0, py + dy - line_h / 2, x0 + w, py + dy + line_h / 2)
            if not hit(box):
                chosen = (dx, dy, ha, box)
                break
        if chosen is None:  # 都擠滿了：放右邊稍遠處，畫一條引線
            dx, dy, ha = gap * 2.5, line_h * 1.2, "left"
            chosen = (dx, dy, ha, (px + dx, py + dy - line_h / 2, px + dx + w, py + dy + line_h / 2))
        dx, dy, ha, box = chosen
        boxes.append(box)
        tx, ty = to_data((px + dx, py + dy))
        far = abs(dx) > gap * 2 or abs(dy) > line_h
        ax.annotate(text, (r["surprise"], r["reaction"]), xytext=(tx, ty), textcoords="data", va="center", ha=ha,
                    fontsize=11, color=th["text"],
                    arrowprops={"arrowstyle": "-", "color": th["muted"], "lw": 0.8} if far else None)


def upcoming_table(rows_in, th, brand, title, subtitle, path):
    cols = [(0.04, "日期（美東）", "left"), (0.19, "時段", "left"), (0.27, "公司", "left"),
            (0.69, "市值", "right"), (0.82, "EPS 預期", "right"), (0.965, "去年同期", "right")]
    rows = [[(r["weekday_tw"], None), (r["timing_zh"], th["muted"]),
             (f"{r['symbol']}  {_cut(r['name'], 26)}", None, True), (fmt_cap(r["cap"]), th["muted"]),
             (fmt_eps(r["eps_est"]), None), (fmt_eps(r.get("last_year_eps")), th["muted"])] for r in rows_in]
    return _table(th, brand, title, subtitle, cols, rows, path, "這段期間沒有大型公司公布財報",
                  note="盤前≈台灣當天晚上，盤後≈台灣隔天清晨")


# ── 個股財報 ─────────────────────────────────────────────────────────

def _qlabel(d: str) -> str:
    return f"{d[2:4]}/{d[5:7]}"


def eps_chart(snap, th, brand, path):
    reps = snap["eps"]
    fig, ax = _fig(th, 6.4)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.80, bottom=0.12)
    x = range(len(reps))
    act = [r["eps_act"] for r in reps]
    est = [r["eps_est"] for r in reps]
    ax.bar(x, act, width=0.6, color=th["series"][0], zorder=2)
    ax.scatter(x, [e if e is not None else float("nan") for e in est], marker="_", s=900, linewidths=2.5,
               color=th["text"], zorder=3)
    top = max(a for a in act if a is not None)
    for i, r in enumerate(reps):
        if r["surprise"] is not None:
            ax.text(i, max(r["eps_act"], r["eps_est"] or 0) + top * 0.03, f"{r['surprise']:+.1f}%",
                    ha="center", va="bottom", fontsize=10, color=th["muted"])
    ax.text(len(reps) - 1, act[-1] / 2, fmt_eps(act[-1]), ha="center", va="center", fontsize=11,
            color="#ffffff", fontproperties=BOLD(11))
    ax.set_xticks(list(x), [_qlabel(r["date"]) for r in reps], color=th["muted"], fontsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:.2f}")
    ax.set_ylim(min(0, min(a for a in act if a is not None) * 1.2), top * 1.18)
    ax.legend(handles=[Patch(color=th["series"][0], label="實際 EPS"),
                       Line2D([], [], color=th["text"], lw=2.5, label="市場預期")],
              loc="upper left", frameon=False, labelcolor=th["text"], fontsize=11, ncol=2)
    s = snap["stats"]
    _title(fig, th, f"{snap['symbol']} 每股盈餘：實際 vs 預期",
           f"調整後 EPS，依公布日期｜近 {s['n']} 次有 {s['beats']} 次優於預期，連續 {s['streak']} 次；數字為驚喜幅度")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def _stale(snap) -> bool:
    """財報表最新一季是否還沒更新到最近一次公布的那季。"""
    q, latest = snap["quarters"], snap.get("latest")
    if not q or not latest:
        return False
    return (date.fromisoformat(latest["date"]) - date.fromisoformat(q[-1]["q"])).days > 75


def revenue_chart(snap, th, brand, path):
    qs = snap["quarters"]
    fig, ax = _fig(th, 6.4)
    fig.subplots_adjust(left=0.09, right=0.97, top=0.80, bottom=0.12)
    labels = [_qlabel(q["q"]) for q in qs]
    vals = [q["revenue"] / 1e9 for q in qs]
    ax.bar(range(len(vals)), vals, width=0.6, color=th["series"][0], zorder=2)
    est = next((e for e in snap["estimates"] if e["period"] == "0q"), None)
    stale = _stale(snap)
    if est and est.get("rev_avg") and not stale:
        i = len(vals)
        ax.bar([i], [est["rev_avg"] / 1e9], width=0.6, facecolor="none", edgecolor=th["series"][0],
               hatch="///", lw=1.5, zorder=2)
        ax.text(i, est["rev_avg"] / 1e9 * 1.02, f"預估 {fmt_money(est['rev_avg'])}", ha="center", va="bottom",
                fontsize=10, color=th["muted"])
        labels.append("下一季")
    for i, (q, v) in enumerate(zip(qs, vals)):
        txt = fmt_money(q["revenue"])
        if q.get("rev_yoy") is not None:
            txt += f"\n年增 {q['rev_yoy']:+.0f}%"
        ax.text(i, v * 1.02, txt, ha="center", va="bottom", fontsize=10, color=th["text"])
    ax.set_xticks(range(len(labels)), labels, color=th["muted"], fontsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"${v:,.0f}B")
    shown_est = [est["rev_avg"] / 1e9] if est and est.get("rev_avg") and not stale else []
    ax.set_ylim(0, max(vals + shown_est) * 1.25)
    sub = "依會計季度結束月份；斜線為分析師對下一季的平均預估"
    if stale:
        sub = "依會計季度結束月份｜最新一季的財報表尚未更新（通常晚幾天）"
    _title(fig, th, f"{snap['symbol']} 季營收", sub)
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def margins_chart(snap, th, brand, path):
    qs = snap["quarters"]
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.08, right=0.82, top=0.80, bottom=0.12)
    x = list(range(len(qs)))
    ends = []
    for i, (k, name) in enumerate((("gross_margin", "毛利率"), ("op_margin", "營業利益率"), ("net_margin", "淨利率"))):
        ys = [q.get(k) for q in qs]
        if all(v is None for v in ys):
            continue
        c = th["series"][i]
        ax.plot(x, [float("nan") if v is None else v for v in ys], color=c, lw=2, marker="o", ms=7,
                markeredgecolor=th["bg"], markeredgewidth=2, zorder=3)
        last = next(v for v in reversed(ys) if v is not None)
        ends.append([last, last, f"{name} {last:.1f}%"])
    lo, hi = ax.get_ylim()
    ends.sort(key=lambda e: e[0])
    for j in range(1, len(ends)):
        ends[j][1] = max(ends[j][1], ends[j - 1][1] + (hi - lo) * 0.07)
    for y, yl, t in ends:
        ax.annotate(t, (x[-1], y), xytext=(x[-1] + 0.25, yl), textcoords="data", va="center", fontsize=11,
                    color=th["text"], annotation_clip=False)
    ax.set_xticks(x, [_qlabel(q["q"]) for q in qs], color=th["muted"], fontsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0f}%")
    _title(fig, th, f"{snap['symbol']} 利潤率", "GAAP 財報數字，依會計季度結束月份")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def reaction_history(snap, th, brand, path):
    reps = [r for r in snap["eps"] if r["reaction"] is not None]
    fig, ax = _fig(th, 6.2)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.80, bottom=0.12)
    vals = [r["reaction"] for r in reps]
    ax.bar(range(len(vals)), vals, width=0.6, color=[_color(th, v) for v in vals], zorder=2)
    ax.axhline(0, color=th["muted"], lw=1, zorder=3)
    span = max(max(abs(v) for v in vals), 2)
    for i, v in enumerate(vals):
        ax.text(i, v + (span * 0.04 if v >= 0 else -span * 0.04), f"{'▲' if v > 0 else '▼'}{v:+.1f}%",
                ha="center", va="bottom" if v >= 0 else "top", fontsize=10, color=th["text"])
    ax.set_ylim(-span * 1.3, span * 1.3)
    ax.set_xticks(range(len(reps)), [_qlabel(r["date"]) for r in reps], color=th["muted"], fontsize=11)
    ax.yaxis.grid(True, color=th["grid"], lw=0.8, zorder=0)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:+.0f}%")
    s = snap["stats"]
    _title(fig, th, f"{snap['symbol']} 歷次財報後股價反應",
           f"財報後第一個交易日漲跌幅｜平均波動 ±{s['avg_abs_move']:.1f}%｜{s['up']} 漲 {s['down']} 跌")
    _foot(fig, th, brand, "Yahoo Finance")
    return _save(fig, path)


def outlook_table(snap, th, brand, path):
    cols = [(0.04, "期間", "left"), (0.30, "EPS 預估", "right"), (0.46, "區間", "right"),
            (0.59, "EPS 年增", "right"), (0.76, "營收預估", "right"), (0.88, "營收年增", "right"),
            (0.965, "分析師", "right")]
    pct = lambda v: "—" if v is None else f"{v:+.1f}%"  # noqa: E731
    rows = [[(e["label"], None, True), (fmt_eps(e["eps_avg"]), None, True),
             (f"{fmt_eps(e['eps_low'])}–{fmt_eps(e['eps_high'])}", th["muted"]), (pct(e["eps_growth"]), None),
             (fmt_money(e["rev_avg"]), None), (pct(e["rev_growth"]), None), (str(e["n"]), th["muted"])]
            for e in snap["estimates"]]
    up = snap.get("upcoming")
    sub = f"下次財報：{up['weekday_tw']} {up['timing_zh']}（{up['date']}）" if up else "分析師共識（平均值）"
    return _table(th, brand, f"{snap['symbol']} 分析師預估", sub, cols, rows, path, "沒有分析師預估資料",
                  note="「本季」指尚未公布的這一季")
