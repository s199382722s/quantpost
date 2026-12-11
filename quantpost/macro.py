"""總經數據：FRED（實際值與歷史）+ 經濟日曆（預期值、前值）。

- FRED：fredgraph.csv 公開下載，免金鑰；結果快取在 SQLite，6 小時內不重抓。
- 經濟日曆：Forex Factory 公開的本週 JSON（含預期值、前值，不含實際值）。
  每次抓到就存進 SQLite，歷史會慢慢累積；實際值在公布後從 FRED 對應序列補上。
"""
from __future__ import annotations

import io
import logging
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from . import db

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
TW = ZoneInfo("Asia/Taipei")
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv"
CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

# ── 指標目錄：key -> (FRED 代碼, 中文名, 轉換, 單位, 格式) ───────────────────
# 轉換：level 原值 / yoy 年增率 / mom 月增率 / diff 月變化 / k 除以 1000
INDICATORS = {
    "cpi_yoy": ("CPIAUCNS", "CPI 年增率", "yoy", "%", "{:.1f}%"),
    "core_cpi_yoy": ("CPILFENS", "核心 CPI 年增率", "yoy", "%", "{:.1f}%"),
    "core_pce_yoy": ("PCEPILFE", "核心 PCE 年增率", "yoy", "%", "{:.1f}%"),
    "nfp": ("PAYEMS", "非農新增就業", "diff", "千人", "{:+,.0f}K"),
    "unrate": ("UNRATE", "失業率", "level", "%", "{:.1f}%"),
    "claims": ("ICSA", "初領失業金人數", "k", "千人", "{:,.0f}K"),
    "fed_funds": ("DFEDTARU", "聯邦基金利率（上限）", "level", "%", "{:.2f}%"),
    "us10y": ("DGS10", "10 年期公債殖利率", "level", "%", "{:.2f}%"),
    "us2y": ("DGS2", "2 年期公債殖利率", "level", "%", "{:.2f}%"),
    "spread_10y2y": ("T10Y2Y", "10Y−2Y 利差", "level", "%", "{:+.2f}%"),
    "retail_mom": ("RSAFS", "零售銷售月增率", "mom", "%", "{:+.1f}%"),
    "gdp": ("A191RL1Q225SBEA", "實質 GDP 季增年率", "level", "%", "{:+.1f}%"),
    "sentiment": ("UMCSENT", "密大消費者信心", "level", "", "{:.1f}"),
}

# 經濟日曆標題 -> 用哪個 FRED 序列算「實際值」：(代碼, 轉換, 頻率, 參考期落後月數, 格式)
ACTUAL_MAP = {
    "CPI m/m": ("CPIAUCSL", "mom", "M", 1, "{:.1f}%"),
    "CPI y/y": ("CPIAUCNS", "yoy", "M", 1, "{:.1f}%"),
    "Core CPI m/m": ("CPILFESL", "mom", "M", 1, "{:.1f}%"),
    "Core CPI y/y": ("CPILFENS", "yoy", "M", 1, "{:.1f}%"),
    "Non-Farm Employment Change": ("PAYEMS", "diff", "M", 1, "{:.0f}K"),
    "Unemployment Rate": ("UNRATE", "level", "M", 1, "{:.1f}%"),
    "Average Hourly Earnings m/m": ("CES0500000003", "mom", "M", 1, "{:.1f}%"),
    "Core PCE Price Index m/m": ("PCEPILFE", "mom", "M", 1, "{:.1f}%"),
    "PPI m/m": ("PPIFIS", "mom", "M", 1, "{:.1f}%"),
    "Retail Sales m/m": ("RSAFS", "mom", "M", 1, "{:.1f}%"),
    "JOLTS Job Openings": ("JTSJOL", "m", "M", 2, "{:.2f}M"),
    "Unemployment Claims": ("ICSA", "k", "W", 0, "{:.0f}K"),
    "Advance GDP q/q": ("A191RL1Q225SBEA", "level", "Q", 0, "{:.1f}%"),
    "Prelim GDP q/q": ("A191RL1Q225SBEA", "level", "Q", 0, "{:.1f}%"),
    "Final GDP q/q": ("A191RL1Q225SBEA", "level", "Q", 0, "{:.1f}%"),
    "Federal Funds Rate": ("DFEDTARU", "level", "D", 0, "{:.2f}%"),
}

