"""量化指標週報。

- 動能排行：S&P 500 成分股的 12-1 個月動能（過去 12 個月報酬，扣掉最近 1 個月，避開短期反轉）。
- 類股輪動：11 大類股 1 週／1 個月／3 個月／6 個月／今年以來報酬。
- 因子表現：動能、品質、價值、低波動、小型股、等權重 ETF 相對標普500（SPY）的超額報酬。
- 市場體質：站上 50／200 日線的成分股比例（近 6 個月走勢）。
- 波動度：VIX（隱含波動）vs 標普500 20 日實現波動。
- 季節性：標普500 自 1950 年以來各月份平均報酬與上漲機率。
- 訊號總覽、類股相對輪動（RRG）、風險偏好比值、動能十分位檢驗。
"""
from __future__ import annotations

import logging
from datetime import datetime

import numpy as np
import pandas as pd
import yfinance as yf

from . import db
from .config import SECTORS
from .earnings import last_session
from .market import _download, sp500_constituents

log = logging.getLogger(__name__)

FACTORS = {
    "MTUM": "動能", "QUAL": "品質", "VLUE": "價值", "USMV": "低波動", "IWM": "小型股", "RSP": "等權重",
}
PERIODS = {"1W": ("1 週", 5), "1M": ("1 個月", 21), "3M": ("3 個月", 63), "6M": ("6 個月", 126)}
MONTH_ZH = ["1 月", "2 月", "3 月", "4 月", "5 月", "6 月", "7 月", "8 月", "9 月", "10 月", "11 月", "12 月"]

SECTOR_ZH = {
    "Information Technology": "科技", "Communication Services": "通訊服務", "Consumer Discretionary": "非必需消費",
    "Financials": "金融", "Health Care": "醫療保健", "Industrials": "工業", "Energy": "能源",
    "Materials": "原物料", "Consumer Staples": "必需消費", "Utilities": "公用事業", "Real Estate": "房地產",
}


def _ret(s: pd.Series, n: int) -> float | None:
    s = s.dropna()
    if len(s) <= n:
        return None
    return round(float(s.iloc[-1] / s.iloc[-1 - n] - 1) * 100, 2)


def _ytd(s: pd.Series) -> float | None:
    s = s.dropna()
    prior = s[s.index.year < s.index[-1].year]
    if prior.empty:
        return None
    return round(float(s.iloc[-1] / prior.iloc[-1] - 1) * 100, 2)


def _returns(s: pd.Series) -> dict:
    out = {k: _ret(s, n) for k, (_, n) in PERIODS.items()}
    out["YTD"] = _ytd(s)
    return out


# ── 各區塊 ───────────────────────────────────────────────────────────

