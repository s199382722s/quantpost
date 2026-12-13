"""抓取市場數據並計算每日盤後快照。資料來源：yfinance（免費）、Wikipedia（S&P 500 成分股）。"""
from __future__ import annotations

import io
import logging
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

from . import db
from .config import CROSS_ASSET, INDICES, MAG7, SECTORS

log = logging.getLogger(__name__)
UA = {"User-Agent": "Mozilla/5.0 (quantpost data fetcher)"}


_MEMO: dict = {}  # 同一個程序內 10 分鐘內重複下載同一批代號時直接重用（回補歷史時很有用）


def _download(tickers: list[str], period: str = "6mo") -> tuple[pd.DataFrame, pd.DataFrame]:
    key = (tuple(tickers), period)
    hit = _MEMO.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1].copy(), (hit[2].copy() if hit[2] is not None else None)
    close, volume = _download_raw(tickers, period)
    _MEMO[key] = (time.time(), close, volume)
    return close.copy(), (volume.copy() if volume is not None else None)


def _download_raw(tickers: list[str], period: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.DataFrame()
    for attempt in range(3):  # yfinance 偶爾會回傳空資料，重試幾次
        df = yf.download(tickers, period=period, interval="1d", auto_adjust=True,
                         group_by="column", progress=False, threads=True)
        if not df.empty:
            break
        time.sleep(3 * (attempt + 1))
    if df.empty:
        raise RuntimeError(f"yfinance 沒有回傳資料：{tickers[:5]}...")
    close = df["Close"]
    volume = df["Volume"] if "Volume" in df else None
    if isinstance(close, pd.Series):  # 單一代號
        close = close.to_frame(tickers[0])
        volume = volume.to_frame(tickers[0]) if volume is not None else None
    close.index = pd.to_datetime(close.index).tz_localize(None)
    if volume is not None:
        volume.index = close.index
    return close, volume


# 同一家公司有兩種股票、兩檔都在 S&P 500 裡（指數共約 503 檔）。統計以「公司」為單位：
# 次要股份（右邊那檔）不計，只留主要股份，所以成分股＝500 家。
DUAL_CLASS = {"GOOG": "GOOGL", "FOX": "FOXA", "NWS": "NWSA"}


def sp500_constituents(companies_only: bool = True) -> pd.DataFrame:
    """S&P 500 成分股。預設每家公司只留一檔（500 家）；companies_only=False 取全部 503 檔。"""
    df = _constituents_raw()
    if companies_only and not df.empty:
        df = df[~df["ticker"].isin(DUAL_CLASS)].reset_index(drop=True)
    return df


def _constituents_raw() -> pd.DataFrame:
    """每 7 天從 Wikipedia 更新一次成分股清單，其餘時間讀快取。"""
    cached, updated = db.load_constituents()
    if updated and (date.today() - date.fromisoformat(updated)).days < 7 and len(cached) > 400:
        return cached
    try:
        html = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
                            headers=UA, timeout=30).text
        t = pd.read_html(io.StringIO(html))[0]
        df = pd.DataFrame({
            "ticker": t["Symbol"].str.replace(".", "-", regex=False),
            "name": t["Security"],
            "sector": t["GICS Sector"],
        })
        db.save_constituents(df, date.today().isoformat())
        return df
    except Exception as e:  # noqa: BLE001
        log.warning("更新 S&P 500 成分股失敗，改用快取：%s", e)
        return cached


def _pct(s: pd.Series, n: int = 1) -> float | None:
    s = s.dropna()
    if len(s) <= n:
        return None
    return float(s.iloc[-1] / s.iloc[-1 - n] - 1) * 100


def _row(close: pd.DataFrame, t: str) -> dict:
    s = close[t].dropna()
    return {
        "close": float(s.iloc[-1]),
        "prev": float(s.iloc[-2]),
        "chg": float(s.iloc[-1] - s.iloc[-2]),
        "pct": _pct(s, 1),
        "pct_5d": _pct(s, 5),
        "pct_1m": _pct(s, 21),
        "ytd": _ytd(s),
    }


def _ytd(s: pd.Series) -> float | None:
    last = s.index[-1]
    prior = s[s.index < datetime(last.year, 1, 1)]
    if prior.empty:
        return None
    return float(s.iloc[-1] / prior.iloc[-1] - 1) * 100