TITLE_ZH = {
    "CPI m/m": "CPI 月增率", "CPI y/y": "CPI 年增率", "Core CPI m/m": "核心 CPI 月增率",
    "Core CPI y/y": "核心 CPI 年增率", "Non-Farm Employment Change": "非農新增就業",
    "Unemployment Rate": "失業率", "Average Hourly Earnings m/m": "平均時薪月增率",
    "Core PCE Price Index m/m": "核心 PCE 物價月增率", "PPI m/m": "PPI 月增率", "Core PPI m/m": "核心 PPI 月增率",
    "Retail Sales m/m": "零售銷售月增率", "Core Retail Sales m/m": "核心零售銷售月增率",
    "JOLTS Job Openings": "JOLTS 職缺數", "Unemployment Claims": "初領失業金人數",
    "Advance GDP q/q": "GDP 初值（季增年率）", "Prelim GDP q/q": "GDP 修正值", "Final GDP q/q": "GDP 終值",
    "Federal Funds Rate": "聯準會利率決策", "FOMC Economic Projections": "FOMC 經濟預測（點陣圖）", "FOMC Statement": "FOMC 會後聲明",
    "FOMC Press Conference": "鮑爾／主席記者會", "FOMC Meeting Minutes": "FOMC 會議紀錄",
    "ISM Manufacturing PMI": "ISM 製造業 PMI", "ISM Services PMI": "ISM 服務業 PMI",
    "Prelim UoM Consumer Sentiment": "密大消費者信心初值", "Revised UoM Consumer Sentiment": "密大消費者信心終值",
    "CB Consumer Confidence": "世企研消費者信心", "ADP Non-Farm Employment Change": "ADP 就業人數",
    "Empire State Manufacturing Index": "紐約州製造業指數", "Philly Fed Manufacturing Index": "費城聯準製造業指數",
    "Building Permits": "營建許可", "Housing Starts": "新屋開工", "Existing Home Sales": "成屋銷售",
    "New Home Sales": "新屋銷售", "Pending Home Sales m/m": "成屋待完成銷售", "Durable Goods Orders m/m": "耐久財訂單",
    "Core Durable Goods Orders m/m": "核心耐久財訂單", "Trade Balance": "貿易收支", "Industrial Production m/m": "工業生產",
    "Prelim Nonfarm Productivity q/q": "非農生產力初值", "Revised Nonfarm Productivity q/q": "非農生產力修正值",
    "Revised Unit Labor Costs q/q": "單位勞動成本修正值", "Prelim Unit Labor Costs q/q": "單位勞動成本初值",
    "Crude Oil Inventories": "EIA 原油庫存", "Natural Gas Storage": "天然氣庫存",
    "Federal Budget Balance": "聯邦預算收支", "Consumer Credit m/m": "消費信貸", "NFIB Small Business Index": "NFIB 小企業信心",
    "Final Manufacturing PMI": "製造業 PMI 終值", "Final Services PMI": "服務業 PMI 終值",
    "Flash Manufacturing PMI": "製造業 PMI 初值", "Flash Services PMI": "服務業 PMI 初值",
    "Import Prices m/m": "進口物價", "Employment Cost Index q/q": "就業成本指數", "Personal Spending m/m": "個人支出",
    "Personal Income m/m": "個人所得", "Chicago PMI": "芝加哥 PMI", "Current Account": "經常帳",
}


def zh(title: str) -> str:
    if title in TITLE_ZH:
        return TITLE_ZH[title]
    if title.endswith(" Speaks"):
        return title.replace(" Speaks", " 談話")
    return title


# ── FRED ────────────────────────────────────────────────────────────────

def _fetch_fred(series: str, start: str = "1990-01-01") -> pd.Series:
    # 注意：FRED 會擋偽造的瀏覽器 User-Agent，這裡用 requests 預設值
    r = requests.get(FRED_CSV, params={"id": series, "cosd": start}, timeout=60)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna().set_index("date")["value"]


