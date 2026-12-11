"""財報數據。

- 誰、哪天、盤前／盤後、EPS 預期：Nasdaq 財報日曆（免金鑰）。
- EPS 實際值與驚喜幅度：yfinance（調整後 EPS，和市場比較的口徑一致；Nasdaq 的實際值有時是 GAAP，會對不上）。
- 營收、毛利率等財報表、分析師預估：yfinance。
- 財報後股價反應：盤前公布看當天、盤後公布看隔一個交易日，都和前一天收盤比。
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

from . import db
from .config import EARNINGS_MIN_CAP

log = logging.getLogger(__name__)
ET = ZoneInfo("America/New_York")
NASDAQ = "https://api.nasdaq.com/api/calendar/earnings?date={}"
# Nasdaq 的 API 不接受預設的 python-requests UA
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TIMING = {"time-pre-market": "bmo", "time-after-hours": "amc"}
TIMING_ZH = {"bmo": "盤前", "amc": "盤後", "": "未定"}
WEEKDAY_ZH = "一二三四五六日"


# ── 小工具 ───────────────────────────────────────────────────────────

def _money(s) -> float | None:
    """'$3.38' → 3.38、'($0.31)' → -0.31、'$80,450,978,000' → 8.045e10、'N/A' → None"""
    if s is None:
        return None
    s = str(s).strip()
    neg = s.startswith("(") and s.endswith(")")
    s = re.sub(r"[^\d.\-]", "", s)
    if not s or s in {"-", "."}:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


_SUFFIX = re.compile(r",?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.?|Ltd\.?|Limited|plc|PLC|"
                     r"Holdings?|Group|N\.V\.|S\.A\.|SE|AG|L\.P\.|Class [A-C]|Common Stock)$")


def short_name(name: str) -> str:
    name = re.sub(r"\s*\(The\)\s*$", "", (name or "").strip())
    for _ in range(3):
        new = _SUFFIX.sub("", name).strip().rstrip(",")
        if new == name:
            break
        name = new
    return name if len(name) <= 24 else name[:23].rstrip() + "…"


def fmt_cap(v: float | None) -> str:
    if not v:
        return "—"
    return f"{v / 1e12:.2f}T" if v >= 1e12 else f"{v / 1e9:,.0f}B"


def fmt_money(v: float | None) -> str:
    if v is None:
        return "—"
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:,.2f}B"
    if a >= 1e6:
        return f"{v / 1e6:,.0f}M"
    return f"{v:,.2f}"


def fmt_eps(v: float | None) -> str:
    return "—" if v is None else (f"-${abs(v):.2f}" if v < 0 else f"${v:.2f}")


def _wd(d: date) -> str:
    return f"{WEEKDAY_ZH[d.weekday()]} {d.month}/{d.day}"


def last_session() -> pd.Timestamp:
    """最近一個「已收盤」的交易日（盤中執行時不算今天）。"""
    for attempt in range(3):
        h = yf.download("^GSPC", period="1mo", interval="1d", auto_adjust=True, progress=False)
        if not h.empty:
            break
        time.sleep(3 * (attempt + 1))
    else:
        raise RuntimeError("無法取得交易日資料")
    idx = pd.to_datetime(h.index).tz_localize(None)
    asof = idx[-1]
    now = datetime.now(ET)
    if asof.date() == now.date() and (now.hour, now.minute) < (16, 15):
        asof = idx[-2]
    return asof.normalize()


# ── Nasdaq 財報日曆 ──────────────────────────────────────────────────

def nasdaq_day(d: date) -> list[dict]:
    """某一天（美東）公布財報的公司。結果存進資料庫：6 小時內不重抓；三天前的日子抓過就不再抓。"""
    key = d.isoformat()
    with db.connect() as conn:
        row = conn.execute("SELECT fetched, rows FROM earn_day WHERE date=?", (key,)).fetchone()
    if row:
        fetched = datetime.fromisoformat(row[0])
        settled = d < date.today() - timedelta(days=3) and fetched.date() > d + timedelta(days=1)
        if settled or datetime.now() - fetched < timedelta(hours=6):
            return json.loads(row[1])
    try:
        r = requests.get(NASDAQ.format(key), headers=HDR, timeout=20)
        r.raise_for_status()
        raw = ((r.json().get("data") or {}).get("rows")) or []
    except Exception as e:  # noqa: BLE001
        log.warning("Nasdaq 財報日曆 %s 取得失敗：%s", key, e)
        return json.loads(row[1]) if row else []
    out = []
    for x in raw:
        out.append({
            "symbol": (x.get("symbol") or "").strip().upper(),
            "name": short_name(x.get("name", "")),
            "cap": _money(x.get("marketCap")),
            "timing": TIMING.get(x.get("time", ""), ""),
            "fq": x.get("fiscalQuarterEnding", ""),
            "eps_est": _money(x.get("epsForecast")),
            "n_est": int(_money(x.get("noOfEsts")) or 0),
            "last_year_eps": _money(x.get("lastYearEPS")),
            "date": key,
        })
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO earn_day VALUES (?,?,?)",
                     (key, datetime.now().isoformat(timespec="seconds"), json.dumps(out, ensure_ascii=False)))
    return out


def calendar_rows(start: date, end: date, min_cap: float = EARNINGS_MIN_CAP) -> list[dict]:
    rows = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            rows += [dict(r, name=short_name(r["name"]), weekday_tw=_wd(d), timing_zh=TIMING_ZH[r["timing"]])
                     for r in nasdaq_day(d) if (r["cap"] or 0) >= min_cap and r["symbol"]]
        d += timedelta(days=1)
    # 同一家公司多個股票類別（例如 HEI、HEI.A）只留一個
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: ("." in r["symbol"] or "-" in r["symbol"], -(r["cap"] or 0))):
        k = (r["name"], r["date"])
        if k not in seen:
            seen.add(k)
            out.append(r)
    return sorted(out, key=lambda r: (r["date"], -(r["cap"] or 0)))


# ── yfinance：EPS 歷史、財報表、預估 ─────────────────────────────────

def eps_history(t: yf.Ticker, limit: int = 16) -> pd.DataFrame:
    """index = 公布時間（美東），欄位 est / act / surprise（%）；未來一季 act 為 NaN。"""
    for attempt in range(2):
        try:
            df = t.get_earnings_dates(limit=limit)
            break
        except Exception as e:  # noqa: BLE001
            if attempt:
                log.warning("%s 財報日期取得失敗：%s", t.ticker, e)
                return pd.DataFrame(columns=["est", "act", "surprise"])
            time.sleep(2)
    if df is None or df.empty:
        return pd.DataFrame(columns=["est", "act", "surprise"])
    df = df.rename(columns={"EPS Estimate": "est", "Reported EPS": "act", "Surprise(%)": "surprise"})
    df = df[["est", "act", "surprise"]].sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return df


def _timing_from_ts(ts: pd.Timestamp) -> str:
    return "amc" if ts.hour >= 12 else "bmo"


def reaction(close: pd.Series, d: date, timing: str, asof: pd.Timestamp) -> tuple[str | None, float | None]:
    """財報後第一個交易日的漲跌幅（%）。還沒交易就回傳 (None, None)。"""
    s = close.dropna()
    idx = s.index
    day = pd.Timestamp(d)
    cand = idx[idx > day] if timing == "amc" else idx[idx >= day]
    if not len(cand) or cand[0] > asof:
        return None, None
    i = idx.get_loc(cand[0])
    if i == 0:
        return None, None
    return cand[0].strftime("%Y-%m-%d"), round(float(s.iloc[i] / s.iloc[i - 1] - 1) * 100, 2)


def _surprise(act, est) -> float | None:
    if act is None or est is None or pd.isna(act) or pd.isna(est) or abs(est) < 1e-9:
        return None
    return round((act - est) / abs(est) * 100, 2)


def _f(v) -> float | None:
    return None if v is None or pd.isna(v) else float(v)


def quarters(t: yf.Ticker) -> list[dict]:
    """最近幾季的營收、毛利、營業利益、淨利（yfinance 通常給 5–6 季）。"""
    try:
        q = t.quarterly_income_stmt
    except Exception as e:  # noqa: BLE001
        log.warning("%s 財報表取得失敗：%s", t.ticker, e)
        return []
    if q is None or q.empty:
        return []

    def row(*names):
        for n in names:
            if n in q.index:
                return q.loc[n]
        return None

    rev = row("Total Revenue", "Operating Revenue")
    if rev is None:
        return []
    gp, op, ni = row("Gross Profit"), row("Operating Income"), row("Net Income")
    eps = row("Diluted EPS")
    out = []
    for col in sorted(q.columns):
        r = _f(rev.get(col))
        if not r:
            continue
        item = {"q": pd.Timestamp(col).strftime("%Y-%m-%d"), "revenue": r}
        for k, ser in (("gross", gp), ("op", op), ("net", ni), ("eps_gaap", eps)):
            item[k] = _f(ser.get(col)) if ser is not None else None
        for k, m in (("gross", "gross_margin"), ("op", "op_margin"), ("net", "net_margin")):
            item[m] = round(item[k] / r * 100, 1) if item.get(k) is not None else None
        out.append(item)
    # 同比：找一年前（相差 330–400 天）的那一季
    for it in out:
        d0 = pd.Timestamp(it["q"])
        prev = [o for o in out if 330 <= (d0 - pd.Timestamp(o["q"])).days <= 400]
        it["rev_yoy"] = round((it["revenue"] / prev[0]["revenue"] - 1) * 100, 1) if prev else None
    return out


def estimates(t: yf.Ticker) -> list[dict]:
    """分析師預估：本季、下季、今年、明年的 EPS 與營收。"""
    names = {"0q": "本季", "+1q": "下季", "0y": "本會計年度", "+1y": "下會計年度"}
    try:
        e, r = t.earnings_estimate, t.revenue_estimate
    except Exception as ex:  # noqa: BLE001
        log.warning("%s 預估取得失敗：%s", t.ticker, ex)
        return []
    out = []
    for k, zh in names.items():
        if e is None or k not in e.index:
            continue
        er = e.loc[k]
        rr = r.loc[k] if r is not None and k in r.index else {}
        out.append({
            "period": k, "label": zh,
            "eps_avg": _f(er.get("avg")), "eps_low": _f(er.get("low")), "eps_high": _f(er.get("high")),
            "eps_year_ago": _f(er.get("yearAgoEps")), "eps_growth": _pct(er.get("growth")),
            "n": int(_f(er.get("numberOfAnalysts")) or 0),
            "rev_avg": _f(rr.get("avg")) if len(rr) else None,
            "rev_growth": _pct(rr.get("growth")) if len(rr) else None,
        })
    return out


def _pct(v) -> float | None:
    v = _f(v)
    return None if v is None else round(v * 100, 1)


# ── 財報週報 ─────────────────────────────────────────────────────────

def _save(rows: list[dict]) -> None:
    with db.connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO earnings VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [(r["symbol"], r["date"], r["timing"], r["name"], r["cap"], r["fq"], r["eps_est"], r["eps_act"],
              r["surprise"], r["react_date"], r["reaction"]) for r in rows])


def build_earnings_snapshot(min_cap: float = EARNINGS_MIN_CAP, max_results: int = 16,
                            max_upcoming: int = 20) -> dict:
    asof = last_session()
    a = asof.date()
    today_et = datetime.now(ET).date()

    # 過去 7 天公布的（含今天盤前已公布的）
    past = [r for r in calendar_rows(a - timedelta(days=6), max(a, today_et), min_cap)
            if date.fromisoformat(r["date"]) < today_et or r["timing"] == "bmo"
            or (date.fromisoformat(r["date"]) == today_et and datetime.now(ET).hour >= 17)]
    past.sort(key=lambda r: -(r["cap"] or 0))
    past = past[:max_results]

    results = []
    if past:
        from .market import _download
        close, _ = _download([r["symbol"] for r in past] + ["^GSPC"], period="1mo")
        for r in past:
            t = yf.Ticker(r["symbol"])
            hist = eps_history(t, limit=6)
            d = date.fromisoformat(r["date"])
            m = hist[[abs((ix.date() - d).days) <= 3 for ix in hist.index]] if len(hist) else hist
            est = act = None
            timing = r["timing"]
            if len(m):
                row = m.iloc[-1]
                est, act = _f(row["est"]), _f(row["act"])
                timing = timing or _timing_from_ts(m.index[-1])
            if est is None:
                est = r["eps_est"]
            if act is None:  # 還沒公布、或資料源還沒更新
                continue
            rd, rx = reaction(close[r["symbol"]], d, timing or "amc", asof) if r["symbol"] in close else (None, None)
            results.append({**r, "timing": timing, "timing_zh": TIMING_ZH[timing], "eps_est": est, "eps_act": act,
                            "surprise": _surprise(act, est), "react_date": rd, "reaction": rx})
        _save(results)

    # 接下來 7 天
    upcoming = calendar_rows(max(a, today_et) + timedelta(days=0 if today_et > a else 1),
                             a + timedelta(days=8), min_cap)
    done = {(r["symbol"], r["date"]) for r in results}
    upcoming = [r for r in upcoming if (r["symbol"], r["date"]) not in done
                and not (r["date"] == today_et.isoformat() and r["timing"] == "bmo" and today_et > a)]
    upcoming.sort(key=lambda r: (r["date"], {"bmo": 0, "amc": 1}.get(r["timing"], 2), -(r["cap"] or 0)))
    if len(upcoming) > max_upcoming:  # 太多時保留市值最大的，再依日期排
        keep = {id(r) for r in sorted(upcoming, key=lambda r: -(r["cap"] or 0))[:max_upcoming]}
        upcoming = [r for r in upcoming if id(r) in keep]

    sc = [r for r in results if r["surprise"] is not None]
    rx = [r["reaction"] for r in results if r["reaction"] is not None]
    scorecard = {
        "n": len(results),
        "beats": sum(1 for r in sc if r["surprise"] > 0),
        "misses": sum(1 for r in sc if r["surprise"] < 0),
        "inline": sum(1 for r in sc if r["surprise"] == 0),
        "median_surprise": round(float(pd.Series([r["surprise"] for r in sc]).median()), 2) if sc else None,
        "avg_reaction": round(sum(rx) / len(rx), 2) if rx else None,
        "up": sum(1 for v in rx if v > 0), "down": sum(1 for v in rx if v < 0),
    }
    scorecard["beat_rate"] = round(scorecard["beats"] / len(sc) * 100) if sc else None

    first_up = upcoming[0]["date"] if upcoming else None
    last_up = upcoming[-1]["date"] if upcoming else None
    return {
        "asof": asof.strftime("%Y-%m-%d"),
        "generated": datetime.now().isoformat(timespec="seconds"),
        "min_cap": min_cap,
        "past_range": f"{(a - timedelta(days=6)).strftime('%m/%d')}–{a.strftime('%m/%d')}",
        "upcoming_range": f"{first_up[5:].replace('-', '/')}–{last_up[5:].replace('-', '/')}" if upcoming else "",
        "results": sorted(results, key=lambda r: -(r["cap"] or 0)),
        "reactions": [r for r in results if r["reaction"] is not None and r["surprise"] is not None]
        if sum(1 for r in results if r["reaction"] is not None and r["surprise"] is not None) >= 3 else [],
        "upcoming": upcoming,
        "scorecard": scorecard,
    }


def next_session_reports(asof: str, min_cap: float = EARNINGS_MIN_CAP) -> list[dict]:
    """盤後日報用：下一個交易日（盤前＋盤後）的重要財報。"""
    d = date.fromisoformat(asof) + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    rows = calendar_rows(d, d, min_cap)
    rows.sort(key=lambda r: ({"bmo": 0, "amc": 1}.get(r["timing"], 2), -(r["cap"] or 0)))
    return rows[:12]


# ── 個股財報 ─────────────────────────────────────────────────────────

def build_company_snapshot(symbol: str) -> dict:
    symbol = symbol.strip().upper()
    t = yf.Ticker(symbol)
    try:
        info = t.info or {}
    except Exception as e:  # noqa: BLE001
        log.warning("%s 基本資料取得失敗：%s", symbol, e)
        info = {}
    px = t.history(period="4y", interval="1d", auto_adjust=True)
    if px.empty:
        raise RuntimeError(f"找不到 {symbol} 的股價資料，請確認代號")
    close = px["Close"]
    close.index = pd.to_datetime(close.index).tz_localize(None).normalize()
    asof = last_session()
    close = close[close.index <= asof]

    hist = eps_history(t, limit=16)
    reports, upcoming = [], None
    for ts, row in hist.iterrows():
        d = ts.date()
        timing = _timing_from_ts(ts)
        if pd.isna(row["act"]):
            if d >= asof.date() and upcoming is None:
                upcoming = {"date": d.isoformat(), "weekday_tw": _wd(d), "timing": timing,
                            "timing_zh": TIMING_ZH[timing], "eps_est": _f(row["est"])}
            continue
        rd, rx = reaction(close, d, timing, asof)
        reports.append({"date": d.isoformat(), "timing": timing, "timing_zh": TIMING_ZH[timing],
                        "eps_est": _f(row["est"]), "eps_act": _f(row["act"]),
                        "surprise": _surprise(_f(row["act"]), _f(row["est"])), "react_date": rd, "reaction": rx})
    reports = reports[-12:]
    if upcoming is None:  # 下一次財報日有時只在 calendar 裡
        try:
            cal = t.calendar or {}
            nd = (cal.get("Earnings Date") or [None])[0]
            if nd and (not reports or nd > date.fromisoformat(reports[-1]["date"]) + timedelta(days=20)):
                upcoming = {"date": nd.isoformat(), "weekday_tw": _wd(nd), "timing": "", "timing_zh": "未定",
                            "eps_est": _f(cal.get("Earnings Average"))}
        except Exception:  # noqa: BLE001
            pass

    streak = 0
    for r in reversed(reports):
        if r["surprise"] is not None and r["surprise"] > 0:
            streak += 1
        else:
            break
    rx = [r["reaction"] for r in reports if r["reaction"] is not None]
    latest = reports[-1] if reports else None
    last = float(close.iloc[-1])
    prev = float(close.iloc[-2]) if len(close) > 1 else last
    snap = {
        "asof": asof.strftime("%Y-%m-%d"),
        "generated": datetime.now().isoformat(timespec="seconds"),
        "symbol": symbol,
        "name": short_name(info.get("shortName") or info.get("longName") or symbol),
        "sector": info.get("sector", ""), "industry": info.get("industry", ""),
        "cap": _f(info.get("marketCap")),
        "price": round(last, 2), "pct": round((last / prev - 1) * 100, 2),
        "ytd": _ytd(close),
        "pe_fwd": _f(info.get("forwardPE")), "pe_ttm": _f(info.get("trailingPE")),
        "eps": reports,
        "latest": latest,
        "upcoming": upcoming,
        "quarters": quarters(t),
        "estimates": estimates(t),
        "stats": {
            "beats": sum(1 for r in reports if (r["surprise"] or 0) > 0), "n": len(reports), "streak": streak,
            "avg_abs_move": round(sum(abs(v) for v in rx) / len(rx), 2) if rx else None,
            "up": sum(1 for v in rx if v > 0), "down": sum(1 for v in rx if v < 0),
        },
    }
    try:
        from . import stock
        stock.enrich(snap, t, info, close)
    except Exception as e:  # noqa: BLE001
        log.warning("%s 個股分析計算失敗：%s", symbol, e)
    return snap


def _ytd(close: pd.Series) -> float | None:
    s = close[close.index.year == close.index[-1].year]
    prior = close[close.index.year < close.index[-1].year]
    if prior.empty or s.empty:
        return None
    return round(float(s.iloc[-1] / prior.iloc[-1] - 1) * 100, 2)


def company_news(symbol: str, limit: int = 15) -> list[dict]:
    """個股新聞（Yahoo Finance），格式和 news.fetch_headlines 相同。"""
    try:
        items = yf.Ticker(symbol).news or []
    except Exception as e:  # noqa: BLE001
        log.warning("%s 新聞取得失敗：%s", symbol, e)
        return []
    out = []
    for it in items[:limit]:
        c = it.get("content", it)
        out.append({"source": (c.get("provider") or {}).get("displayName", "Yahoo Finance"),
                    "title": c.get("title", ""), "summary": c.get("summary") or c.get("description") or "",
                    "published": c.get("pubDate", ""),
                    "link": ((c.get("canonicalUrl") or {}).get("url", ""))})
    return [n for n in out if n["title"]]