def build_snapshot(include_breadth: bool = True, asof_date: str | None = None) -> dict:
    """回傳最近一個交易日（或指定的歷史日期 asof_date）的完整快照（純 JSON 可序列化）。"""
    core = list(INDICES) + list(SECTORS) + list(MAG7) + list(CROSS_ASSET)
    close, volume = _download(core, period="1y")
    db.save_prices(close, volume)

    idx = close[[t for t in INDICES if t in close]].dropna(how="all")
    complete = idx.dropna()
    if complete.empty:
        raise RuntimeError("指數資料不完整，請稍後再試")
    asof = complete.index[-1]
    # 美股盤中執行時，最後一根是未收盤的即時資料，排除它
    now_et = datetime.now(ZoneInfo("America/New_York"))
    if asof.date() == now_et.date() and (now_et.hour, now_et.minute) < (16, 15):
        asof = complete.index[-2]
    if asof_date:  # 回補歷史：取該日（或之前最近一個交易日）
        past = complete.index[complete.index <= pd.Timestamp(asof_date)]
        if past.empty:
            raise RuntimeError(f"{asof_date} 之前沒有資料")
        asof = min(asof, past[-1])
    idx = idx[idx.index <= asof]
    close = close[close.index <= asof]

    snap: dict = {"asof": asof.strftime("%Y-%m-%d"), "generated": datetime.now().isoformat(timespec="seconds")}

    def ok(t: str) -> bool:
        return t in close and close[t].dropna().size >= 2

    snap["indices"] = [{"ticker": t, "name": en, "name_zh": zh, **_row(close, t)}
                       for t, (en, zh) in INDICES.items() if ok(t)]
    # 近一個月走勢（以 100 為基準），給趨勢圖用
    recent = idx.iloc[-22:]
    snap["index_trend"] = {
        "dates": [d.strftime("%m/%d") for d in recent.index],
        "series": {t: [round(float(v), 2) for v in (recent[t] / recent[t].iloc[0] * 100)] for t in recent.columns},
    }
    # 成交量（S&P 500 指數量，與 20 日均量比較）
    if volume is not None and "^GSPC" in volume:
        v = volume["^GSPC"].dropna()
        v = v[v.index <= asof]
        if len(v) > 21 and v.iloc[-1] > 0:
            snap["volume"] = {"spx_volume": float(v.iloc[-1]),
                              "vs_20d": float(v.iloc[-1] / v.iloc[-21:-1].mean() - 1) * 100}

    snap["sectors"] = sorted(
        [{"ticker": t, "name_zh": zh, **_row(close, t)} for t, zh in SECTORS.items() if ok(t)],
        key=lambda r: r["pct"], reverse=True)
    snap["mag7"] = sorted(
        [{"ticker": t, "name_zh": zh, **_row(close, t)} for t, zh in MAG7.items() if ok(t)],
        key=lambda r: r["pct"], reverse=True)

    cross = []
    for t, (name, fmt, mode) in CROSS_ASSET.items():
        if not ok(t):
            continue
        r = _row(close, t)
        # BTC 週末也交易，但以美股收盤日為準
        r.update({"ticker": t, "name_zh": name, "fmt": fmt, "mode": mode})
        if mode == "bp":
            r["chg_bp"] = r["chg"] * 100
        cross.append(r)
    snap["cross_asset"] = cross

    if include_breadth:
        try:
            snap["breadth"] = _breadth(asof)
        except Exception as e:  # noqa: BLE001
            log.warning("市場廣度計算失敗：%s", e)
    return snap


