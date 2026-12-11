"""個股分析：在個股財報之外，加上技術面與相對強弱、估值、基本面與財務體質、分析師目標價與風險。

全部資料來自 Yahoo Finance（yfinance）。這裡只算數字，文字與圖表在 writer / stock_charts。
"""
from __future__ import annotations

import logging
import math

import pandas as pd
import yfinance as yf

from .config import SECTORS

log = logging.getLogger(__name__)

# Yahoo 的產業分類 → 對應的 SPDR 類股 ETF
YF_SECTOR_ETF = {
    "Technology": "XLK", "Communication Services": "XLC", "Consumer Cyclical": "XLY",
    "Financial Services": "XLF", "Healthcare": "XLV", "Industrials": "XLI", "Energy": "XLE",
    "Basic Materials": "XLB", "Consumer Defensive": "XLP", "Utilities": "XLU", "Real Estate": "XLRE",
}
YF_SECTOR_ZH = {
    "Technology": "科技", "Communication Services": "通訊服務", "Consumer Cyclical": "非必需消費",
    "Financial Services": "金融", "Healthcare": "醫療保健", "Industrials": "工業", "Energy": "能源",
    "Basic Materials": "原物料", "Consumer Defensive": "必需消費", "Utilities": "公用事業", "Real Estate": "房地產",
}
RATING_ZH = {"strong_buy": "強力買進", "buy": "買進", "hold": "持有", "underperform": "表現落後",
             "sell": "賣出", "none": "無評等"}