def fred(series: str, max_age_hours: float = 6) -> pd.Series:
    """讀 FRED 序列（有快取）。抓不到時退回快取，兩者都沒有就丟出錯誤。"""
    with db.connect() as conn:
        row = conn.execute("SELECT fetched FROM macro_fetch WHERE series=?", (series,)).fetchone()
    fresh = row and datetime.fromisoformat(row[0]) > datetime.now() - timedelta(hours=max_age_hours)
    if fresh:  # 舊版只抓 2018 年以後；長期圖需要更早的資料，就重抓一次
        with db.connect() as conn:
            first = conn.execute("SELECT MIN(date) FROM macro_series WHERE series=?", (series,)).fetchone()[0]
        fresh = bool(first) and first < "2001-01-01"
    if not fresh:
        try:
            s = _fetch_fred(series)
            with db.connect() as conn:
                conn.execute("DELETE FROM macro_series WHERE series=?", (series,))
                conn.executemany("INSERT INTO macro_series VALUES (?,?,?)",
                                 [(series, d.strftime("%Y-%m-%d"), float(v)) for d, v in s.items()])
                conn.execute("INSERT OR REPLACE INTO macro_fetch VALUES (?,?)", (series, datetime.now().isoformat()))
            return s
        except Exception as e:  # noqa: BLE001
            log.warning("FRED %s 下載失敗，改用快取：%s", series, e)
    with db.connect() as conn:
        df = pd.read_sql("SELECT date, value FROM macro_series WHERE series=? ORDER BY date", conn, params=(series,))
    if df.empty:
        raise RuntimeError(f"FRED {series} 沒有資料")
    return df.assign(date=pd.to_datetime(df["date"])).set_index("date")["value"]


def transform(s: pd.Series, how: str) -> pd.Series:
    # 月資料先補齊日期（缺的月份為 NaN），年增 / 月增才會以「日期」對齊，
    # 不會因為某個月沒公布（例如 2025 年 10 月政府停擺）而錯位。
    if how in ("yoy", "mom", "diff") and len(s) > 3:
        gap = s.index.to_series().diff().dt.days.median()
        if 27 <= gap <= 32:
            s = s.asfreq("MS")
    if how == "yoy":
        return (s / s.shift(12) - 1) * 100
    if how == "mom":
        return (s / s.shift(1) - 1) * 100
    if how == "diff":
        return s.diff()
    if how == "k":
        return s / 1000
    if how == "m":
        return s / 1000  # JOLTS 原始單位為千人 → 百萬
    return s


def indicator(key: str, months: int = 36) -> dict:
    sid, name, how, unit, fmt = INDICATORS[key]
    s = transform(fred(sid), how).dropna()
    if sid.startswith(("DGS", "T10Y", "DFED")):  # 日資料：取月底值畫圖，避免點太多
        hist = s.resample("ME").last().dropna()
    else:
        hist = s
    hist = hist[hist.index >= hist.index[-1] - pd.DateOffset(months=months)]
    latest, prev = s.iloc[-1], s.iloc[-2]
    # 長期（2000 年起，月資料）與年度表：年增率、水準取全年平均；新增就業取全年合計
    if how == "diff":
        monthly = s.resample("ME").sum(min_count=1)
    elif sid.startswith(("DGS", "T10Y", "DFED")):
        monthly = s.resample("ME").last()
    else:
        monthly = s.resample("ME").mean()
    monthly = monthly.dropna()
    long = monthly[monthly.index >= "2000-01-01"]
    yr = s[s.index >= "2000-01-01"]
    annual = (yr.groupby(yr.index.year).sum() if how == "diff" else
              yr.groupby(yr.index.year).last() if key == "fed_funds" else yr.groupby(yr.index.year).mean())
    s_ago = s[s.index <= s.index[-1] - pd.DateOffset(years=1)]
    return {
        "key": key, "series": sid, "name_zh": name, "unit": unit, "fmt": fmt,
        "latest": {"date": s.index[-1].strftime("%Y-%m-%d"), "value": float(latest)},
        "prev": {"date": s.index[-2].strftime("%Y-%m-%d"), "value": float(prev)},
        "change": float(latest - prev),
        "history": {"dates": [d.strftime("%Y-%m-%d") for d in hist.index], "values": [round(float(v), 3) for v in hist]},
        "long": {"dates": [d.strftime("%Y-%m-%d") for d in long.index], "values": [round(float(v), 3) for v in long]},
        "annual": [[int(y), round(float(v), 2)] for y, v in annual.items()],
        "year_ago": float(s_ago.iloc[-1]) if len(s_ago) else None,
        "avg_since_2000": round(float(yr.mean()), 2) if len(yr) else None,
        "max_since_2000": [yr.idxmax().strftime("%Y-%m-%d"), round(float(yr.max()), 2)] if len(yr) else None,
        "min_since_2000": [yr.idxmin().strftime("%Y-%m-%d"), round(float(yr.min()), 2)] if len(yr) else None,
    }