def _breadth(asof: pd.Timestamp) -> dict:
    cons = sp500_constituents()
    if cons.empty:
        raise RuntimeError("沒有成分股清單")
    tickers = cons["ticker"].tolist()
    close, volume = _download(tickers, period="1y")
    db.save_prices(close, volume)
    close = close[close.index <= asof].dropna(axis=1, how="all")
    last, prev = close.iloc[-1], close.iloc[-2]
    pct = ((last / prev - 1) * 100).dropna()

    ma50 = close.rolling(50).mean().iloc[-1]
    ma200 = close.rolling(200).mean().iloc[-1]
    hi52 = close.iloc[-252:].max()
    lo52 = close.iloc[-252:].min()

    names = cons.set_index("ticker")["name"].to_dict()
    sectors = cons.set_index("ticker")["sector"].to_dict()

    def movers(series: pd.Series) -> list[dict]:
        return [{"ticker": t, "name": names.get(t, t), "sector": sectors.get(t, ""),
                 "pct": float(p), "close": float(last[t])} for t, p in series.items()]

    ok50, ok200 = ma50.notna() & last.notna(), ma200.notna() & last.notna()
    out = {
        "count": int(pct.size),
        "members": len(tickers),
        "unit": "company",  # 以公司計：雙股份公司只算主要那檔
        "missing": sorted(set(tickers) - set(pct.index)),
        "price_date": close.index[-1].strftime("%Y-%m-%d"),
        "advancers": int((pct > 0).sum()),
        "decliners": int((pct < 0).sum()),
        "unchanged": int((pct == 0).sum()),
        "above_50dma": float((last[ok50] > ma50[ok50]).sum() / max(int(ok50.sum()), 1) * 100),
        "above_200dma": float((last[ok200] > ma200[ok200]).sum() / max(int(ok200.sum()), 1) * 100),
        "n_50dma": int(ok50.sum()),
        "n_200dma": int(ok200.sum()),
        "new_52w_high": int((last >= hi52).sum()),
        "new_52w_low": int((last <= lo52).sum()),
        "top_gainers": movers(pct.nlargest(5)),
        "top_losers": movers(pct.nsmallest(5)),
        # 每檔當日漲跌幅（新聞分析用：新聞點名的個股當天怎麼走）
        "moves": {t: round(float(p), 2) for t, p in pct.items()},
    }
    out["checks"] = validate_breadth(out, asof)
    for c in out["checks"]:
        if c["level"] != "ok":
            log.warning("市場廣度驗證：%s", c["msg"])
    return out


def validate_breadth(b: dict, asof=None) -> list[dict]:
    """市場廣度的資料驗證：回傳 [{'level': 'ok'|'warn'|'error', 'msg': …}]。"""
    out = []
    total = b["advancers"] + b["decliners"] + b.get("unchanged", 0)
    if total != b["count"]:
        out.append({"level": "error", "msg": f"上漲 {b['advancers']} + 下跌 {b['decliners']} + 平盤 {b.get('unchanged', 0)} = {total}，"
                                              f"和有報價的 {b['count']} 家對不上"})
    else:
        out.append({"level": "ok", "msg": f"漲跌家數加總 {total} 家 = 有報價的成分股數"})
    members = b.get("members")
    if members is not None:
        if not 495 <= members <= 505:
            out.append({"level": "error", "msg": f"成分股清單有 {members} 家，可能沒抓完整（正常為 500 家）"})
        else:
            out.append({"level": "ok", "msg": f"成分股 {members} 家公司（雙股份公司只算一檔）"})
        miss = b.get("missing") or []
        if miss:
            out.append({"level": "warn" if len(miss) <= 5 else "error",
                        "msg": f"{len(miss)} 家當天沒有報價、未計入：{'、'.join(miss[:8])}{'…' if len(miss) > 8 else ''}"})
    for k, n in (("above_50dma", "n_50dma"), ("above_200dma", "n_200dma")):
        if b.get(n) is not None and b.get("count") and b[n] < b["count"]:
            out.append({"level": "ok", "msg": f"{'50' if '50d' in k else '200'} 日線比例以有足夠歷史的 {b[n]} 家計算"
                                           f"（{b['count'] - b[n]} 家上市時間不足）"})
        if not 0 <= b.get(k, 0) <= 100:
            out.append({"level": "error", "msg": f"{k} 數值異常：{b.get(k)}"})
    if b["new_52w_high"] + b["new_52w_low"] > b["count"]:
        out.append({"level": "error", "msg": "創新高＋創新低家數超過成分股數"})
    if asof is not None and b.get("price_date") and b["price_date"] < pd.Timestamp(asof).strftime("%Y-%m-%d"):
        out.append({"level": "error", "msg": f"成分股報價停在 {b['price_date']}，晚於報告日 {pd.Timestamp(asof):%Y-%m-%d} 的資料沒抓到"})
    return out