def _f(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def _r(v, n=2):
    return None if v is None else round(v, n)


def _ret(s: pd.Series, n: int) -> float | None:
    s = s.dropna()
    if len(s) <= n:
        return None
    return round(float(s.iloc[-1] / s.iloc[-1 - n] - 1) * 100, 2)


def _rsi(s: pd.Series, n: int = 14) -> float | None:
    d = s.diff().dropna()
    if len(d) < n + 1:
        return None
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up.iloc[-1] / dn.iloc[-1] if dn.iloc[-1] else float("inf")
    return round(100 - 100 / (1 + rs), 1)


# ── 技術面與相對強弱 ─────────────────────────────────────────

def technical(close: pd.Series, bench: pd.DataFrame, etf: str | None) -> dict:
    c = close.dropna()
    last = float(c.iloc[-1])
    ma50 = c.rolling(50).mean()
    ma200 = c.rolling(200).mean()
    y1 = c.iloc[-252:]
    hi, lo = float(y1.max()), float(y1.min())
    out = {
        "last": round(last, 2),
        "ma50": _r(_f(ma50.iloc[-1])), "ma200": _r(_f(ma200.iloc[-1])),
        "vs50": _r((last / ma50.iloc[-1] - 1) * 100) if _f(ma50.iloc[-1]) else None,
        "vs200": _r((last / ma200.iloc[-1] - 1) * 100) if _f(ma200.iloc[-1]) else None,
        "ma200_slope": _r((ma200.iloc[-1] / ma200.iloc[-21] - 1) * 100) if len(ma200.dropna()) > 21 else None,
        "rsi": _rsi(c),
        "hi52": round(hi, 2), "lo52": round(lo, 2),
        "from_hi": round((last / hi - 1) * 100, 2), "from_lo": round((last / lo - 1) * 100, 2),
        "ret": {k: _ret(c, n) for k, n in (("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 252))},
        "etf": etf, "etf_zh": SECTORS.get(etf or "", ""),
    }
    m50, m200 = out["ma50"], out["ma200"]
    if m50 and m200:
        if last > m50 > m200:
            out["trend"] = "多頭排列"
        elif last < m50 < m200:
            out["trend"] = "空頭排列"
        elif last > m200:
            out["trend"] = "長線多頭、短線整理"
        else:
            out["trend"] = "長線偏弱、短線反彈"
    # 黃金／死亡交叉（近 60 個交易日內）
    diff = (ma50 - ma200).dropna().iloc[-60:]
    sign = diff.apply(lambda v: 1 if v > 0 else -1)
    flips = sign[sign.diff().fillna(0) != 0]
    if not flips.empty:
        out["cross"] = {"type": "黃金交叉" if flips.iloc[-1] > 0 else "死亡交叉",
                        "date": flips.index[-1].strftime("%Y-%m-%d")}
    # 相對強弱：相對 SPY、相對所屬類股 ETF
    rel = {}
    for b in ["SPY", etf]:
        if not b or b not in bench:
            continue
        s = bench[b].reindex(c.index).ffill()
        rel[b] = {k: (None if out["ret"][k] is None or _ret(s, n) is None else round(out["ret"][k] - _ret(s, n), 2))
                  for k, n in (("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 252))}
        rel[b]["ret"] = {k: _ret(s, n) for k, n in (("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 252))}
    out["rel"] = rel
    return out


# ── 風險 ─────────────────────────────────────────────────

def risk(close: pd.Series, spy: pd.Series | None, info: dict) -> dict:
    c = close.dropna()
    r = c.pct_change().dropna()
    y1 = c.iloc[-252:]
    dd = y1 / y1.cummax() - 1
    out = {
        "vol": round(float(r.iloc[-252:].std() * math.sqrt(252) * 100), 1),
        "vol_1m": round(float(r.iloc[-21:].std() * math.sqrt(252) * 100), 1),
        "mdd": round(float(dd.min()) * 100, 1),
        "mdd_date": dd.idxmin().strftime("%Y-%m-%d"),
        "dd_now": round(float(dd.iloc[-1]) * 100, 1),
        "beta_yf": _r(_f(info.get("beta"))),
    }
    if spy is not None:
        sr = spy.reindex(c.index).ffill().pct_change()
        j = pd.concat([r, sr], axis=1).dropna().iloc[-252:]
        if len(j) > 60 and j.iloc[:, 1].var() > 0:
            out["beta"] = round(float(j.cov().iloc[0, 1] / j.iloc[:, 1].var()), 2)
            out["spy_vol"] = round(float(j.iloc[:, 1].std() * math.sqrt(252) * 100), 1)
            out["corr"] = round(float(j.corr().iloc[0, 1]), 2)
    out["dd_series"] = [[d.strftime("%Y-%m-%d"), round(float(v) * 100, 2)] for d, v in dd.items()]
    return out


# ── 估值 ─────────────────────────────────────────────────

def valuation(close: pd.Series, reports: list[dict], info: dict) -> dict:
    out = {
        "pe_ttm": _r(_f(info.get("trailingPE")), 1), "pe_fwd": _r(_f(info.get("forwardPE")), 1),
        "ps": _r(_f(info.get("priceToSalesTrailing12Months")), 1),
        "ev_ebitda": _r(_f(info.get("enterpriseToEbitda")), 1),
        "pb": _r(_f(info.get("priceToBook")), 1),
        "peg": _r(_f(info.get("pegRatio")) or _f(info.get("trailingPegRatio")), 2),
        "div_yield": _r(_f(info.get("dividendYield")), 2),
        "fcf_yield": None,
    }
    fcf, cap = _f(info.get("freeCashflow")), _f(info.get("marketCap"))
    if fcf and cap:
        out["fcf_yield"] = round(fcf / cap * 100, 2)
    # 本益比歷史：用近四季「調整後 EPS」合計，逐日換算，衡量現在在自己的歷史區間哪裡
    reps = [r for r in reports if r.get("eps_act") is not None]
    if len(reps) >= 6:
        pts = []
        for i in range(3, len(reps)):
            ttm = sum(r["eps_act"] for r in reps[i - 3:i + 1])
            pts.append((pd.Timestamp(reps[i]["date"]), ttm))
        eps = pd.Series({d: v for d, v in pts}).sort_index()
        c = close.dropna()
        e = eps.reindex(c.index.union(eps.index)).ffill().reindex(c.index)
        pe = (c / e).where(e > 0).dropna()
        pe = pe[pe.index >= eps.index[0]]
        if len(pe) > 120:
            cur = float(pe.iloc[-1])
            out["pe_hist"] = {
                "cur": round(cur, 1), "med": round(float(pe.median()), 1),
                "p25": round(float(pe.quantile(0.25)), 1), "p75": round(float(pe.quantile(0.75)), 1),
                "lo": round(float(pe.min()), 1), "hi": round(float(pe.max()), 1),
                "pct": round(float((pe < cur).mean() * 100)),
                "start": pe.index[0].strftime("%Y-%m-%d"),
                "ttm_eps": round(float(eps.iloc[-1]), 2),
                "series": [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in pe.iloc[::3].items()],
            }
            if out["pe_hist"]["series"][-1][0] != pe.index[-1].strftime("%Y-%m-%d"):
                out["pe_hist"]["series"].append([pe.index[-1].strftime("%Y-%m-%d"), round(cur, 2)])
    return out


# ── 基本面與財務體質 ───────────────────────────────────────

def fundamentals(t: yf.Ticker, info: dict) -> dict:
    out = {
        "rev_growth": _r(_f(info.get("revenueGrowth")) and _f(info.get("revenueGrowth")) * 100, 1),
        "eps_growth": _r(_f(info.get("earningsGrowth")) and _f(info.get("earningsGrowth")) * 100, 1),
        "gross_margin": _r(_f(info.get("grossMargins")) and _f(info.get("grossMargins")) * 100, 1),
        "op_margin": _r(_f(info.get("operatingMargins")) and _f(info.get("operatingMargins")) * 100, 1),
        "net_margin": _r(_f(info.get("profitMargins")) and _f(info.get("profitMargins")) * 100, 1),
        "roe": _r(_f(info.get("returnOnEquity")) and _f(info.get("returnOnEquity")) * 100, 1),
        "roa": _r(_f(info.get("returnOnAssets")) and _f(info.get("returnOnAssets")) * 100, 1),
        "cash": _f(info.get("totalCash")), "debt": _f(info.get("totalDebt")),
        "de": _r(_f(info.get("debtToEquity")), 1),
        "fcf": _f(info.get("freeCashflow")), "ocf": _f(info.get("operatingCashflow")),
        "ebitda": _f(info.get("ebitda")), "revenue": _f(info.get("totalRevenue")),
        "years": [],
    }
    if out["cash"] is not None and out["debt"] is not None:
        out["net_cash"] = out["cash"] - out["debt"]
    if out["debt"] and out["ebitda"] and out["ebitda"] > 0:
        out["debt_ebitda"] = round((out["debt"] - (out["cash"] or 0)) / out["ebitda"], 2)
    if out["fcf"] and out["revenue"]:
        out["fcf_margin"] = round(out["fcf"] / out["revenue"] * 100, 1)
    try:
        ist, cf = t.income_stmt, t.cashflow
    except Exception as e:  # noqa: BLE001
        log.warning("%s 年度財報取得失敗：%s", t.ticker, e)
        return out

    def row(df, *names):
        for n in names:
            if df is not None and n in df.index:
                return df.loc[n]
        return None

    rev = row(ist, "Total Revenue", "Operating Revenue")
    ni = row(ist, "Net Income", "Net Income Common Stockholders")
    fcf = row(cf, "Free Cash Flow")
    if rev is None:
        return out
    for col in sorted(ist.columns):
        r = _f(rev.get(col))
        if not r:
            continue
        out["years"].append({"fy": pd.Timestamp(col).strftime("%Y-%m-%d"), "revenue": r,
                             "net": _f(ni.get(col)) if ni is not None else None,
                             "fcf": _f(fcf.get(col)) if fcf is not None and col in fcf.index else None})
    ys = out["years"]
    for i in range(1, len(ys)):
        ys[i]["rev_yoy"] = round((ys[i]["revenue"] / ys[i - 1]["revenue"] - 1) * 100, 1)
    if len(ys) >= 4:
        out["rev_cagr3"] = round(((ys[-1]["revenue"] / ys[-4]["revenue"]) ** (1 / 3) - 1) * 100, 1)
    return out


# ── 分析師 ────────────────────────────────────────────────

def analyst(t: yf.Ticker, info: dict, price: float) -> dict:
    out = {
        "mean": _r(_f(info.get("targetMeanPrice"))), "median": _r(_f(info.get("targetMedianPrice"))),
        "high": _r(_f(info.get("targetHighPrice"))), "low": _r(_f(info.get("targetLowPrice"))),
        "n": info.get("numberOfAnalystOpinions"),
        "key": info.get("recommendationKey") or "none",
        "score": _r(_f(info.get("recommendationMean"))),
    }
    out["key_zh"] = RATING_ZH.get(out["key"], out["key"])
    if out["mean"]:
        out["upside"] = round((out["mean"] / price - 1) * 100, 1)
    if out["low"]:
        out["down_to_low"] = round((out["low"] / price - 1) * 100, 1)
    if out["high"]:
        out["up_to_high"] = round((out["high"] / price - 1) * 100, 1)
    try:
        rec = t.recommendations
        rows = rec.to_dict("records") if rec is not None and not rec.empty else []
    except Exception:  # noqa: BLE001
        rows = []
    dist = []
    for r in rows[:4]:
        d = {k: int(r.get(k) or 0) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")}
        d["period"] = r.get("period")
        d["total"] = sum(v for k, v in d.items() if k != "period")
        d["bull"] = round((d["strongBuy"] + d["buy"]) / d["total"] * 100) if d["total"] else None
        dist.append(d)
    out["dist"] = dist
    if len(dist) >= 2 and dist[0]["bull"] is not None and dist[-1]["bull"] is not None:
        out["bull_chg"] = dist[0]["bull"] - dist[-1]["bull"]
    return out


# ── 綜合評分（四個面向各給「偏多／中性／偏空」）───────────────

def scorecard(s: dict) -> list[dict]:
    te, va, fu, an, ri = s["tech"], s["valuation"], s["fund"], s["analyst"], s["risk"]
    cards = []

    def add(name, tone, verdict, why):
        cards.append({"name": name, "tone": tone, "verdict": verdict, "why": why})

    # 技術面
    pts = 0
    pts += 1 if (te.get("vs200") or 0) > 0 else -1
    pts += 1 if (te.get("vs50") or 0) > 0 else -1
    spy = (te["rel"].get("SPY") or {}).get("3M")
    if spy is not None:
        pts += 1 if spy > 0 else -1
    why = f"{te.get('trend', '')}，距 200 日線 {te['vs200']:+.1f}%" if te.get("vs200") is not None else te.get("trend", "")
    if spy is not None:
        why += f"，近 3 個月{'贏' if spy > 0 else '輸'}大盤 {abs(spy):.1f} 個百分點"
    add("技術面", "up" if pts >= 2 else "down" if pts <= -2 else "flat",
        "偏多" if pts >= 2 else "偏空" if pts <= -2 else "中性", why)

    # 估值
    ph = va.get("pe_hist")
    if ph:
        tone = "up" if ph["pct"] <= 30 else "down" if ph["pct"] >= 70 else "flat"
        verdict = "便宜" if ph["pct"] <= 30 else "偏貴" if ph["pct"] >= 70 else "合理"
        pos = "近年最低區" if ph["pct"] <= 5 else "近年最高區" if ph["pct"] >= 95 else f"近年 {ph['pct']}% 分位"
        why = f"本益比 {ph['cur']:.1f} 倍，處於{pos}，中位數 {ph['med']:.1f} 倍"
    elif va.get("pe_fwd"):
        verdict, tone = "—", "flat"
        why = f"預估本益比 {va['pe_fwd']:.1f} 倍（歷史資料不足，無法比較）"
    else:
        verdict, tone, why = "—", "flat", "沒有足夠的獲利資料"
    if va.get("peg"):
        why += f"，PEG {va['peg']:.2f}"
    add("估值", tone, verdict, why)

    # 基本面
    pts = 0
    if fu.get("rev_growth") is not None:
        pts += 1 if fu["rev_growth"] > 10 else -1 if fu["rev_growth"] < 0 else 0
    if fu.get("op_margin") is not None:
        pts += 1 if fu["op_margin"] > 20 else -1 if fu["op_margin"] < 5 else 0
    if fu.get("fcf") is not None:
        pts += 1 if fu["fcf"] > 0 else -1
    if fu.get("debt_ebitda") is not None:
        pts += -1 if fu["debt_ebitda"] > 3 else 0
    bits = []
    if fu.get("rev_growth") is not None:
        bits.append(f"營收年增 {fu['rev_growth']:+.1f}%")
    if fu.get("op_margin") is not None:
        bits.append(f"營業利益率 {fu['op_margin']:.1f}%")
    if fu.get("net_cash") is not None:
        bits.append(("淨現金" if fu["net_cash"] >= 0 else "淨負債") + f" {abs(fu['net_cash']) / 1e9:,.1f}B")
    add("基本面", "up" if pts >= 2 else "down" if pts <= -1 else "flat",
        "強健" if pts >= 2 else "疲弱" if pts <= -1 else "普通", "、".join(bits))

    # 分析師與風險
    if an.get("upside") is not None:
        tone = "up" if an["upside"] >= 15 else "down" if an["upside"] <= 0 else "flat"
        why = f"平均目標價 ${an['mean']:,.2f}，{'潛在上漲' if an['upside'] >= 0 else '低於現價'} {an['upside']:+.1f}%，共識「{an['key_zh']}」、{an['n']} 位分析師"
        add("分析師", tone, "看好" if an["upside"] >= 15 else "保守" if an["upside"] <= 0 else "中性", why)
    beta = ri.get("beta") or ri.get("beta_yf")
    why = f"年化波動 {ri['vol']:.0f}%，近一年最大回檔 {ri['mdd']:.0f}%"
    if beta:
        why += f"，Beta {beta:.2f}"
    hi = ri["vol"] >= 45 or (beta or 1) >= 1.6
    lo = ri["vol"] <= 22 and (beta or 1) <= 0.9
    add("風險", "down" if hi else "up" if lo else "flat", "高" if hi else "低" if lo else "中", why)
    return cards


def enrich(snap: dict, t: yf.Ticker, info: dict, close: pd.Series) -> dict:
    """在 build_company_snapshot 的結果上加上完整的個股分析。"""
    etf = YF_SECTOR_ETF.get(info.get("sector") or "")
    bench = pd.DataFrame()
    try:
        from .market import _download
        bench, _ = _download([x for x in ["SPY", etf] if x], period="2y")
        bench.index = pd.to_datetime(bench.index).normalize()
        bench = bench[bench.index <= close.index[-1]]
    except Exception as e:  # noqa: BLE001
        log.warning("大盤／類股資料取得失敗：%s", e)
    snap["sector_zh"] = YF_SECTOR_ZH.get(info.get("sector") or "", info.get("sector") or "")
    snap["tech"] = technical(close, bench, etf)
    snap["risk"] = risk(close, bench["SPY"] if "SPY" in bench else None, info)
    snap["valuation"] = valuation(close, snap.get("eps", []), info)
    snap["fund"] = fundamentals(t, info)
    snap["analyst"] = analyst(t, info, float(close.iloc[-1]))
    # 圖表用的價格與比較序列（近一年、每日）
    c = close.iloc[-260:]
    ma50 = close.rolling(50).mean().reindex(c.index)
    ma200 = close.rolling(200).mean().reindex(c.index)
    snap["px"] = [[d.strftime("%Y-%m-%d"), round(float(v), 2), _r(_f(a)), _r(_f(b))]
                  for d, v, a, b in zip(c.index, c, ma50, ma200)]
    rel = {snap["symbol"]: c}
    for b in ["SPY", etf]:
        if b and b in bench:
            rel[b] = bench[b].reindex(c.index).ffill()
    snap["rel_px"] = {k: [round(float(v / s.dropna().iloc[0] * 100), 2) if pd.notna(v) else None for v in s]
                      for k, s in rel.items()}
    snap["rel_dates"] = [d.strftime("%Y-%m-%d") for d in c.index]
    try:  # 長期資料（10–20 年股價、SEC 財報、估值比率）
        from . import longterm
        snap["lt"] = longterm.build(t)
    except Exception as e:  # noqa: BLE001
        log.warning("%s 長期資料失敗：%s", snap["symbol"], e)
        snap["lt"] = None
    snap["score"] = scorecard(snap)
    # 積木是否可用（blocks.py 的 needs 只看單一欄位）
    snap["has_pe_hist"] = bool(snap["valuation"].get("pe_hist"))
    lt = snap.get("lt") or {}
    snap["has_lt_price"] = bool(lt.get("price"))
    snap["has_years"] = len(snap["fund"].get("years") or []) >= 2 or bool(lt.get("fin"))
    snap["has_pe_hist"] = snap["has_pe_hist"] or bool(lt.get("ratios"))
    snap["has_targets"] = bool(snap["analyst"].get("mean") and snap["analyst"].get("low") and snap["analyst"].get("high"))
    return snap