# ── 經濟日曆 ────────────────────────────────────────────────────────────

def _num(text: str | None) -> float | None:
    """把 '0.3%'、'150K'、'-1.2M'、'<0.50%' 轉成數字（同一單位內比較用）。"""
    if not text:
        return None
    m = re.search(r"-?\d+(\.\d+)?", text.replace(",", ""))
    return float(m.group()) if m else None


def fetch_calendar() -> list[dict]:
    """抓本週日曆、存進資料庫，回傳本週的美國事件。"""
    try:
        r = requests.get(CALENDAR_URL, timeout=30)
        r.raise_for_status()
        rows = [e for e in r.json() if e.get("country") == "USD"]
        with db.connect() as conn:
            for e in rows:
                eid = f"{e['date']}|{e['title']}"
                conn.execute(
                    """INSERT INTO calendar (id, title, date_et, impact, forecast, previous)
                       VALUES (?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET impact=excluded.impact, forecast=excluded.forecast,
                       previous=excluded.previous""",
                    (eid, e["title"], e["date"], e.get("impact", ""), e.get("forecast", ""), e.get("previous", "")))
    except Exception as e:  # noqa: BLE001
        log.warning("經濟日曆下載失敗，改用資料庫：%s", e)
    return load_calendar()


def load_calendar(start: date | None = None, end: date | None = None) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT id, title, date_et, impact, forecast, previous, actual FROM calendar "
                            "ORDER BY date_et").fetchall()
    out = []
    for eid, title, date_et, impact, fc, pv, act in rows:
        dt = datetime.fromisoformat(date_et)
        d_et = dt.astimezone(ET).date()
        if start and d_et < start or end and d_et > end:
            continue
        out.append({"id": eid, "title": title, "title_zh": zh(title), "dt": dt.isoformat(),
                    "date_et": d_et.isoformat(), "tw_time": dt.astimezone(TW).strftime("%m/%d %H:%M"),
                    "weekday_tw": "一二三四五六日"[dt.astimezone(TW).weekday()],
                    "impact": impact, "forecast": fc, "previous": pv, "actual": act or ""})
    return out


def _ref_ok(obs: pd.Timestamp, event_dt: datetime, freq: str, lag: int) -> bool:
    ev = event_dt.astimezone(ET).date()
    if freq == "M":
        y, m = ev.year, ev.month - lag
        while m <= 0:
            y, m = y - 1, m + 12
        return obs.year == y and obs.month == m
    if freq == "Q":
        q = (ev.month - 1) // 3
        y, q = (ev.year, q) if q > 0 else (ev.year - 1, 4)
        return obs.year == y and (obs.month - 1) // 3 + 1 == q
    if freq == "W":  # 週四公布，資料週為前一個週六結束
        return 0 <= (ev - obs.date()).days <= 7
    return True


# ── Nasdaq 經濟日曆：公布後幾分鐘內就有實際值（FRED 通常晚幾小時到一天）──────────────
NASDAQ_ECON = "https://api.nasdaq.com/api/calendar/economicevents?date={}"
NASDAQ_HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
NASDAQ_NAME = {  # 經濟日曆標題 -> Nasdaq 名稱（其他的去掉 m/m、y/y 後直接比對）
    "Federal Funds Rate": "Fed Interest Rate Decision",
    "Non-Farm Employment Change": "Nonfarm Payrolls",
    "Unemployment Claims": "Initial Jobless Claims",
    "Advance GDP q/q": "GDP", "Prelim GDP q/q": "GDP", "Final GDP q/q": "GDP",
    "ISM Services PMI": "ISM Non-Manufacturing PMI",
    "Prelim UoM Consumer Sentiment": "Michigan Consumer Sentiment",
    "Revised UoM Consumer Sentiment": "Michigan Consumer Sentiment",
    "Empire State Manufacturing Index": "NY Empire State Manufacturing Index",
    "Philly Fed Manufacturing Index": "Philadelphia Fed Manufacturing Index",
}
_nq_cache: dict = {}


