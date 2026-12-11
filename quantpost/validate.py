"""資料驗證：每種報告在發布前檢查數字是否齊全、合理、彼此一致。

每條規則回傳 {'level': 'ok'|'warn'|'error', 'area': 區塊, 'msg': 說明}。
- error：數字很可能錯了（加總對不上、超出合理範圍、資料停在舊日期），發布前要處理
- warn：可能有問題或資料不完整，建議看一下
- ok：檢查通過（只在報告頁的「資料驗證」裡列出，貼文檢查只顯示 warn / error）
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta

from .config import base_kind


class _C:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, level, area, msg):
        self.items.append({"level": level, "area": area, "msg": msg})

    def ok(self, area, msg):
        self.add("ok", area, msg)

    def warn(self, area, msg):
        self.add("warn", area, msg)

    def err(self, area, msg):
        self.add("error", area, msg)

    def check(self, cond, area, ok_msg, bad_msg, level="error"):
        if cond:
            self.ok(area, ok_msg)
        else:
            self.add(level, area, bad_msg)
        return cond


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def _pct_ok(rows, key="pct", lim=25):
    """漲跌幅都要是數字且在 ±lim% 內（單日指數 / ETF 很少超過）。"""
    bad = [r.get("name_zh") or r.get("ticker") or r.get("symbol") for r in rows
           if not _num(r.get(key)) or abs(r[key]) > lim]
    return bad


def _close_ok(r):
    """收盤 − 前收 = 漲跌，漲跌 ÷ 前收 = 漲跌幅（容許四捨五入）。"""
    if not all(_num(r.get(k)) for k in ("close", "prev", "chg", "pct")) or not r["prev"]:
        return True
    return abs((r["close"] - r["prev"]) - r["chg"]) <= max(0.011, abs(r["chg"]) * 0.002) and \
        abs((r["close"] / r["prev"] - 1) * 100 - r["pct"]) <= 0.02


# ── 盤後 ───────────────────────────────────────────────────

def _daily(s: dict, c: _C):
    asof = _d(s["asof"])
    c.check(asof.weekday() < 5, "日期", f"資料日 {s['asof']} 為交易日", f"資料日 {s['asof']} 是週末", "error")
    idx = s.get("indices") or []
    c.check(len(idx) == 4, "四大指數", "四大指數齊全", f"四大指數只有 {len(idx)} 個")
    bad = _pct_ok(idx, lim=12)
    c.check(not bad, "四大指數", "漲跌幅在合理範圍", f"漲跌幅缺漏或異常：{'、'.join(map(str, bad))}")
    inc = [r["name_zh"] for r in idx if not _close_ok(r)]
    c.check(not inc, "四大指數", "收盤、漲跌點數與漲跌幅三者一致", f"收盤／漲跌／漲跌幅算不攏：{'、'.join(inc)}")
    sec = s.get("sectors") or []
    c.check(len(sec) == 11, "類股", "11 大類股齊全", f"類股只有 {len(sec)} 個（應為 11）", "warn")
    bad = _pct_ok(sec, lim=15)
    c.check(not bad, "類股", "類股漲跌幅在合理範圍", f"類股漲跌幅缺漏或異常：{'、'.join(map(str, bad))}")
    if sec and idx:  # 類股平均與標普500 方向應大致一致（市值加權不同，只抓明顯矛盾）
        spx = next((r["pct"] for r in idx if r["ticker"] == "^GSPC"), None)
        avg = sum(r["pct"] for r in sec) / len(sec)
        if _num(spx) and abs(spx) > 1 and spx * avg < 0 and abs(avg) > 0.5:
            c.warn("類股", f"標普500 {spx:+.2f}%，但類股平均 {avg:+.2f}%，方向相反，請確認資料日期")
    m7 = s.get("mag7") or []
    c.check(len(m7) == 7, "七巨頭", "七巨頭齊全", f"七巨頭只有 {len(m7)} 檔", "warn")
    bad = _pct_ok(m7, lim=40)
    c.check(not bad, "七巨頭", "七巨頭漲跌幅在合理範圍", f"漲跌幅缺漏或異常：{'、'.join(map(str, bad))}")
    tr = s.get("index_trend") or {}
    if tr:
        n = len(tr.get("dates", []))
        lens = {k: len(v) for k, v in tr.get("series", {}).items()}
        c.check(all(v == n for v in lens.values()), "近一個月走勢", f"走勢 {n} 個交易日、各指數長度一致",
                f"走勢資料長度不一致：日期 {n}，{lens}")
        if tr.get("dates"):
            last = tr["dates"][-1]  # 可能是 "12/10" 或 "2026-12-10"
            want = (s["asof"], f"{asof.month:02d}/{asof.day:02d}", f"{asof.month}/{asof.day}")
            c.check(last in want or last.endswith(s["asof"][5:].replace("-", "/")), "近一個月走勢",
                    "走勢最後一天與資料日相符", f"走勢最後一天 {last}，與資料日 {s['asof']} 不符")
    b = s.get("breadth")
    if b:
        from .market import validate_breadth
        for x in validate_breadth(b, s["asof"]):
            c.add(x["level"], "市場廣度", x["msg"])
        for side in ("top_gainers", "top_losers"):
            rows = b.get(side) or []
            bad = [r["ticker"] for r in rows if not _num(r.get("pct")) or abs(r["pct"]) > 80]
            if bad:
                c.err("漲跌幅排行", f"個股漲跌幅異常（超過 ±80%）：{'、'.join(bad)}，可能是分割或報價錯誤")
        g, lo = b.get("top_gainers") or [], b.get("top_losers") or []
        if g and lo and g[-1]["pct"] < lo[0]["pct"]:
            c.err("漲跌幅排行", "前五強的漲幅小於前五弱，排序有誤")
    for r in s.get("cross_asset") or []:
        if not _num(r.get("close")) or r["close"] <= 0:
            c.err("跨資產", f"{r.get('name_zh')} 沒有有效報價")
    for e in s.get("macro_today") or []:
        if e.get("released") and not e.get("actual"):
            c.warn("今日總經數據", f"{e.get('title_zh') or e['title']} 已公布但還沒有實際值")


# ── 總經 ───────────────────────────────────────────────────

# 合理範圍與「多久沒更新算過期」（天；月資料的日期是參考月份的第一天，GDP 是季度第一天）
_MACRO_RULES = {
    "cpi_yoy": (-3, 15, 75), "core_cpi_yoy": (-2, 12, 75), "core_pce_yoy": (-2, 12, 100),
    "nfp": (-25000, 6000, 75), "unrate": (1, 25, 75), "claims": (100, 7000, 21),
    "fed_funds": (0, 20, 14), "us10y": (0, 15, 7), "us2y": (0, 15, 7), "spread_10y2y": (-4, 5, 7),
    "retail_mom": (-25, 25, 75), "gdp": (-40, 40, 220), "sentiment": (30, 120, 75),
}


def _macro(s: dict, c: _C):
    ind = s.get("indicators") or {}
    miss = [k for k in _MACRO_RULES if k not in ind]
    c.check(not miss, "指標", f"{len(ind)} 項指標齊全", f"缺少指標：{'、'.join(miss)}", "warn")
    ref = _d(s.get("refreshed") or s.get("generated") or s["asof"])
    for k, (lo, hi, stale) in _MACRO_RULES.items():
        it = ind.get(k)
        if not it:
            continue
        v, name = it["latest"]["value"], it["name_zh"]
        if not _num(v) or not lo <= v <= hi:
            c.err("指標", f"{name} {v} 超出合理範圍（{lo}～{hi}）")
        age = (ref - _d(it["latest"]["date"])).days
        if age > stale:
            c.warn("指標", f"{name} 最新資料是 {it['latest']['date']}（{age} 天前），可能還沒更新")
        if it["latest"]["date"] <= it["prev"]["date"]:
            c.err("指標", f"{name} 的最新值日期沒有晚於前值")
    if all(k in ind for k in ("us10y", "us2y", "spread_10y2y")):
        calc = ind["us10y"]["latest"]["value"] - ind["us2y"]["latest"]["value"]
        got = ind["spread_10y2y"]["latest"]["value"]
        c.check(abs(calc - got) <= 0.06, "利率", f"10Y−2Y 利差 {got:+.2f}% 與兩者相減一致",
                f"10Y−2Y 利差 {got:+.2f}%，但 10 年 − 2 年 = {calc:+.2f}%", "warn")
    if not any(c_["area"] == "指標" and c_["level"] != "ok" for c_ in c.items):
        c.ok("指標", "各指標都在合理範圍、日期正常")
    week = s.get("week") or []
    c.check(bool(week), "經濟日曆", f"本週事件 {len(week)} 項", "本週經濟日曆是空的", "warn")
    ids = [e["id"] for e in week]
    c.check(len(ids) == len(set(ids)), "經濟日曆", "沒有重複事件", "經濟日曆有重複的事件")
    no_act = [e.get("title_zh") or e["title"] for e in week
              if e.get("released") and not e.get("actual") and not e["title"].endswith("Speaks")
              and not e["title"].startswith("FOMC") and e.get("forecast")]
    if no_act:
        c.warn("經濟日曆", f"已公布但缺實際值：{'、'.join(no_act[:6])}（可在工作台手動補）")
    for e in s.get("focus") or []:
        r = e.get("reaction") or {}
        for k, v in r.items():
            if _num(v) and k.endswith("pct") and abs(v) > 10:
                c.err("焦點事件", f"{e.get('title_zh')} 的市場反應 {k} {v:+.2f}% 異常")


# ── 財報週報 ────────────────────────────────────────────────

def _surprise_ok(r) -> bool:
    if not (_num(r.get("eps_act")) and _num(r.get("eps_est")) and _num(r.get("surprise"))) or r["eps_est"] == 0:
        return True
    calc = (r["eps_act"] - r["eps_est"]) / abs(r["eps_est"]) * 100
    return abs(calc - r["surprise"]) <= 0.6


def _earnings(s: dict, c: _C):
    res = s.get("results") or []
    c.check(bool(res), "財報成績單", f"本週已公布 {len(res)} 家", "本週沒有已公布的財報", "warn")
    no = [r["symbol"] for r in res if not _num(r.get("eps_act"))]
    c.check(not no, "財報成績單", "每家都有實際 EPS", f"缺實際 EPS：{'、'.join(no)}")
    bad = [r["symbol"] for r in res if not _surprise_ok(r)]
    c.check(not bad, "財報成績單", "驚喜幅度＝(實際−預期)÷|預期|，逐筆重算一致", f"驚喜幅度重算不一致：{'、'.join(bad)}")
    wild = [f"{r['symbol']} {r['surprise']:+.0f}%" for r in res if _num(r.get("surprise")) and abs(r["surprise"]) > 300]
    if wild:
        c.warn("財報成績單", f"驚喜幅度極端（多半是預期接近 0）：{'、'.join(wild)}")
    sc = s.get("scorecard") or {}
    if sc and res:
        n = sum(1 for r in res if _num(r.get("surprise")))
        c.check(sc.get("n") in (n, len(res)), "統計", f"統計家數 {sc.get('n')} 與成績單一致",
                f"統計家數 {sc.get('n')}，成績單有 {len(res)} 家")
        tot = sc.get("beats", 0) + sc.get("misses", 0) + sc.get("inline", 0)
        c.check(tot == sc.get("n"), "統計", "優於＋低於＋符合預期＝總家數", f"優於＋低於＋符合 = {tot}，總家數 {sc.get('n')}")
    for r in s.get("reactions") or []:
        rx = r.get("reaction")
        if _num(rx) and abs(rx) > 60:
            c.err("股價反應", f"{r['symbol']} 財報後反應 {rx:+.1f}% 異常")
    up = s.get("upcoming") or []
    past = [u["symbol"] for u in up if u.get("date") and u["date"] < s["asof"]]
    if past:
        c.warn("財報行事曆", f"行事曆中有已過日期的公司：{'、'.join(past)}")


# ── 個股 ───────────────────────────────────────────────────

def _company(s: dict, c: _C):
    px, sym = s.get("price"), s.get("symbol", "")
    c.check(_num(px) and px > 0, "股價", f"收盤 ${px}", f"{sym} 沒有有效股價")
    te = s.get("tech") or {}
    if te and _num(px):
        c.check(abs(te.get("last", px) - px) / px < 0.005, "技術面", "技術面使用的收盤價與報價一致",
                f"技術面收盤 {te.get('last')} 與報價 {px} 不同")
        if _num(te.get("ma200")) and _num(te.get("vs200")):
            calc = (px / te["ma200"] - 1) * 100
            c.check(abs(calc - te["vs200"]) < 0.3, "技術面", "距 200 日線重算一致",
                    f"距 200 日線 {te['vs200']:+.1f}%，重算 {calc:+.1f}%")
        if _num(te.get("hi52")) and _num(te.get("lo52")):
            c.check(te["lo52"] <= px * 1.001 and px <= te["hi52"] * 1.001, "技術面", "現價在 52 週高低區間內",
                    f"現價 {px} 不在 52 週區間 {te['lo52']}–{te['hi52']} 內")
        if _num(te.get("rsi")) and not 0 <= te["rsi"] <= 100:
            c.err("技術面", f"RSI {te['rsi']} 超出 0–100")
    eps = s.get("eps") or []
    bad = [r["date"] for r in eps if not _surprise_ok(r)]
    c.check(not bad, "EPS", "每季 EPS 驚喜幅度重算一致", f"EPS 驚喜幅度重算不一致：{'、'.join(bad)}")
    dates = [r["date"] for r in eps]
    c.check(dates == sorted(set(dates)), "EPS", "EPS 紀錄依日期排列、沒有重複", "EPS 紀錄日期重複或順序錯亂")
    st = s.get("stats") or {}
    if st and eps:
        beats = sum(1 for r in eps if _num(r.get("surprise")) and r["surprise"] > 0)
        c.check(st.get("beats") == beats, "EPS", f"優於預期次數 {beats} 與紀錄一致",
                f"統計說優於預期 {st.get('beats')} 次，逐筆數是 {beats} 次")
    qs = s.get("quarters") or []
    for q in qs:
        for k in ("gross_margin", "op_margin", "net_margin"):
            v = q.get(k)
            if _num(v) and not -200 <= v <= 100:
                c.err("季營收", f"{q['q'][:7]} {k} {v:.1f}% 超出合理範圍")
        if _num(q.get("gross")) and _num(q.get("revenue")) and q["revenue"] and _num(q.get("gross_margin")):
            if abs(q["gross"] / q["revenue"] * 100 - q["gross_margin"]) > 0.3:
                c.err("季營收", f"{q['q'][:7]} 毛利率與毛利÷營收不一致")
    an = s.get("analyst") or {}
    if an.get("mean") and an.get("low") and an.get("high"):
        c.check(an["low"] <= an["mean"] <= an["high"], "分析師", "目標價：最低 ≤ 平均 ≤ 最高",
                f"目標價順序不合理：低 {an['low']}、平均 {an['mean']}、高 {an['high']}")
        if _num(px):
            calc = (an["mean"] / px - 1) * 100
            c.check(abs(calc - an.get("upside", calc)) < 0.5, "分析師", "目標價空間重算一致",
                    f"目標價空間 {an.get('upside')}%，重算 {calc:.1f}%")
    for d in an.get("dist") or []:
        if _num(d.get("bull")) and not 0 <= d["bull"] <= 100:
            c.err("分析師", f"看多比例 {d['bull']}% 超出 0–100")
    va = s.get("valuation") or {}
    ph = va.get("pe_hist")
    if ph:
        c.check(ph["lo"] <= ph["cur"] <= ph["hi"], "估值", "目前本益比在歷史區間內",
                f"目前本益比 {ph['cur']} 不在歷史區間 {ph['lo']}–{ph['hi']} 內")
    lt = s.get("lt") or {}
    if lt.get("price_last") and _num(px):
        diff = abs(lt["price_last"][1] - px) / px
        c.check(diff < 0.01, "長期資料", "長期股價最後一筆與報價一致（分割調整正確）",
                f"長期股價最後一筆 {lt['price_last'][1]} 與報價 {px} 相差 {diff * 100:.1f}%，分割調整可能有誤")
    fin = lt.get("fin") or {}
    ys = fin.get("years") or []
    if ys:
        neg = [y["fy"] for y in ys if not _num(y.get("revenue")) or y["revenue"] <= 0]
        c.check(not neg, "長期財報", f"{ys[0]['fy']}–{ys[-1]['fy']} 每年營收皆為正數", f"營收缺漏或為負：{'、'.join(neg)}")
        fys = [int(y["fy"][2:]) for y in ys]
        gaps = [f"FY{a}→FY{b}" for a, b in zip(fys, fys[1:]) if b - a != 1]
        if gaps:
            c.warn("長期財報", f"年度不連續：{'、'.join(gaps)}（SEC 資料缺年）")
        odd = [y["fy"] for y in ys if _num(y.get("net_margin")) and not -300 <= y["net_margin"] <= 100]
        if odd:
            c.err("長期財報", f"淨利率異常：{'、'.join(odd)}")
        big = [f"{y['fy']} {y['rev_yoy']:+.0f}%" for y in ys[-5:] if _num(y.get("rev_yoy")) and abs(y["rev_yoy"]) > 300]
        if big:
            c.warn("長期財報", f"營收年增超過 300%，請確認是否為併購或單位問題：{'、'.join(big)}")
        tn = fin.get("ttm_now")
        if tn and ys and _num(tn.get("rev")):
            ratio = tn["rev"] / ys[-1]["revenue"]
            c.check(0.4 < ratio < 3, "長期財報", "近四季營收與最近一個會計年度量級一致",
                    f"近四季營收是最近年度的 {ratio:.1f} 倍，季資料可能有誤")
    for k, r in (lt.get("ratios") or {}).items():
        if not r["lo"] <= r["cur"] <= r["hi"] * 1.001:
            c.warn("估值歷史", f"{k} 目前 {r['cur']} 不在 10 年區間 {r['lo']}–{r['hi']} 內")
    if fin and va.get("pe_ttm") and (lt.get("ratios") or {}).get("pe"):
        a, b = va["pe_ttm"], lt["ratios"]["pe"]["cur"]
        if a > 0 and b > 0 and not 0.5 < a / b < 2:
            c.warn("估值", f"Yahoo 本益比 {a} 與 SEC 計算的 {b} 差距超過一倍（調整後與 GAAP 差異或資料錯誤）")


# ── 量化 ───────────────────────────────────────────────────

def _quant(s: dict, c: _C):
    m = s.get("momentum") or {}
    if m:
        u = m.get("universe", 0)
        c.check(480 <= u <= 505, "動能", f"動能計算涵蓋 {u} 家", f"動能只涵蓋 {u} 家，成分股資料可能不完整",
                "warn" if u >= 450 else "error")
        for p_ in ("1M", "3M"):
            d = (m.get("deciles") or {}).get(p_) or {}
            vals = d.get("values") or d.get("rets") or []
            if vals and len(vals) != 10:
                c.err("動能", f"{p_} 分組只有 {len(vals)} 組（應為 10）")
    sec = s.get("sectors") or []
    c.check(len(sec) == 11, "類股", "11 大類股齊全", f"類股只有 {len(sec)} 個", "warn")
    for r in s.get("rrg") or []:
        if not (_num(r.get("x")) and _num(r.get("y"))):
            c.err("RRG", f"{r.get('name')} 座標缺漏")
        elif r.get("quadrant"):
            q = ("領先" if r["x"] >= 100 and r["y"] >= 100 else "轉弱" if r["x"] >= 100 else
                 "改善" if r["y"] >= 100 else "落後")
            if q not in r["quadrant"]:
                c.err("RRG", f"{r['name']} 座標在「{q}」象限，標示卻是「{r['quadrant']}」")
    h = (s.get("health") or {}).get("latest") or {}
    for k, v in h.items():
        if _num(v) and not 0 <= v <= 100:
            c.err("市場寬度", f"{k} {v} 超出 0–100%")
    if h:
        c.ok("市場寬度", "站上均線比例都在 0–100% 之間")
    se = s.get("season") or {}
    if se:
        c.check(len(se.get("months") or []) == 12, "季節性", "12 個月份齊全", "季節性月份不齊")
    sg = s.get("signals") or {}
    if sg:
        n = len(sg.get("items") or [])
        tot = sg.get("pos", 0) + sg.get("neg", 0) + sg.get("neu", 0)
        c.check(tot <= n, "訊號總覽", f"偏多 {sg.get('pos')}＋中性 {sg.get('neu')}＋偏空 {sg.get('neg')} ≤ {n} 項",
                f"訊號加總 {tot} 超過項目數 {n}")
    v = (s.get("vol") or {}).get("latest") or {}
    if _num(v.get("vix")) and not 5 <= v["vix"] <= 90:
        c.err("波動度", f"VIX {v['vix']} 超出合理範圍")


_RULES = {"daily": _daily, "macro": _macro, "earnings": _earnings, "company": _company, "quant": _quant}


def run(kind: str, snap: dict) -> list[dict]:
    """依報告種類執行驗證。規則本身出錯時回報一筆 warn，不讓報告產生失敗。"""
    c = _C()
    fn = _RULES.get(base_kind(kind))
    if not fn:
        return []
    try:
        fn(snap, c)
    except Exception as e:  # noqa: BLE001
        c.warn("驗證", f"驗證程式出錯：{type(e).__name__}: {e}")
    return c.items


def summary(items: list[dict]) -> dict:
    n = {lv: sum(1 for i in items if i["level"] == lv) for lv in ("ok", "warn", "error")}
    n["status"] = "error" if n["error"] else "warn" if n["warn"] else "ok"
    n["at"] = datetime.now().isoformat(timespec="seconds")
    return n
