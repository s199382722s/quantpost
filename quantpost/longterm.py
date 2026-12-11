"""長期資料（參考 Macrotrends）：個股 10–20 年財報與估值、長期股價、年度表。

- 財報：SEC EDGAR companyfacts（data.sec.gov，免金鑰）。美國公司（10-K/10-Q）才有；
  外國公司（20-F）或抓不到時回傳 None，圖表退回原本的短期版本。
- 每股數字依「申報日之後的股票分割」換算，和 Yahoo 的分割調整後股價一致。
- 估值比率用「期末日」對齊近四季（TTM）數字，與 Macrotrends 的做法相同。
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime

import pandas as pd
import requests
import yfinance as yf

from .config import DATA_DIR

log = logging.getLogger(__name__)
SEC_DIR = DATA_DIR / "sec"
SEC_DIR.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "quantpost personal-research/1.0"}
YEARS = 20

REV = ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
       "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"]
NI = ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"]
EPS = ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"]
OCF = ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]
CAPEX = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]
GP = ["GrossProfit"]
OPI = ["OperatingIncomeLoss"]
EQ = ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
SH = ["WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"]


# ── SEC 下載（快取一天）──────────────────────────────────────

def cik_for(t: yf.Ticker) -> str | None:
    cache = SEC_DIR / "cik.json"
    m = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    sym = t.ticker.upper()
    if sym in m:
        return m[sym]
    try:
        for f in t.sec_filings or []:
            hit = re.search(r"_(\d+)$", f.get("edgarUrl", ""))
            if hit:
                m[sym] = hit.group(1).zfill(10)
                cache.write_text(json.dumps(m), encoding="utf-8")
                return m[sym]
    except Exception as e:  # noqa: BLE001
        log.warning("%s 找不到 SEC 代碼：%s", sym, e)
    return None


def company_facts(cik: str) -> dict | None:
    p = SEC_DIR / f"CIK{cik}.json"
    if p.exists() and time.time() - p.stat().st_mtime < 86400:
        return json.loads(p.read_text(encoding="utf-8"))
    try:
        r = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=UA, timeout=60)
        r.raise_for_status()
        p.write_text(r.text, encoding="utf-8")
        return r.json()
    except Exception as e:  # noqa: BLE001
        log.warning("SEC companyfacts %s 下載失敗：%s", cik, e)
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ── 解析 ─────────────────────────────────────────────────

def _split_factor(splits: pd.Series):
    sp = [(pd.Timestamp(d).tz_localize(None), float(r)) for d, r in splits.items() if r and r > 0] if splits is not None else []

    def f(filed: str) -> float:
        fd = pd.Timestamp(filed)
        x = 1.0
        for d, r in sp:
            if d > fd:
                x *= r
        return x
    return f


def _facts(g: dict, tags: list[str], kind: str, adj=None, per_share=False) -> dict:
    """回傳 {(start, end): 值}（kind=dur）或 {end: 值}（kind=inst）。多個 tag 依優先順序合併。"""
    out: dict = {}
    for tag in tags:
        node = g.get(tag)
        if not node:
            continue
        best: dict = {}
        for unit, rows in node["units"].items():
            for x in rows:
                if x.get("form", "").split("/")[0] not in ("10-K", "10-Q", "10-KT", "8-K"):
                    continue
                key = (x.get("start"), x["end"]) if kind == "dur" else x["end"]
                if kind == "dur" and not x.get("start"):
                    continue
                if key not in best or x["filed"] > best[key][1]:
                    v = float(x["val"])
                    if v == 0 and kind == "inst":
                        continue
                    if adj:
                        k = adj(x["filed"])
                        v = v / k if per_share else v * k
                    best[key] = (v, x["filed"])
        for k, (v, _) in best.items():
            out.setdefault(k, v)
    return out


def _days(a: str, b: str) -> int:
    return (pd.Timestamp(b) - pd.Timestamp(a)).days


def _annual(d: dict) -> dict:
    return {e: v for (s, e), v in d.items() if 350 <= _days(s, e) <= 380}


def _quarters(d: dict) -> dict:
    """季資料：直接取 3 個月的值；第四季用全年減前三季。回傳 {end: 值}。"""
    q = {e: v for (s, e), v in d.items() if 80 <= _days(s, e) <= 100}
    for (s, e), v in d.items():
        if 350 <= _days(s, e) <= 380 and e not in q:
            inside = [qe for qe in q if pd.Timestamp(s) < pd.Timestamp(qe) < pd.Timestamp(e)]
            if len(inside) == 3:
                q[e] = v - sum(q[x] for x in inside)
    return dict(sorted(q.items()))


def _ttm(q: dict) -> dict:
    ends = sorted(q)
    out = {}
    for i in range(3, len(ends)):
        w = ends[i - 3:i + 1]
        if _days(w[0], w[-1]) <= 300:  # 四季要連續
            out[ends[i]] = sum(q[x] for x in w)
    return out


def _pick(d: dict, end: str):
    """取 end 當天或之前最近的一筆（季末日期不一定完全相同）。"""
    ks = [k for k in d if k <= end and _days(k, end) <= 100]
    return d[max(ks)] if ks else None


def financials(t: yf.Ticker) -> dict | None:
    cik = cik_for(t)
    data = company_facts(cik) if cik else None
    g = (data or {}).get("facts", {}).get("us-gaap")
    if not g:
        return None
    try:
        splits = t.splits
    except Exception:  # noqa: BLE001
        splits = None
    adj = _split_factor(splits)
    rev, ni = _facts(g, REV, "dur"), _facts(g, NI, "dur")
    eps = _facts(g, EPS, "dur", adj, per_share=True)
    sh = _facts(g, SH, "dur", adj)
    ocf, capex = _facts(g, OCF, "dur"), _facts(g, CAPEX, "dur")
    gp, opi = _facts(g, GP, "dur"), _facts(g, OPI, "dur")
    eq = _facts(g, EQ, "inst")
    a_rev = _annual(rev)
    if len(a_rev) < 3:
        return None
    a_ni, a_eps, a_ocf, a_cap, a_gp, a_opi = (_annual(x) for x in (ni, eps, ocf, capex, gp, opi))
    years = []
    for end in sorted(a_rev)[-YEARS:]:
        r = a_rev[end]
        y = {"fy": f"FY{end[:4]}", "end": end, "revenue": r, "net": a_ni.get(end), "eps": a_eps.get(end),
             "ocf": a_ocf.get(end), "capex": a_cap.get(end), "gp": a_gp.get(end), "opi": a_opi.get(end),
             "equity": eq.get(end)}
        if y["ocf"] is not None and y["capex"] is not None:
            y["fcf"] = y["ocf"] - y["capex"]
        if y["net"] is not None and r:
            y["net_margin"] = round(y["net"] / r * 100, 1)
        if y["gp"] is not None and r:
            y["gross_margin"] = round(y["gp"] / r * 100, 1)
        years.append(y)
    for i in range(1, len(years)):
        p, c = years[i - 1], years[i]
        if p["revenue"] and _days(p["end"], c["end"]) < 400:
            c["rev_yoy"] = round((c["revenue"] / p["revenue"] - 1) * 100, 1)
        if p.get("eps") and c.get("eps") is not None and p["eps"] > 0:
            c["eps_yoy"] = round((c["eps"] / p["eps"] - 1) * 100, 1)
    q_rev, q_ni, q_eps = _quarters(rev), _quarters(ni), _quarters(eps)
    q_sh = {e: v for (s, e), v in sh.items() if 80 <= _days(s, e) <= 100}
    t_rev, t_ni, t_eps = _ttm(q_rev), _ttm(q_ni), _ttm(q_eps)
    ttm = []
    for end in sorted(t_rev):
        ttm.append({"end": end, "rev": t_rev[end], "ni": t_ni.get(end), "eps": t_eps.get(end),
                    "shares": _pick(q_sh, end), "equity": _pick(eq, end)})
    out = {"cik": cik, "name": data.get("entityName"), "years": years, "ttm": ttm}
    if len(years) >= 2:
        n = min(10, len(years) - 1)
        a, b = years[-1 - n]["revenue"], years[-1]["revenue"]
        if a and a > 0 and b > 0:
            out["rev_cagr"] = {"n": n, "v": round(((b / a) ** (1 / n) - 1) * 100, 1)}
    if ttm and len(ttm) >= 5:
        cur, prev = ttm[-1], ttm[-5]
        out["ttm_now"] = {"end": cur["end"], "rev": cur["rev"], "ni": cur["ni"], "eps": cur["eps"],
                          "rev_yoy": round((cur["rev"] / prev["rev"] - 1) * 100, 1) if prev["rev"] else None}
    return out


# ── 長期股價與年度表 ──────────────────────────────────────

def price_history(t: yf.Ticker) -> pd.Series | None:
    """分割調整後、未含股息調整的收盤價（和報價一致），最多 YEARS 年。"""
    try:
        px = t.history(period="max", interval="1d", auto_adjust=False)
    except Exception as e:  # noqa: BLE001
        log.warning("%s 長期股價取得失敗：%s", t.ticker, e)
        return None
    if px is None or px.empty:
        return None
    c = px["Close"].copy()
    c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
    return c[c.index >= c.index[-1] - pd.DateOffset(years=YEARS)].dropna()


def price_years(c: pd.Series) -> list[dict]:
    out = []
    prev_close = None
    for y, s in c.groupby(c.index.year):
        row = {"year": int(y), "avg": round(float(s.mean()), 2), "open": round(float(s.iloc[0]), 2),
               "high": round(float(s.max()), 2), "low": round(float(s.min()), 2), "close": round(float(s.iloc[-1]), 2),
               "ytd": y == c.index[-1].year}
        base = prev_close if prev_close else None
        row["chg"] = round((float(s.iloc[-1]) / base - 1) * 100, 1) if base else None
        prev_close = float(s.iloc[-1])
        out.append(row)
    return out


def _stats(s: pd.Series, years: int = 10) -> dict | None:
    s = s.dropna()
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    if len(s) < 20:
        return None
    cur = float(s.iloc[-1])
    return {"cur": round(cur, 1), "med": round(float(s.median()), 1), "lo": round(float(s.min()), 1),
            "hi": round(float(s.max()), 1), "pct": round(float((s < cur).mean() * 100)),
            "start": s.index[0].strftime("%Y-%m-%d")}


def ratios(c: pd.Series, fin: dict) -> dict:
    """週資料的 P/E、P/S、P/B（TTM，依季末對齊）。"""
    w = c.resample("W-FRI").last().dropna()
    tt = pd.DataFrame(fin["ttm"])
    if tt.empty:
        return {}
    tt.index = pd.to_datetime(tt["end"])
    tt = tt.reindex(w.index.union(tt.index)).ffill().reindex(w.index)
    out: dict = {}
    ok = tt["shares"] > 0
    pe = (w / tt["eps"]).where(tt["eps"] > 0)
    ps = (w * tt["shares"] / tt["rev"]).where((tt["rev"] > 0) & ok)
    pb = (w * tt["shares"] / tt["equity"]).where((tt["equity"] > 0) & ok)
    for k, s in (("pe", pe), ("ps", ps), ("pb", pb)):
        s = s.dropna()
        if len(s) > 50:  # 申報資料偶有 0 或單位錯誤，去掉明顯不合理的點
            s = s[s > s.median() * 0.08]
        s = s[s < s.quantile(0.995) * 1.5] if len(s) > 50 else s  # 去掉虧損轉盈附近的極端值
        st = _stats(s)
        if st:
            # 圖表上限：本益比在獲利很薄時會衝到幾百倍，畫圖時截在 99 分位
            st["cap"] = round(float(s.quantile(0.98)), 1)
            out[k] = {**st, "series": [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in s.items()]}
    return out


def build(t: yf.Ticker) -> dict | None:
    c = price_history(t)
    if c is None or len(c) < 260:
        return None
    m = c.resample("ME").last().dropna()
    out = {"price": [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in m.items()],
           "price_last": [c.index[-1].strftime("%Y-%m-%d"), round(float(c.iloc[-1]), 2)],
           "price_years": price_years(c), "src": "Yahoo Finance"}
    if out["price"][-1][0][:7] == out["price_last"][0][:7]:
        out["price"][-1] = out["price_last"]
    first = float(c.iloc[0])
    n_years = (c.index[-1] - c.index[0]).days / 365.25
    out["total"] = {"since": c.index[0].strftime("%Y-%m-%d"), "x": round(float(c.iloc[-1]) / first, 1),
                    "cagr": round(((float(c.iloc[-1]) / first) ** (1 / n_years) - 1) * 100, 1) if n_years > 1 else None}
    for n in (5, 10):
        s = c[c.index >= c.index[-1] - pd.DateOffset(years=n)]
        if (c.index[-1] - c.index[0]).days >= n * 365 - 10:
            out[f"ret{n}"] = round((float(c.iloc[-1]) / float(s.iloc[0]) - 1) * 100, 1)
    fin = financials(t)
    if fin:
        out["fin"] = fin
        out["ratios"] = ratios(c, fin)
        out["src"] = "Yahoo Finance（股價）、SEC EDGAR（財報）"
    out["recessions"] = recessions(out["price"][0][0])
    out["built"] = datetime.now().isoformat(timespec="seconds")
    return out


def recessions(since: str = "1990-01-01") -> list[list[str]]:
    """NBER 經濟衰退期（FRED USREC），回傳 [[開始, 結束], ...]。"""
    try:
        from .macro import fred
        r = fred("USREC", max_age_hours=24 * 7)
    except Exception as e:  # noqa: BLE001
        log.warning("USREC 取得失敗：%s", e)
        return []
    out, start = [], None
    for d, v in r.items():
        if v >= 1 and start is None:
            start = d
        elif v < 1 and start is not None:
            out.append([start.strftime("%Y-%m-%d"), (d - pd.Timedelta(days=1)).strftime("%Y-%m-%d")])
            start = None
    if start is not None:
        out.append([start.strftime("%Y-%m-%d"), r.index[-1].strftime("%Y-%m-%d")])
    return [x for x in out if x[1] >= since]