def _nasdaq_day(d: str) -> list[dict]:
    if d not in _nq_cache:
        try:
            r = requests.get(NASDAQ_ECON.format(d), headers=NASDAQ_HEADERS, timeout=30)
            r.raise_for_status()
            rows = ((r.json().get("data") or {}).get("rows")) or []
            _nq_cache[d] = [x for x in rows if x.get("country") == "United States"]
        except Exception as ex:  # noqa: BLE001
            log.warning("Nasdaq 經濟日曆 %s 失敗：%s", d, ex)
            return []
    return _nq_cache[d]


def _clean(v: str | None) -> str:
    v = (v or "").replace("&nbsp;", "").strip()
    return v


def nasdaq_actual(e: dict) -> str | None:
    """在 Nasdaq 經濟日曆找同一個事件的實際值。比對：名稱＋美東時間，同名多筆（例如 CPI 月增與年增）
    再用預期值、前值區分。Nasdaq 的日期欄位比美東晚一天，所以兩天都查。"""
    dt = datetime.fromisoformat(e["dt"]).astimezone(ET)
    name = NASDAQ_NAME.get(e["title"]) or re.sub(r"\s+(m/m|y/y|q/q)$", "", e["title"]).strip()
    hhmm = dt.strftime("%H:%M")
    for d in (dt.date() + timedelta(days=1), dt.date()):
        rows = [x for x in _nasdaq_day(d.isoformat())
                if x.get("gmt") == hhmm and _clean(x.get("eventName")).lower() == name.lower()]
        if not rows:
            continue
        for key, ff in (("consensus", e.get("forecast")), ("previous", e.get("previous"))):
            if len(rows) > 1 and _num(ff) is not None:
                hit = [x for x in rows if _num(_clean(x.get(key))) == _num(ff)]
                rows = hit or rows
        if len(rows) > 1:  # 仍分不出：月增在前、年增在後
            rows = rows[1:] if e["title"].endswith("y/y") else rows[:1]
        act = _clean(rows[0].get("actual"))
        if act:
            return act
    return None


def fill_actuals(events: list[dict]) -> list[dict]:
    """已公布的事件：用 FRED 對應序列補上實際值（只在參考期吻合時才填，避免填到舊數字）。"""
    now = datetime.now(timezone.utc)
    cache: dict = {}
    for e in events:
        if e["actual"] or e["title"].endswith("Speaks"):
            continue
        dt = datetime.fromisoformat(e["dt"])
        if dt > now:
            continue
        act = nasdaq_actual(e)
        if act:
            e["actual"], e["actual_source"] = act, "Nasdaq"
            with db.connect() as conn:
                conn.execute("UPDATE calendar SET actual=? WHERE id=?", (act, e["id"]))
            continue
        if e["title"] not in ACTUAL_MAP:
            continue
        sid, how, freq, lag, fmt = ACTUAL_MAP[e["title"]]
        try:
            if sid not in cache:
                cache[sid] = fred(sid, max_age_hours=1)
            s = transform(cache[sid], how).dropna()
        except Exception as ex:  # noqa: BLE001
            log.warning("補實際值失敗 %s：%s", e["title"], ex)
            continue
        if freq == "D":  # 利率決策：取公布日之後的第一筆
            after = s[s.index.date > dt.astimezone(ET).date()]
            if after.empty:
                continue
            val = after.iloc[0]
        else:
            obs = s.index[-1]
            if not _ref_ok(obs, dt, freq, lag):
                continue
            val = s.iloc[-1]
        e["actual"] = fmt.format(val)
        e["actual_source"] = "FRED"
        with db.connect() as conn:
            conn.execute("UPDATE calendar SET actual=? WHERE id=?", (e["actual"], e["id"]))
    for e in events:
        a, f = _num(e["actual"]), _num(e["forecast"])
        e["surprise"] = None if a is None or f is None else round(a - f, 3)
        e["released"] = datetime.fromisoformat(e["dt"]) <= now
    return events


def set_actual(event_id: str, actual: str) -> None:
    """手動填入實際值（FRED 尚未更新、或沒有對應序列的事件，例如 ISM、FOMC）。"""
    with db.connect() as conn:
        conn.execute("UPDATE calendar SET actual=? WHERE id=?", (actual.strip(), event_id))


def events_on(us_date: str, impacts: tuple = ("High", "Medium")) -> list[dict]:
    d = date.fromisoformat(us_date)
    evs = [e for e in load_calendar(d, d) if e["impact"] in impacts]
    return fill_actuals(evs)


