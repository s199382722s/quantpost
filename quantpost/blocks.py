"""內容積木：每個積木 = 一張圖（可無）+ 一段文字。發文時可自由勾選組合。

新增積木只要在 BLOCKS 加一筆，並提供 chart 函式（或 None）與 template 文字函式。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import charts


def _s(v: float | None, d: int = 2) -> str:
    return "—" if v is None else f"{v:+.{d}f}%"


# ── 規則式文字（沒有 AI 時的備援；也提供 AI 寫稿時的事實基礎） ─────────────

def t_indices(s: dict) -> str:
    parts = [f"{r['name_zh']} {r['close']:,.2f}（{_s(r['pct'])}）" for r in s["indices"]]
    best = max(s["indices"], key=lambda r: r["pct"])
    worst = min(s["indices"], key=lambda r: r["pct"])
    return "、".join(parts) + f"。表現最強為{best['name_zh']}，最弱為{worst['name_zh']}。"


def t_trend(s: dict) -> str:
    ser = s["index_trend"]["series"]
    from .config import INDICES
    txt = "、".join(f"{INDICES[t][1]} {v[-1] - 100:+.1f}%" for t, v in ser.items())
    return f"近一個月累計：{txt}。"


def t_sectors(s: dict) -> str:
    sec = s["sectors"]
    top = "、".join(f"{r['name_zh']}（{_s(r['pct'])}）" for r in sec[:3])
    bot = "、".join(f"{r['name_zh']}（{_s(r['pct'])}）" for r in sec[-3:][::-1])
    up = sum(1 for r in sec if r["pct"] > 0)
    if up == 0:  # 全部下跌：最強的是「抗跌」不是「領漲」
        return f"11 大類股全數下跌。最抗跌：{top}；跌最深：{bot}。"
    if up == len(sec):
        return f"11 大類股全數上漲。領漲：{top}；漲幅最小：{bot}。"
    return f"11 大類股 {up} 漲 {len(sec) - up} 跌。領漲：{top}；落後：{bot}。"


def t_breadth(s: dict) -> str:
    b = s.get("breadth")
    if not b:
        return ""
    u = "家" if b.get("unit") == "company" else "檔"
    txt = (f"S&P 500 成分股 {b['advancers']} {u}上漲、{b['decliners']} {u}下跌"
           + (f"、{b['unchanged']} {u}平盤" if b.get("unchanged") else "")
           + f"；站上 50 日線比例 {b['above_50dma']:.1f}%、站上 200 日線 {b['above_200dma']:.1f}%"
           + (f"（以有 200 日資料的 {b['n_200dma']} {u}計）" if b.get("n_200dma") and b["n_200dma"] < b["count"] else "")
           + f"；創 52 週新高 {b['new_52w_high']} {u}、新低 {b['new_52w_low']} {u}。")
    if b.get("unit") == "company":
        txt += f"統計以 {b['members']} 家公司為準（同一家公司的兩種股票只算一次）。"
    return txt


def t_movers(s: dict) -> str:
    b = s.get("breadth")
    if not b:
        return ""
    g = "、".join(f"{r['ticker']}（{_s(r['pct'])}）" for r in b["top_gainers"][:3])
    l_ = "、".join(f"{r['ticker']}（{_s(r['pct'])}）" for r in b["top_losers"][:3])
    return f"漲幅前段：{g}；跌幅前段：{l_}。"


def t_mag7(s: dict) -> str:
    m = s["mag7"]
    return "七巨頭：" + "、".join(f"{r['name_zh']} {_s(r['pct'])}" for r in m) + "。"


def t_cross(s: dict) -> str:
    out = []
    for r in s["cross_asset"]:
        if r["mode"] == "bp":
            out.append(f"{r['name_zh']} {r['fmt'].format(r['close'])}（{r['chg_bp']:+.1f}bp）")
        else:
            out.append(f"{r['name_zh']} {r['fmt'].format(r['close'])}（{_s(r['pct'])}）")
    return "；".join(out) + "。"


# ── 總經積木的規則式文字 ───────────────────────────────────────────────

def _ev_line(e: dict) -> str:
    parts = [f"{e['weekday_tw']} {e['tw_time']} {e['title_zh']}"]
    if e.get("forecast"):
        parts.append(f"預期 {e['forecast']}")
    if e.get("previous"):
        parts.append(f"前值 {e['previous']}")
    if e.get("actual"):
        parts.append(f"實際 {e['actual']}")
    return "，".join(parts)


def t_calendar(s: dict) -> str:
    evs = [e for e in s["week"] if e["impact"] == "High"] or s["week"]
    return "本週重要數據：\n" + "\n".join(f"・{_ev_line(e)}" for e in evs[:10])


def t_macro_today(s: dict) -> str:
    return "今日公布：\n" + "\n".join(f"・{_ev_line(e)}" for e in s.get("macro_today", []))


def _ind(s: dict, k: str) -> str:
    it = s["indicators"].get(k)
    if not it:
        return ""
    return f"{it['name_zh']} {it['fmt'].format(it['latest']['value'])}（前值 {it['fmt'].format(it['prev']['value'])}）"


def t_dashboard(s: dict) -> str:
    keys = ["cpi_yoy", "core_pce_yoy", "unrate", "nfp", "fed_funds", "us10y"]
    return "；".join(x for x in (_ind(s, k) for k in keys) if x) + "。"


def _period(it: dict) -> str:
    """資料期間：月資料寫「2026 年 11 月」，日資料寫日期。"""
    d = it["latest"]["date"]
    if it["series"].startswith(("DGS", "T10Y", "DFED", "ICSA")):
        return d.replace("-", "/")
    return f"{int(d[:4])} 年 {int(d[5:7])} 月"


def _fact(s: dict, k: str) -> str:
    """Macrotrends 式的一句事實：期間、最新值、前值、去年同期、2000 年以來平均。"""
    it = s["indicators"].get(k)
    if not it:
        return ""
    f = it["fmt"].format
    name = it["name_zh"]
    sep = " " if name[:1].isascii() else ""
    txt = f"美國 {_period(it)}{sep}{name} {f(it['latest']['value'])}，前值 {f(it['prev']['value'])}"
    if it.get("year_ago") is not None:
        txt += f"、一年前 {f(it['year_ago'])}"
    return txt


def _ctx(s: dict, k: str, label: str | None = None) -> str:
    it = s["indicators"].get(k) or {}
    if it.get("avg_since_2000") is None:
        return ""
    f, v, avg = it["fmt"].format, it["latest"]["value"], it["avg_since_2000"]
    hi = it.get("max_since_2000")
    out = f"{label or it['name_zh']}{'高於' if v > avg else '低於'} 2000 年以來平均 {f(avg)}"
    if hi:
        out += f"（高點 {f(hi[1])}，{hi[0][:7].replace('-', '/')}）"
    return out


def t_inflation(s: dict) -> str:
    lead = _fact(s, "cpi_yoy") or _ind(s, "cpi_yoy")
    rest = [x for x in (_ind(s, "core_cpi_yoy"), _ind(s, "core_pce_yoy"), _ctx(s, "core_pce_yoy", "核心 PCE ")) if x]
    return lead + "。" + "；".join(rest) + "。聯準會的目標是 PCE 年增率 2%。"


def t_labor(s: dict) -> str:
    lead = _fact(s, "unrate") or _ind(s, "unrate")
    rest = [x for x in (_ind(s, "nfp"), _ind(s, "claims"), _ctx(s, "unrate", "失業率")) if x]
    return lead + "。" + "；".join(rest) + "。"


def t_rates(s: dict) -> str:
    lead = _fact(s, "us10y") or _ind(s, "us10y")
    rest = [x for x in (_ind(s, "fed_funds"), _ind(s, "us2y"), _ind(s, "spread_10y2y"), _ctx(s, "us10y", "10 年期殖利率")) if x]
    return lead + "。" + "；".join(rest) + "。"


def t_focus(s: dict) -> str:
    out = []
    for e in s["focus"]:
        line = _ev_line(e)
        r = e.get("reaction")
        if r:
            line += f"；當天標普 {r['spx_pct']:+.2f}%、10 年期殖利率 {r['us10y_bp']:+.1f}bp、美元 {r['dxy_pct']:+.2f}%"
        out.append(f"・{line}")
    return "\n".join(out) or "過去 7 天沒有已公布的高影響數據。"


# ── 財報積木的規則式文字 ───────────────────────────────────────────────

def _eps(v):
    return "—" if v is None else (f"-${abs(v):.2f}" if v < 0 else f"${v:.2f}")


def _earn_line(r: dict) -> str:
    line = f"{r['symbol']}（{r['name']}）EPS {_eps(r['eps_act'])}，預期 {_eps(r['eps_est'])}"
    if r.get("surprise") is not None:
        line += f"，{'優於' if r['surprise'] > 0 else '低於' if r['surprise'] < 0 else '符合'}預期 {r['surprise']:+.1f}%"
    if r.get("reaction") is not None:
        line += f"；股價 {r['reaction']:+.2f}%"
    return line


def t_results(s: dict) -> str:
    sc = s["scorecard"]
    head = (f"過去一週 {sc['n']} 家大型公司公布財報，{sc['beats']} 家 EPS 優於預期"
            + (f"（{sc['beat_rate']}%）" if sc.get("beat_rate") is not None else "")
            + (f"，財報後股價平均 {sc['avg_reaction']:+.2f}%" if sc.get("avg_reaction") is not None else "") + "。")
    return head + "\n" + "\n".join(f"・{_earn_line(r)}" for r in s["results"][:10])


def t_reactions(s: dict) -> str:
    pts = s["reactions"]
    beat_down = [r for r in pts if r["surprise"] > 0 and r["reaction"] < 0]
    best = max(pts, key=lambda r: r["reaction"])
    worst = min(pts, key=lambda r: r["reaction"])
    txt = f"反應最好：{best['symbol']} {best['reaction']:+.2f}%；最差：{worst['symbol']} {worst['reaction']:+.2f}%。"
    if beat_down:
        txt += f"EPS 優於預期但股價下跌：{'、'.join(r['symbol'] for r in beat_down)}，市場更在意營收與財測。"
    return txt


def _up_line(r: dict) -> str:
    return f"{r['weekday_tw']} {r['timing_zh']} {r['symbol']}（{r['name']}），EPS 預期 {_eps(r['eps_est'])}"


def t_upcoming(s: dict) -> str:
    return "接下來的重要財報：\n" + "\n".join(f"・{_up_line(r)}" for r in s["upcoming"][:12])


def t_earnings_next(s: dict) -> str:
    return "下一個交易日的重要財報：\n" + "\n".join(f"・{_up_line(r)}" for r in s["earnings_next"])


def t_co_eps(s: dict) -> str:
    r, st = s["latest"], s["stats"]
    if not r:
        return ""
    txt = f"{s.get('symbol', '')} 最新一季（{r['date']} 公布）調整後 EPS {_eps(r['eps_act'])}，預期 {_eps(r['eps_est'])}".lstrip()
    if r["surprise"] is not None:
        txt += f"，驚喜 {r['surprise']:+.1f}%"
    return txt + f"。近 {st['n']} 次財報有 {st['beats']} 次優於預期，目前連續 {st['streak']} 次。"


def t_co_revenue(s: dict) -> str:
    q = s["quarters"][-1]
    txt = f"{s.get('symbol', '')} 最新一季（{q['q'][:7]} 結束）營收 {q['revenue'] / 1e9:,.2f}B 美元".lstrip()
    if q.get("rev_yoy") is not None:
        txt += f"，年增 {q['rev_yoy']:+.1f}%"
    est = next((e for e in s["estimates"] if e["period"] == "0q"), None)
    if est and est.get("rev_avg"):
        txt += f"；分析師預估下一季 {est['rev_avg'] / 1e9:,.2f}B"
        if est.get("rev_growth") is not None:
            txt += f"（年增 {est['rev_growth']:+.1f}%）"
    txt += "。"
    from .earnings_charts import _stale
    if _stale(s):
        txt += "最近一次公布的那一季，財報表還沒更新（通常晚幾天到幾週）。"
    return txt


def t_co_margins(s: dict) -> str:
    q = s["quarters"][-1]
    parts = [f"{n} {q[k]:.1f}%" for k, n in (("gross_margin", "毛利率"), ("op_margin", "營業利益率"),
                                              ("net_margin", "淨利率")) if q.get(k) is not None]
    return f"{q['q'][:7]} 季：" + "、".join(parts) + "。"


def t_co_reaction(s: dict) -> str:
    st, r = s["stats"], s["latest"]
    txt = f"過去財報後股價平均波動 ±{st['avg_abs_move']:.1f}%（{st['up']} 漲 {st['down']} 跌）。" if st["avg_abs_move"] else ""
    if r and r["reaction"] is not None:
        txt += f"最近一次財報後 {r['reaction']:+.2f}%。"
    elif r:
        txt += "最近一次財報後的股價反應待下一個交易日收盤確認。"
    return txt


def t_co_outlook(s: dict) -> str:
    out = []
    for e in s["estimates"][:2]:
        t = f"{e['label']} EPS 預估 {_eps(e['eps_avg'])}"
        if e.get("rev_avg"):
            t += f"、營收 {e['rev_avg'] / 1e9:,.2f}B"
        out.append(t)
    up = s.get("upcoming")
    if up:
        out.append(f"下次財報 {up['date']}（{up['timing_zh']}）")
    return "；".join(out) + "。"


# ── 量化積木的規則式文字 ───────────────────────────────────────────────

def _sg(v, d=1):
    return "—" if v is None else f"{v:+.{d}f}%"


def t_q_signals(s: dict) -> str:
    sg = s["signals"]
    zh = {1: "偏多", 0: "中性", -1: "偏空", None: "風格"}
    lines = [f"綜合判斷：{sg['overall']}（{sg['pos']} 項偏多、{sg['neu']} 項中性、{sg['neg']} 項偏空）。"]
    lines += [f"・{x['name']}：{x['value']}，{zh[x['status']]}（{x['note']}）" for x in sg["items"]]
    return "\n".join(lines)


def t_q_rrg(s: dict) -> str:
    q: dict = {}
    for p in s["rrg"]:
        q.setdefault(p["quadrant"], []).append(p["name"])
    order = [("領先", "相對強且還在加速"), ("改善", "相對弱但開始轉強"), ("轉弱", "相對強但動能放緩"), ("落後", "相對弱且持續走弱")]
    txt = "；".join(f"{k}（{d}）：{'、'.join(q[k])}" for k, d in order if q.get(k)) + "。"
    strong = len(q.get("領先", [])) + len(q.get("轉弱", []))
    if strong >= 8:  # 多數類股跑贏 SPY＝權重大的類股在拖累指數
        weak = "、".join(q.get("落後", []) + q.get("改善", []))
        txt += f"11 類中有 {strong} 類相對強於 SPY，代表指數是被權重大的{weak}拖累，等權重表現優於市值加權。"
    return txt


def t_q_leaders(s: dict) -> str:
    m = s["momentum"]
    top = "、".join(f"{r['ticker']}（{r['score']:+.2f}）" for r in m["top"][:5])
    sec = "、".join(f"{x['sector']} {x['count']} 家" for x in m["top_decile_sectors"][:3])
    return (f"風險調整動能（12-1 報酬 ÷ 年化波動）前五：{top}。前 10% 的股票中以{sec}最多，"
            f"代表目前資金延續性最好的族群。")


def t_q_laggards(s: dict) -> str:
    m = s["momentum"]
    bot = "、".join(f"{r['ticker']}（{r['mom']:+.0f}%）" for r in m["bottom"][:5])
    below = sum(1 for r in m["bottom"] if not r["above200"])
    return f"風險調整動能最弱：{bot}；後 10 名中有 {below} 家仍在 200 日線之下。成分股 12-1 報酬中位數 {m['median']:+.1f}%。"


def t_q_deciles(s: dict) -> str:
    d = s["momentum"]["deciles"]
    a, b = d["1M"], d["3M"]
    def say(x, label):
        return (f"{label}最強組 {x['avg'][9]:+.1f}%、最弱組 {x['avg'][0]:+.1f}%，價差 {x['spread']:+.1f} 個百分點"
                f"（{'動能延續' if x['spread'] > 0 else '動能反轉'}）")
    return say(a, "近 1 個月：") + "；" + say(b, "近 3 個月：") + "。動能價差轉負時，追強勢股的風險較高。"


def t_q_risk(s: dict) -> str:
    zh = {1: "偏多", 0: "中性", -1: "偏空"}
    return "；".join(f"{r['name']}（{r['pair']}）近 20 日 {r['ch20']:+.1f}%，{zh[r['status']]}" for r in s["risk"]) + "。"


def t_q_sectors(s: dict) -> str:
    sec = s["sectors"]
    up3 = sorted(sec, key=lambda r: -(r["3M"] or -999))
    return (f"近 1 個月最強：{sec[0]['name']} {_sg(sec[0]['1M'])}、{sec[1]['name']} {_sg(sec[1]['1M'])}；"
            f"最弱：{sec[-1]['name']} {_sg(sec[-1]['1M'])}。近 3 個月領先的是{up3[0]['name']}（{_sg(up3[0]['3M'])}）。")


def t_q_factors(s: dict) -> str:
    f = sorted(s["factors"], key=lambda r: -(r["1M"] or -999))
    best, worst = f[0], f[-1]
    return (f"近 1 個月相對標普500：{best['name']}因子領先 {best['1M']:+.1f} 個百分點，"
            f"{worst['name']}落後 {worst['1M']:+.1f} 個百分點。"
            + "、".join(f"{r['name']} {r['3M']:+.1f}" for r in s["factors"] if r.get("3M") is not None)
            + "（近 3 個月超額報酬，百分點）。")


def t_q_breadth(s: dict) -> str:
    h = s["health"]
    lt = h["latest"]
    return (f"S&P 500 成分股有 {lt['above_50']:.0f}% 站上 50 日線（一個月前 {lt['above_50_1m']:.0f}%）、"
            f"{lt['above_200']:.0f}% 站上 200 日線（一個月前 {lt['above_200_1m']:.0f}%）；"
            f"近 5 個交易日新高 {h['new_highs_5d']}、新低 {h['new_lows_5d']} 檔次，今日淨新高 {h['net_highs'][-1]:+d}。")


def t_q_vol(s: dict) -> str:
    lt = s["vol"]["latest"]
    rel = "高於" if lt["vix"] > lt["rv"] else "低於"
    return (f"VIX {lt['vix']:.1f}，位於過去一年第 {lt['vix_pct_rank']} 百分位；標普500 近 20 日實現波動 {lt['rv']:.1f}，"
            f"VIX {rel}實際波動。標普500 距高點 {lt['drawdown']:+.1f}%，過去一年最大回檔 {lt['max_dd_1y']:+.1f}%。")


def t_q_season(s: dict) -> str:
    se = s["season"]
    cur, nxt = se["months"][se["current"] - 1], se["months"][se["next"] - 1]
    recent = "、".join(f"{x['year']} {x['ret']:+.1f}%" for x in se["recent_same_month"])
    return (f"{se['since']} 年以來，標普500 {cur['label']}平均 {cur['avg']:+.2f}%、上漲機率 {cur['win']}%；"
            f"今年{cur['label']}至今 {se['mtd']:+.2f}%。近幾年{cur['label']}：{recent}。"
            f"下個月（{nxt['label']}）歷史平均 {nxt['avg']:+.2f}%、上漲機率 {nxt['win']}%。季節性只是統計傾向，不是預測。")


@dataclass
class Block:
    id: str
    title: str
    chart: Callable | None  # (snap, theme_dict, brand, path) -> str
    template: Callable[[dict], str] | None
    needs: str = ""  # 需要 snapshot 的哪個欄位（為空時此積木不出現）


def _sectors_chart(s, th, b, p):
    return charts.bar_pct(s["sectors"], "name_zh", th, b, "類股表現", f"{s['asof']}｜11 大類股 SPDR ETF", p)


def _mag7_chart(s, th, b, p):
    return charts.bar_pct(s["mag7"], "name_zh", th, b, "七巨頭表現", f"{s['asof']}｜Magnificent 7", p)


def _macro_today_chart(s, th, b, p):
    from . import macro_charts as mc
    return mc.calendar_table(s["macro_today"], th, b, "今日總經數據", f"{s['asof']}（美東日期）", p)


def _calendar_chart(s, th, b, p):
    from . import macro_charts as mc
    return mc.calendar_table(s["week"], th, b, "本週經濟日曆", s.get("week_range", ""), p)


def _mc(name):
    def f(s, th, b, p):
        from . import macro_charts as mc
        return getattr(mc, name)(s, th, b, p)
    return f


# ── 個股分析 ─────────────────────────────────────────────

def t_st_score(s: dict) -> str:
    return "；".join(f"{c['name']}{c['verdict']}（{c['why']}）" for c in s["score"]) + "。"


def t_st_price(s: dict) -> str:
    te = s["tech"]
    txt = (f"{s['symbol']} {s['asof']} 收盤 ${te['last']:,.2f}，{te.get('trend', '')}：距 50 日線 {te['vs50']:+.1f}%、距 200 日線 {te['vs200']:+.1f}%，"
           f"RSI {te['rsi']:.0f}")
    if te["rsi"] is not None and te["rsi"] <= 30:
        txt += "（超賣區）"
    elif te["rsi"] is not None and te["rsi"] >= 70:
        txt += "（超買區）"
    txt += f"。距 52 週高點 {te['from_hi']:+.1f}%、距低點 {te['from_lo']:+.1f}%"
    if te.get("cross"):
        txt += f"；{te['cross']['date'][5:].replace('-', '/')} 出現{te['cross']['type']}"
    return txt + "。"


def t_st_relative(s: dict) -> str:
    te = s["tech"]
    out = []
    for b, name in (("SPY", "大盤"), (te.get("etf"), f"{te.get('etf_zh', '')}類股")):
        r = te["rel"].get(b or "")
        if not r:
            continue
        bits = [f"{k} {r[k]:+.1f}" for k in ("1M", "3M", "1Y") if r.get(k) is not None]
        out.append(f"相對{name}（百分點）{('、'.join(bits))}")
    ret = te["ret"]
    head = f"{s['symbol']} 近 3 個月 {ret['3M']:+.1f}%、近一年 {ret['1Y']:+.1f}%" if ret.get("1Y") is not None else ""
    return head + "；" + "；".join(out) + "。"


def _yi(v: float | None) -> str:
    """金額：台灣慣用「億／兆美元」。"""
    if v is None:
        return "—"
    a, sg = abs(v), ("-" if v < 0 else "")
    if a >= 1e12:
        return f"{sg}{a / 1e12:,.2f} 兆美元"
    return f"{sg}{a / 1e8:,.0f} 億美元" if a >= 1e10 else f"{sg}{a / 1e8:,.1f} 億美元"


def _lt(s: dict) -> dict:
    return s.get("lt") or {}


def _st_val_chart(s, th, b, p):
    from . import stock_charts as sc
    return sc.valuation_layers(s, th, b, p) if _lt(s).get("ratios") else sc.pe_band(s, th, b, p)


def _st_fin_chart(s, th, b, p):
    from . import stock_charts as sc
    return sc.long_fin(s, th, b, p) if _lt(s).get("fin") else sc.fundamentals_chart(s, th, b, p)


def t_st_longprice(s: dict) -> str:
    lt = _lt(s)
    tot = lt["total"]
    last_d, last = lt["price_last"]
    txt = f"{s['symbol']} {last_d} 收盤 ${last:,.2f}，{tot['since'][:4]} 年以來上漲 {tot['x']:,.1f} 倍"
    if tot.get("cagr") is not None:
        txt += f"（年化 {tot['cagr']:+.1f}%）"
    txt += "。"
    py = [r for r in lt["price_years"] if r.get("chg") is not None]
    full = [r for r in py if not r["ytd"]][-10:]
    bits = []
    if py and py[-1]["ytd"]:
        bits.append(f"今年以來 {py[-1]['chg']:+.1f}%")
    if lt.get("ret10") is not None:
        bits.append(f"近 10 年 {lt['ret10']:+,.0f}%")
    if lt.get("ret5") is not None:
        bits.append(f"近 5 年 {lt['ret5']:+,.0f}%")
    if full:
        best, worst = max(full, key=lambda r: r["chg"]), min(full, key=lambda r: r["chg"])
        bits.append(f"近 10 個完整年度最好是 {best['year']} 年 {best['chg']:+.1f}%、最差是 {worst['year']} 年 {worst['chg']:+.1f}%")
        up = sum(1 for r in full if r["chg"] > 0)
        bits.append(f"{len(full)} 年中 {up} 年上漲")
    return txt + "；".join(bits) + "。"


def t_st_pe(s: dict) -> str:
    ra = _lt(s).get("ratios") or {}
    if ra:
        out = []
        pe, ps, pb = ra.get("pe"), ra.get("ps"), ra.get("pb")
        lead = pe or ps
        name = "本益比" if pe else "股價營收比"
        pos = lambda x: "近年最低區" if x["pct"] <= 5 else "近年最高區" if x["pct"] >= 95 else f"近 10 年 {x['pct']}% 分位"  # noqa: E731
        out.append(f"{s['symbol']} 目前{name} {lead['cur']:.1f} 倍（近四季 GAAP），10 年中位數 {lead['med']:.1f} 倍，位於{pos(lead)}。")
        bits = []
        if pe and ps:
            bits.append(f"股價營收比 {ps['cur']:.1f} 倍（中位數 {ps['med']:.1f}，{pos(ps)}）")
        if pb:
            bits.append(f"股價淨值比 {pb['cur']:.1f} 倍（中位數 {pb['med']:.1f}）")
        va = s.get("valuation") or {}
        if va.get("pe_fwd"):
            bits.append(f"預估本益比 {va['pe_fwd']:.1f} 倍")
        if bits:
            out.append("；".join(bits) + "。")
        if pe and ps and (pe["pct"] <= 20) != (ps["pct"] <= 20):
            out.append("本益比與股價營收比的位置不一致，代表獲利率變化較大，評估時要一起看。")
        return "".join(out)
    return _t_st_pe_short(s)


def _t_st_pe_short(s: dict) -> str:
    ph, va = s["valuation"]["pe_hist"], s["valuation"]
    pos = "歷史最低區" if ph["pct"] <= 5 else "歷史最高區" if ph["pct"] >= 95 else f"{ph['pct']}% 分位"
    txt = (f"以近四季調整後 EPS ${ph['ttm_eps']:.2f} 計算，本益比 {ph['cur']:.1f} 倍，位於 {ph['start'][:7]} 以來的{pos}"
           f"（中位數 {ph['med']:.1f} 倍、25–75 分位 {ph['p25']:.1f}–{ph['p75']:.1f} 倍）")
    if va.get("pe_fwd"):
        txt += f"；預估本益比 {va['pe_fwd']:.1f} 倍"
    return txt + "。"


def t_st_metrics(s: dict) -> str:
    va, fu = s["valuation"], s["fund"]
    bits = []
    if va.get("ps"):
        bits.append(f"股價營收比 {va['ps']:.1f} 倍")
    if va.get("ev_ebitda"):
        bits.append(f"EV/EBITDA {va['ev_ebitda']:.1f} 倍")
    if va.get("fcf_yield"):
        bits.append(f"自由現金流殖利率 {va['fcf_yield']:.1f}%")
    b2 = []
    if fu.get("gross_margin") is not None:
        b2.append(f"毛利率 {fu['gross_margin']:.1f}%")
    if fu.get("roe") is not None:
        b2.append(f"ROE {fu['roe']:.1f}%")
    if fu.get("net_cash") is not None:
        b2.append(("淨現金" if fu["net_cash"] >= 0 else "淨負債") + f" {abs(fu['net_cash']) / 1e9:,.1f}B 美元")
    return "估值：" + "、".join(bits) + "。體質：" + "、".join(b2) + "。"


def t_st_years(s: dict) -> str:
    fin = _lt(s).get("fin")
    if fin:
        out = []
        tn = fin.get("ttm_now")
        if tn:
            t = f"{s['symbol']} 近四季（至 {tn['end']}）營收 {_yi(tn['rev'])}"
            if tn.get("rev_yoy") is not None:
                t += f"，年增 {tn['rev_yoy']:+.1f}%"
            if tn.get("ni") is not None:
                t += f"；淨利 {_yi(tn['ni'])}"
            if tn.get("eps") is not None:
                t += f"、稀釋 EPS ${tn['eps']:.2f}"
            out.append(t + "。")
        ys = fin["years"]
        y = ys[-1]
        t = f"{y['fy']} 營收 {_yi(y['revenue'])}"
        if y.get("rev_yoy") is not None:
            t += f"（{y['rev_yoy']:+.1f}%）"
        if y.get("net_margin") is not None:
            t += f"、淨利率 {y['net_margin']:.0f}%"
        if y.get("eps") is not None:
            t += f"、EPS ${y['eps']:.2f}"
        out.append(t)
        if fin.get("rev_cagr"):
            out.append(f"近 {fin['rev_cagr']['n']} 年營收年複合成長 {fin['rev_cagr']['v']:+.1f}%")
        neg = [x["fy"] for x in ys[-10:] if (x.get("net") or 0) < 0]
        out.append(f"近 10 年有 {len(neg)} 年虧損（{'、'.join(neg)}）" if neg else "近 10 年每年皆獲利")
        return out[0] + "；".join(out[1:]) + "。"
    y = s["fund"]["years"][-1]
    txt = f"FY{y['fy'][2:4]} 營收 {y['revenue'] / 1e9:,.1f}B"
    if y.get("rev_yoy") is not None:
        txt += f"（年增 {y['rev_yoy']:+.1f}%）"
    if y.get("net") is not None:
        txt += f"、淨利 {y['net'] / 1e9:,.1f}B"
    if y.get("fcf") is not None:
        txt += f"、自由現金流 {y['fcf'] / 1e9:,.1f}B"
    if s["fund"].get("rev_cagr3") is not None:
        txt += f"；近三年營收年複合成長 {s['fund']['rev_cagr3']:+.1f}%"
    return txt + "。"


def t_st_analyst(s: dict) -> str:
    an = s["analyst"]
    txt = (f"{an['n']} 位分析師平均目標價 ${an['mean']:,.2f}（區間 ${an['low']:,.0f}–${an['high']:,.0f}），"
           f"較現價 {an['upside']:+.1f}%；共識評等「{an['key_zh']}」")
    d = an.get("dist") or []
    if d:
        txt += f"，看多比例 {d[0]['bull']}%"
        if an.get("bull_chg"):
            txt += f"（3 個月前 {d[-1]['bull']}%）"
    if an.get("down_to_low") is not None and an["down_to_low"] > 0:
        txt += "；現價已低於最保守的目標價"
    return txt + "。"


def t_st_risk(s: dict) -> str:
    ri = s["risk"]
    txt = f"近一年最大回檔 {ri['mdd']:.1f}%（{ri['mdd_date'][5:].replace('-', '/')}），目前距高點 {ri['dd_now']:+.1f}%；"
    txt += f"年化波動 {ri['vol']:.0f}%（近一個月 {ri['vol_1m']:.0f}%）"
    if ri.get("beta"):
        txt += f"，Beta {ri['beta']:.2f}（大盤漲跌 1%，平均對應 {ri['beta']:.1f}%）"
    return txt + "。"


def t_news_an(s: dict) -> str:
    """新聞分析文字：主題、情緒、點名個股，並對照大盤或個股當天的走勢。"""
    from .newsan import mood
    a = s["news_an"]
    if not a["kept"]:
        return "今天沒有抓到相關的財經新聞。"
    tp = a["topics"]
    txt = f"共 {a['kept']} 則財經新聞" + (f"（濾掉 {a['dropped']} 則生活、理財專欄等無關內容）" if a["dropped"] else "") + "。"
    if tp:
        txt += "討論最多的是" + "、".join(f"{t['name']}（{t['n']} 則）" for t in tp[:3]) + "。"
    m = mood(a["score"])
    txt += f"標題整體情緒{m}（{a['score']:+d}；正面 {a['pos']}、負面 {a['neg']}、中性 {a['neu']}）"
    # 和市場實際走勢對照
    mkt = None
    if s.get("indices"):
        sp = next((i for i in s["indices"] if "500" in str(i.get("name", "")) or i.get("symbol") == "^GSPC"), None)
        mkt = sp.get("pct") if sp else None
    elif s.get("symbol") and s.get("pct") is not None:
        mkt = s["pct"]
    if mkt is not None:
        who = "股價" if s.get("symbol") else "標普 500 "
        same = (a["score"] >= 15 and mkt > 0) or (a["score"] <= -15 and mkt < 0)
        opp = (a["score"] >= 15 and mkt < 0) or (a["score"] <= -15 and mkt > 0)
        txt += (f"，與{who}當天 {mkt:+.2f}% 的方向一致" if same else
                f"，但{who}當天 {mkt:+.2f}%，新聞氣氛和實際走勢相反，值得留意" if opp else
                f"；{who}當天 {mkt:+.2f}%")
    txt += "。"
    ms = [x for x in a["mentions"] if x["pct"] is not None]
    if ms:
        txt += "新聞點名的個股當天表現：" + "、".join(
            f"{x['t']} {x['pct']:+.2f}%" + (f"（{x['n']} 則）" if x["n"] > 1 else "") for x in ms[:5]) + "。"
    elif a["mentions"]:
        txt += "被點名最多的個股：" + "、".join(f"{x['t']}（{x['n']} 則）" for x in a["mentions"][:5]) + "。"
    return txt


def _news_an_chart(s, th, b, p):
    from . import news_charts
    return news_charts.news_analysis(s, th, b, p)


def _ec(name):
    def f(s, th, b, p):
        from . import earnings_charts as ec
        return getattr(ec, name)(s, th, b, p)
    return f


def _upcoming_chart(s, th, b, p):
    from . import earnings_charts as ec
    return ec.upcoming_table(s["upcoming"], th, b, "財報行事曆", f"接下來一週｜{s.get('upcoming_range', '')}", p)


def _earnings_next_chart(s, th, b, p):
    from . import earnings_charts as ec
    return ec.upcoming_table(s["earnings_next"], th, b, "下一個交易日財報", "市值 200 億美元以上", p)


def _sc(name):
    def f(s, th, b, p):
        from . import stock_charts as sc
        return getattr(sc, name)(s, th, b, p)
    return f


def _qc(name):
    def f(s, th, b, p):
        from . import quant_charts as qc
        return getattr(qc, name)(s, th, b, p)
    return f


KIND_BLOCKS: dict[str, list[Block]] = {
    "daily": [
        Block("indices", "四大指數", charts.index_table, t_indices),
        Block("trend", "近一個月走勢", charts.index_trend, t_trend),
        Block("macro_today", "今日總經數據", _macro_today_chart, t_macro_today, needs="macro_today"),
        Block("sectors", "類股輪動", _sectors_chart, t_sectors),
        Block("breadth", "市場廣度", charts.breadth, t_breadth, needs="breadth"),
        Block("movers", "個股漲跌排行", charts.movers, t_movers, needs="breadth"),
        Block("mag7", "七巨頭", _mag7_chart, t_mag7),
        Block("earnings_next", "下一個交易日財報", _earnings_next_chart, t_earnings_next, needs="earnings_next"),
        Block("cross_asset", "跨資產觀察", charts.cross_asset, t_cross),
        Block("news_an", "新聞分析", _news_an_chart, t_news_an, needs="news_an"),
        Block("news", "重點新聞", None, None),
        Block("market_view", "市場解讀", None, None),
    ],
    "macro": [
        Block("focus", "焦點事件與市場反應", _mc("focus_events"), t_focus, needs="focus"),
        Block("calendar", "本週經濟日曆", _calendar_chart, t_calendar),
        Block("dashboard", "總經儀表板", _mc("dashboard"), t_dashboard),
        Block("inflation", "通膨", _mc("inflation"), t_inflation),
        Block("labor", "就業市場", _mc("labor"), t_labor),
        Block("rates", "利率與殖利率曲線", _mc("rates"), t_rates),
        Block("news_an", "新聞分析", _news_an_chart, t_news_an, needs="news_an"),
        Block("news", "重點新聞", None, None),
        Block("market_view", "總經解讀", None, None),
    ],
    "earnings": [
        Block("results", "本週財報成績單", _ec("results_table"), t_results, needs="results"),
        Block("reactions", "財報驚喜 vs 股價反應", _ec("reaction_scatter"), t_reactions, needs="reactions"),
        Block("upcoming", "財報行事曆", _upcoming_chart, t_upcoming, needs="upcoming"),
        Block("news_an", "新聞分析", _news_an_chart, t_news_an, needs="news_an"),
        Block("news", "重點新聞", None, None),
        Block("market_view", "財報季解讀", None, None),
    ],
    "company": [
        Block("st_score", "個股體檢", _sc("scorecard"), t_st_score, needs="score"),
        Block("st_price", "股價與均線", _sc("price_chart"), t_st_price, needs="px"),
        Block("st_relative", "相對強弱", _sc("relative_chart"), t_st_relative, needs="rel_px"),
        Block("st_longprice", "長期股價走勢", _sc("long_price"), t_st_longprice, needs="has_lt_price"),
        Block("st_pe", "估值歷史", _st_val_chart, t_st_pe, needs="has_pe_hist"),
        Block("st_metrics", "估值與財務體質", _sc("metrics_table"), t_st_metrics, needs="fund"),
        Block("st_years", "長期營收、淨利與 EPS", _st_fin_chart, t_st_years, needs="has_years"),
        Block("co_eps", "EPS：實際 vs 預期", _ec("eps_chart"), t_co_eps, needs="eps"),
        Block("co_revenue", "季營收", _ec("revenue_chart"), t_co_revenue, needs="quarters"),
        Block("co_margins", "利潤率", _ec("margins_chart"), t_co_margins, needs="quarters"),
        Block("co_reaction", "歷次財報後股價反應", _ec("reaction_history"), t_co_reaction, needs="eps"),
        Block("co_outlook", "分析師預估", _ec("outlook_table"), t_co_outlook, needs="estimates"),
        Block("st_analyst", "分析師目標價與評等", _sc("analyst_chart"), t_st_analyst, needs="has_targets"),
        Block("st_risk", "回檔與風險", _sc("drawdown_chart"), t_st_risk, needs="risk"),
        Block("news_an", "新聞分析", _news_an_chart, t_news_an, needs="news_an"),
        Block("news", "相關新聞", None, None),
        Block("market_view", "個股解讀", None, None),
    ],
    "quant": [
        Block("q_signals", "量化訊號總覽", _qc("signal_table"), t_q_signals, needs="signals"),
        Block("q_rrg", "類股相對輪動（RRG）", _qc("rrg_chart"), t_q_rrg, needs="rrg"),
        Block("q_sectors", "類股報酬", _qc("sector_heat"), t_q_sectors, needs="sectors"),
        Block("q_factors", "因子表現", _qc("factor_heat"), t_q_factors, needs="factors"),
        Block("q_deciles", "動能因子檢驗", _qc("momentum_deciles"), t_q_deciles, needs="momentum"),
        Block("q_leaders", "動能領先股", _qc("momentum_leaders"), t_q_leaders, needs="momentum"),
        Block("q_laggards", "動能落後股", _qc("momentum_laggards"), t_q_laggards, needs="momentum"),
        Block("q_breadth", "市場寬度", _qc("breadth_chart"), t_q_breadth, needs="health"),
        Block("q_risk", "風險偏好", _qc("risk_chart"), t_q_risk, needs="risk"),
        Block("q_vol", "波動度", _qc("vol_chart"), t_q_vol, needs="vol"),
        Block("q_season", "季節性", _qc("season_chart"), t_q_season, needs="season"),
        Block("news_an", "新聞分析", _news_an_chart, t_news_an, needs="news_an"),
        Block("news", "重點新聞", None, None),
        Block("market_view", "量化解讀", None, None),
    ],
}

# 所有積木（id 在各種報告間共用同一份定義時以第一個為準）
BLOCK_MAP: dict[str, Block] = {}
for _blocks in KIND_BLOCKS.values():
    for _b in _blocks:
        BLOCK_MAP.setdefault(_b.id, _b)


def _base(kind: str) -> str:
    from .config import base_kind
    return base_kind(kind)


def block_title(kind: str, bid: str) -> str:
    for b in KIND_BLOCKS.get(_base(kind), []):
        if b.id == bid:
            return b.title
    return BLOCK_MAP[bid].title


def data_blocks(kind: str, snap: dict | None = None) -> list[Block]:
    blocks = KIND_BLOCKS[_base(kind)] if snap is None else available(snap, kind)
    return [b for b in blocks if b.template]


# 精簡版個股分析（S&P 500 自動涵蓋用）：最重要的 8 張圖＋新聞分析，雲端空間才放得下 500 檔
LITE_BLOCKS = {"st_score", "st_price", "st_pe", "st_years", "co_eps", "co_revenue", "st_analyst", "st_risk",
               "news_an", "news", "market_view"}


def available(snap: dict, kind: str = "daily") -> list[Block]:
    return [b for b in KIND_BLOCKS[_base(kind)] if (not b.needs or snap.get(b.needs))
            and (not snap.get("lite") or b.id in LITE_BLOCKS)]


def render_charts(snap: dict, brand: dict, out_dir: Path, kind: str = "daily") -> dict:
    """回傳 {theme: {block_id: path}}；中文版 key 為 dark / light，英文版為 dark_en / light_en。"""
    from . import i18n
    from .charts import COLORS, SCALE
    from .config import THEMES
    result: dict = {}
    scale_tok = SCALE.set(0.8 if snap.get("lite") else 1.0)
    color_tok = COLORS.set(64 if snap.get("lite") else 256)
    for lang in ("zh", "en"):
        tok = i18n.LANG.set(lang)
        try:
            for theme, th in THEMES.items():
                key = theme if lang == "zh" else f"{theme}_en"
                result[key] = {}
                for b in available(snap, kind):
                    if b.chart:
                        result[key][b.id] = b.chart(snap, th, brand, out_dir / key / f"{b.id}.png")
        finally:
            i18n.LANG.reset(tok)
    SCALE.reset(scale_tok)
    COLORS.reset(color_tok)
    return result