def momentum(close: pd.DataFrame, cons: pd.DataFrame, top: int = 10, bottom: int = 10) -> dict:
    """風險調整動能：12-1 報酬 ÷ 年化波動。單看報酬容易被少數暴漲股（例如生技、小型股）霸榜，
    除以波動後，排的是「漲得又多又穩」的股票，這也是多數量化動能策略的做法。
    資料不足 13 個月的股票（新上市、新納入）不排名。"""
    px = close.dropna(axis=1, thresh=len(close) - 30)
    if len(px) < 330:
        return {}
    mom = (px.iloc[-22] / px.iloc[-253] - 1) * 100
    vol = px.pct_change().iloc[-252:].std() * np.sqrt(252) * 100
    score = (mom / vol).replace([np.inf, -np.inf], np.nan).dropna()
    r1m = (px.iloc[-1] / px.iloc[-22] - 1) * 100
    ma200 = px.iloc[-200:].mean()
    above = px.iloc[-1] > ma200
    hi = px.iloc[-252:].max()
    off_hi = (px.iloc[-1] / hi - 1) * 100
    score = score.sort_values(ascending=False)
    names = cons.set_index("ticker")["name"].to_dict()
    sectors = cons.set_index("ticker")["sector"].to_dict()

    def row(t):
        return {"ticker": t, "name": str(names.get(t, t))[:24], "sector": SECTOR_ZH.get(sectors.get(t, ""), ""),
                "mom": round(float(mom[t]), 1), "vol": round(float(vol[t]), 1), "score": round(float(score[t]), 2),
                "r1m": round(float(r1m[t]), 1), "off_high": round(float(off_hi[t]), 1), "above200": bool(above[t])}

    decile = score.iloc[: max(1, len(score) // 10)]
    by_sector = pd.Series([SECTOR_ZH.get(sectors.get(t, ""), "其他") for t in decile.index]).value_counts()
    raw_top = mom.dropna().sort_values(ascending=False).index[:3]
    return {
        "universe": int(score.size),
        "median": round(float(mom.median()), 1),
        "top": [row(t) for t in score.index[:top]],
        "bottom": [row(t) for t in score.index[::-1][:bottom]],
        "raw_top": [row(t) for t in raw_top],
        "top_decile_sectors": [{"sector": s, "count": int(c)} for s, c in by_sector.items()],
        "deciles": {"1M": _decile_test(px, 21), "3M": _decile_test(px, 63)},
    }


def _decile_test(px: pd.DataFrame, h: int) -> dict:
    """動能因子檢驗：h 天前依 12-1 動能分成 10 組，看之後 h 天各組平均報酬。
    第 10 組（最強）減第 1 組（最弱）＝ 動能價差，正值代表動能延續、負值代表動能反轉。"""
    f = -1 - h  # 形成日
    formation = (px.iloc[f - 21] / px.iloc[f - 252] - 1).dropna()
    fwd = (px.iloc[-1] / px.iloc[f] - 1).reindex(formation.index).dropna() * 100
    formation = formation.reindex(fwd.index)
    groups = pd.qcut(formation.rank(method="first"), 10, labels=False) + 1
    avg = fwd.groupby(groups).mean()
    return {"avg": [round(float(avg.get(k, np.nan)), 2) for k in range(1, 11)],
            "spread": round(float(avg.get(10) - avg.get(1)), 2), "days": h,
            "since": px.index[f].strftime("%Y-%m-%d")}


def health(close: pd.DataFrame, days: int = 126) -> dict:
    """站上 50／200 日線的成分股比例，近 6 個月每日序列。"""
    px = close.dropna(axis=1, how="all")
    ma50 = px.rolling(50, min_periods=50).mean()
    ma200 = px.rolling(200, min_periods=200).mean()
    a50 = ((px > ma50).sum(axis=1) / ma50.notna().sum(axis=1) * 100).iloc[-days:]
    a200 = ((px > ma200).sum(axis=1) / ma200.notna().sum(axis=1) * 100).iloc[-days:]
    hi = px.rolling(252, min_periods=200).max()
    lo = px.rolling(252, min_periods=200).min()
    nh = (px >= hi).sum(axis=1).iloc[-days:]
    nl = (px <= lo).sum(axis=1).iloc[-days:]
    return {
        "dates": [d.strftime("%Y-%m-%d") for d in a50.index],
        "above_50": [round(float(v), 1) for v in a50],
        "above_200": [round(float(v), 1) for v in a200],
        "net_highs": [int(v) for v in (nh - nl)],
        "new_highs_5d": int(nh.iloc[-5:].sum()), "new_lows_5d": int(nl.iloc[-5:].sum()),
        "latest": {"above_50": round(float(a50.iloc[-1]), 1), "above_200": round(float(a200.iloc[-1]), 1),
                   "above_50_1m": round(float(a50.iloc[-22]), 1), "above_200_1m": round(float(a200.iloc[-22]), 1)},
    }


def volatility(spx: pd.Series, vix: pd.Series, days: int = 252) -> dict:
    rv = spx.pct_change().rolling(20).std() * np.sqrt(252) * 100
    df = pd.DataFrame({"vix": vix, "rv": rv}).dropna().iloc[-days:]
    peak = spx.cummax()
    dd = (spx / peak - 1) * 100
    v = df["vix"]
    return {
        "dates": [d.strftime("%Y-%m-%d") for d in df.index],
        "vix": [round(float(x), 2) for x in df["vix"]],
        "rv": [round(float(x), 2) for x in df["rv"]],
        "latest": {"vix": round(float(v.iloc[-1]), 2), "rv": round(float(df["rv"].iloc[-1]), 2),
                   "vix_pct_rank": round(float((v < v.iloc[-1]).mean() * 100)),  # 過去一年的百分位
                   "drawdown": round(float(dd.iloc[-1]), 2),
                   "max_dd_1y": round(float(dd.iloc[-days:].min()), 2)},
    }


def seasonality(asof: pd.Timestamp, since: int = 1950) -> dict:
    h = yf.download("^GSPC", period="max", interval="1d", auto_adjust=True, progress=False)["Close"]
    if isinstance(h, pd.DataFrame):
        h = h.iloc[:, 0]
    h.index = pd.to_datetime(h.index).tz_localize(None)
    h = h[(h.index.year >= since - 1) & (h.index <= asof)]
    m = h.resample("ME").last().pct_change().dropna() * 100
    # 只用「完整」的月份；本月還沒結束，另外算
    m = m[m.index < asof.to_period("M").start_time]
    m = m[m.index.year >= since]
    stats = []
    for i in range(1, 13):
        x = m[m.index.month == i]
        stats.append({"month": i, "label": MONTH_ZH[i - 1], "avg": round(float(x.mean()), 2),
                      "median": round(float(x.median()), 2), "win": round(float((x > 0).mean() * 100)),
                      "n": int(x.size)})
    cur = asof.month
    month_start = h[h.index < asof.to_period("M").start_time].iloc[-1]
    mtd = round(float(h.iloc[-1] / month_start - 1) * 100, 2)
    last5 = m[m.index.month == cur].iloc[-5:]
    return {"since": since, "months": stats, "current": cur, "next": cur % 12 + 1, "mtd": mtd,
            "recent_same_month": [{"year": int(d.year), "ret": round(float(v), 2)} for d, v in last5.items()]}


RISK_PAIRS = [
    ("HYG", "IEF", "信用", "高收益債 ÷ 中期公債"),
    ("XLY", "XLP", "消費", "非必需 ÷ 必需消費"),
    ("SPHB", "SPLV", "風格", "高貝塔 ÷ 低波動"),
    ("CPER", "GLD", "景氣", "銅 ÷ 黃金"),
]


def risk_appetite(ec: pd.DataFrame, days: int = 126) -> list[dict]:
    """風險偏好：比值上升＝資金偏好風險資產。比值在 50 日均線之上且近 20 日上升＝偏多，兩者皆否＝偏空。"""
    out = []
    for a, b, name, desc in RISK_PAIRS:
        if a not in ec or b not in ec:
            continue
        r = (ec[a] / ec[b]).dropna()
        if len(r) < days + 50:
            continue
        ma = r.rolling(50).mean()
        ch20 = float(r.iloc[-1] / r.iloc[-21] - 1) * 100
        above = bool(r.iloc[-1] > ma.iloc[-1])
        status = 1 if above and ch20 > 0 else -1 if not above and ch20 < 0 else 0
        seg = r.iloc[-days:]
        out.append({"name": name, "desc": desc, "pair": f"{a}/{b}", "ch20": round(ch20, 2), "above_ma50": above,
                    "status": status, "dates": [d.strftime("%Y-%m-%d") for d in seg.index],
                    "values": [round(float(v), 2) for v in seg / seg.iloc[0] * 100]})
    return out


def rrg(ec: pd.DataFrame, names: dict, bench: str = "SPY", tail: int = 4) -> list[dict]:
    """類股相對輪動圖（RRG 的簡化版）：
    相對強度＝類股 ÷ SPY；X 軸「相對強弱」＝相對強度 ÷ 其 10 週均值 × 100；
    Y 軸「相對動能」＝相對強弱 ÷ 4 週前 × 100。以週收盤計算。"""
    wk = ec.resample("W-FRI").last()
    out = []
    for t, name in names.items():
        if t not in wk:
            continue
        rs = (wk[t] / wk[bench]).dropna().ewm(span=3).mean()  # 先平滑，去掉單週雜訊
        ratio = 100 * rs / rs.rolling(10).mean()
        mom = (100 * ratio / ratio.shift(4)).ewm(span=3).mean()
        df = pd.DataFrame({"x": ratio, "y": mom}).dropna().iloc[-tail:]
        if df.empty:
            continue
        x, y = float(df["x"].iloc[-1]), float(df["y"].iloc[-1])
        quad = ("領先" if y >= 100 else "轉弱") if x >= 100 else ("改善" if y >= 100 else "落後")
        out.append({"ticker": t, "name": name, "x": round(x, 2), "y": round(y, 2), "quadrant": quad,
                    "tail_x": [round(float(v), 2) for v in df["x"]], "tail_y": [round(float(v), 2) for v in df["y"]]})
    return out


def trend(spx: pd.Series) -> dict:
    s = spx.dropna()
    ma50, ma200 = s.rolling(50).mean(), s.rolling(200).mean()
    return {"close": round(float(s.iloc[-1]), 2), "ma50": round(float(ma50.iloc[-1]), 2),
            "ma200": round(float(ma200.iloc[-1]), 2),
            "vs50": round(float(s.iloc[-1] / ma50.iloc[-1] - 1) * 100, 2),
            "vs200": round(float(s.iloc[-1] / ma200.iloc[-1] - 1) * 100, 2),
            "golden": bool(ma50.iloc[-1] > ma200.iloc[-1])}


STATUS_ZH = {1: "偏多", 0: "中性", -1: "偏空", None: "風格"}


def signals(snap: dict) -> dict:
    """把各項指標整理成「訊號總覽」：每一項給讀數、方向與一句解讀。門檻是常見的經驗值，寫在 note 裡。"""
    out = []
    t = snap["trend"]
    st = 1 if t["vs200"] > 0 and t["golden"] else -1 if t["vs200"] < 0 else 0
    out.append({"name": "長期趨勢", "value": f"距 200 日線 {t['vs200']:+.1f}%",
                "status": st, "note": "50 日線在 200 日線之上" if t["golden"] else "50 日線在 200 日線之下（死亡交叉）"})
    out.append({"name": "短期趨勢", "value": f"距 50 日線 {t['vs50']:+.1f}%",
                "status": 1 if t["vs50"] > 0 else -1, "note": "站上 50 日線" if t["vs50"] > 0 else "跌破 50 日線"})
    lt = snap["health"]["latest"]
    d = lt["above_200"] - lt["above_200_1m"]
    out.append({"name": "市場寬度", "value": f"{lt['above_200']:.0f}% 站上 200 日線",
                "status": 1 if lt["above_200"] >= 60 else -1 if lt["above_200"] <= 40 else 0,
                "note": f"較上月 {d:+.0f} 點；>60% 健康、<40% 偏弱"})
    h = snap["health"]
    net = h["new_highs_5d"] - h["new_lows_5d"]
    out.append({"name": "新高 vs 新低", "value": f"近 5 日淨新高 {net:+d}",
                "status": 1 if net > 0 else -1 if net < 0 else 0,
                "note": f"新高 {h['new_highs_5d']}、新低 {h['new_lows_5d']} 檔次"})
    ra = snap.get("risk", [])
    if ra:
        sc = sum(r["status"] for r in ra)
        out.append({"name": "風險偏好", "value": f"{sum(1 for r in ra if r['status'] > 0)}／{len(ra)} 項偏多",
                    "status": 1 if sc >= 2 else -1 if sc <= -2 else 0,
                    "note": "、".join(f"{r['name']}{'↑' if r['ch20'] > 0 else '↓'}" for r in ra) + "（近 20 日）"})
    v = snap["vol"]["latest"]
    out.append({"name": "波動度", "value": f"VIX {v['vix']:.1f}（一年第 {v['vix_pct_rank']} 百分位）",
                "status": -1 if v["vix_pct_rank"] >= 80 else 1 if v["vix_pct_rank"] <= 30 else 0,
                "note": f"實現波動 {v['rv']:.1f}，" + ("VIX 較高：市場在為後續風險付溢價" if v["vix"] > v["rv"]
                                                   else "高於 VIX：近期震盪比預期劇烈")})
    dm = (snap.get("momentum") or {}).get("deciles", {}).get("1M")
    if dm:
        out.append({"name": "動能因子", "value": f"強弱價差 {dm['spread']:+.1f} 個百分點（1 個月）",
                    "status": None, "note": "動能延續，強者恆強" if dm["spread"] > 0 else "動能反轉，落後股反彈"})
    se = snap.get("season")
    if se:
        cur = se["months"][se["current"] - 1]
        out.append({"name": "季節性", "value": f"{cur['label']}平均 {cur['avg']:+.2f}%、上漲 {cur['win']}%",
                    "status": 1 if cur["avg"] > 0.5 and cur["win"] >= 60 else -1 if cur["avg"] < 0 else 0,
                    "note": f"本月至今 {se['mtd']:+.2f}%；歷史統計，不是預測"})
    scored = [x["status"] for x in out if x["status"] is not None]
    pos, neg = scored.count(1), scored.count(-1)
    overall = "偏多" if pos - neg >= 2 else "偏空" if neg - pos >= 2 else "中性"
    return {"items": out, "pos": pos, "neg": neg, "neu": scored.count(0), "overall": overall}


def table_returns(close: pd.DataFrame, names: dict, bench: pd.Series | None = None) -> list[dict]:
    """各期間報酬；給 bench 時回傳超額報酬（減掉基準同期報酬，單位：百分點）。"""
    b = _returns(bench) if bench is not None else None
    rows = []
    for t, name in names.items():
        if t not in close:
            continue
        r = _returns(close[t])
        if b:
            r = {k: (None if r[k] is None or b[k] is None else round(r[k] - b[k], 2)) for k in r}
        rows.append({"ticker": t, "name": name, **r})
    return rows


# ── 快照 ─────────────────────────────────────────────────────────────

def build_quant_snapshot(asof_date: str | None = None) -> dict:
    asof = last_session()
    if asof_date:
        asof = min(asof, pd.Timestamp(asof_date))
    log.info("   下載 S&P 500 成分股 2 年價格（約 1 分鐘）…")
    cons = sp500_constituents()
    close, volume = _download(cons["ticker"].tolist(), period="2y")
    close = close[close.index <= asof]
    asof = close.index[-1]  # 指定日期剛好是假日時，取之前最近一個交易日
    db.save_prices(close.iloc[-30:], volume.loc[close.index[-30:]] if volume is not None else None)

    log.info("   下載類股、因子、風險偏好 ETF 與指數…")
    etf = list(SECTORS) + list(FACTORS) + ["SPY", "^GSPC", "^VIX"] + sorted({x for p in RISK_PAIRS for x in p[:2]})
    ec, _ = _download(etf, period="2y")
    ec = ec[ec.index <= asof]

    sectors = table_returns(ec, SECTORS)
    sectors.sort(key=lambda r: -(r["1M"] or -999))
    factors = table_returns(ec, FACTORS, bench=ec["SPY"])

    snap = {
        "asof": asof.strftime("%Y-%m-%d"),
        "generated": datetime.now().isoformat(timespec="seconds"),
        "momentum": momentum(close, cons),
        "sectors": sectors,
        "rrg": rrg(ec, SECTORS),
        "factors": factors,
        "spy": _returns(ec["SPY"]),
        "trend": trend(ec["^GSPC"]),
        "health": health(close),
        "risk": risk_appetite(ec),
        "vol": volatility(ec["^GSPC"].dropna(), ec["^VIX"].dropna()),
    }
    log.info("   計算季節性（標普500 自 1950 年）…")
    try:
        snap["season"] = seasonality(asof)
    except Exception as e:  # noqa: BLE001
        log.warning("季節性計算失敗：%s", e)
    snap["signals"] = signals(snap)
    return snap