# ── 市場反應 ────────────────────────────────────────────────────────────

def market_reaction(days: list[str]) -> dict:
    """事件當天（美東日期）標普500、10 年期殖利率、美元指數的變化。"""
    if not days:
        return {}
    import yfinance as yf
    df = yf.download(["^GSPC", "^TNX", "DX-Y.NYB"], period="3mo", auto_adjust=True, progress=False)["Close"]
    df.index = pd.to_datetime(df.index).tz_localize(None)
    out = {}
    for d in days:
        ts = pd.Timestamp(d)
        if ts not in df.index:
            continue
        i = df.index.get_loc(ts)
        if i == 0:
            continue
        cur, prev = df.iloc[i], df.iloc[i - 1]
        out[d] = {"spx_pct": float(cur["^GSPC"] / prev["^GSPC"] - 1) * 100,
                  "us10y_bp": float(cur["^TNX"] - prev["^TNX"]) * 100,
                  "dxy_pct": float(cur["DX-Y.NYB"] / prev["DX-Y.NYB"] - 1) * 100}
    return out


# ── 快照 ────────────────────────────────────────────────────────────────

def build_macro_snapshot() -> dict:
    now_et = datetime.now(ET)
    week = fill_actuals([e for e in fetch_calendar() if e["impact"] in ("High", "Medium")])
    focus = _focus(now_et.date())
    indicators, rates = _indicators()
    week_range = ""
    if week:
        week_range = f"{week[0]['date_et']} ~ {week[-1]['date_et']}"
    return {
        "asof": now_et.date().isoformat(),
        "generated": datetime.now().isoformat(timespec="seconds"),
        "week_range": week_range,
        "week": week,
        "focus": focus,
        "indicators": indicators,
        "rates": rates,
        "recessions": _recessions(),
    }


def refresh_snapshot(snap: dict) -> dict:
    """已產生的總經週報：重新補上公布後的實際值、重選焦點事件；若是本週的報告，也更新 FRED 指標。"""
    now_et = datetime.now(ET)
    if snap.get("week"):
        start, end = date.fromisoformat(snap["week"][0]["date_et"]), date.fromisoformat(snap["week"][-1]["date_et"])
        snap["week"] = fill_actuals([e for e in load_calendar(start, end) if e["impact"] in ("High", "Medium")])
        last = min(now_et.date(), end)
        snap["focus"] = _focus(last)
        if start <= now_et.date() <= end + timedelta(days=3) or "long" not in next(iter(snap.get("indicators", {}).values()), {}):
            snap["indicators"], snap["rates"] = _indicators()
            snap["recessions"] = _recessions()
    snap["refreshed"] = datetime.now().isoformat(timespec="seconds")
    return snap


def _focus(until: date) -> list[dict]:
    # 焦點事件：截至 until 前 7 天內已公布的高影響事件（演講除外）
    since = until - timedelta(days=7)
    recent = fill_actuals([e for e in load_calendar(since, until) if e["impact"] == "High"])
    # 焦點事件：過去 7 天已公布的高影響事件（演講除外）；實際值可能還沒進 FRED，可在儀表板手動補
    focus = [e for e in recent if e["released"] and not e["title"].endswith("Speaks")]
    # FOMC 同一場會議的多個項目（決策、聲明、點陣圖、記者會）只保留「利率決策」一筆
    fomc_days = {e["date_et"] for e in focus if e["title"] == "Federal Funds Rate"}
    focus = [e for e in focus if not (e["date_et"] in fomc_days and e["title"].startswith("FOMC"))]
    reaction = market_reaction(sorted({e["date_et"] for e in focus}))
    for e in focus:
        e["reaction"] = reaction.get(e["date_et"])
    return focus


def _recessions() -> list[list[str]]:
    from .longterm import recessions
    return recessions("2000-01-01")


def _indicators() -> tuple[dict, dict]:
    indicators = {}
    for key in INDICATORS:
        try:
            indicators[key] = indicator(key)
        except Exception as ex:  # noqa: BLE001
            log.warning("指標 %s 失敗：%s", key, ex)
    rates = {}
    for key in ("fed_funds", "us2y", "us10y"):
        if key in indicators:
            h = indicators[key]["history"]
            rates[key] = {"dates": h["dates"][-24:], "values": h["values"][-24:]}
    return indicators, rates
