"""報告流程。每種報告存在 output/<日期>/<種類>/report.json。

- daily：美股盤後（數據、廣度、新聞、當天公布的總經數據）
- macro：總經週報（本週日曆、焦點事件與市場反應、通膨／就業／利率）
- earnings：財報週報（過去一週財報成績單、驚喜 vs 股價反應、接下來的財報）
- company_<代號>：個股分析（技術面、相對強弱、估值、基本面、財報、分析師、風險）
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd

from . import blocks, earnings, macro, market, news, quant, writer
from .config import KINDS, OUTPUT_DIR, base_kind, kind_label, load_brand, report_dir

log = logging.getLogger(__name__)


def _cover_tiles_daily(snap: dict) -> list[dict]:
    out = []
    for r in snap["indices"]:
        p = r["pct"] or 0
        out.append({"label": r["name_zh"], "value": f"{r['close']:,.0f}",
                    "delta": f"{'▲' if p > 0 else '▼' if p < 0 else '■'} {p:+.2f}%",
                    "tone": "up" if p > 0 else "down" if p < 0 else "muted"})
    return out


def _cover_tiles_macro(snap: dict) -> list[dict]:
    out = []
    for k in ("cpi_yoy", "core_pce_yoy", "unrate", "fed_funds"):
        it = snap["indicators"].get(k)
        if not it:
            continue
        ch = it["change"]
        # 總經數字的升降沒有好壞之分，用中性色，只標方向
        out.append({"label": it["name_zh"].replace("（上限）", ""), "value": it["fmt"].format(it["latest"]["value"]),
                    "delta": f"{'▲' if ch > 0 else '▼' if ch < 0 else '■'} {ch:+.2f} 個百分點" if it["unit"] == "%"
                    else f"{ch:+.1f}", "tone": "muted"})
    # 利率決策公布後，FRED 要隔天才更新：以最新公布的決策為準
    fomc = [e for e in snap.get("week", []) + snap.get("focus", []) if e["title"] == "Federal Funds Rate" and e.get("actual")]
    if fomc:
        e = max(fomc, key=lambda x: x["dt"])
        a, p = macro._num(e["actual"]), macro._num(e.get("previous"))
        if a is not None and p is not None:
            bp = round((a - p) * 100)
            for t in out:
                if t["label"] == "聯邦基金利率":
                    t.update(value=e["actual"], delta=f"{'▲ 升息' if bp > 0 else '▼ 降息' if bp < 0 else '■ 維持'}"
                             + (f" {abs(bp)} 個基點" if bp else "") + f"（{e['date_et'][5:].replace('-', '/')}）")
    return out


def _cover_tiles_earnings(snap: dict) -> list[dict]:
    sc = snap["scorecard"]
    ar = sc.get("avg_reaction")
    tiles = [
        {"label": "公布家數", "value": f"{sc['n']}", "delta": f"市值 {earnings.fmt_cap(snap['min_cap'])} 以上", "tone": "muted"},
        {"label": "EPS 優於預期", "value": f"{sc['beat_rate']}%" if sc.get("beat_rate") is not None else "—",
         "delta": f"{sc['beats']} 優於／{sc['misses']} 低於", "tone": "muted"},
        {"label": "驚喜中位數", "value": f"{sc['median_surprise']:+.1f}%" if sc.get("median_surprise") is not None else "—",
         "delta": "實際 vs 預期 EPS", "tone": "muted"},
        {"label": "財報後股價平均", "value": f"{ar:+.2f}%" if ar is not None else "—",
         "delta": f"{'▲' if (ar or 0) > 0 else '▼' if (ar or 0) < 0 else '■'} {sc['up']} 漲 {sc['down']} 跌",
         "tone": "up" if (ar or 0) > 0 else "down" if (ar or 0) < 0 else "muted"},
    ]
    return tiles


def _cover_tiles_company(snap: dict) -> list[dict]:
    te, va, an = (snap.get(k) or {} for k in ("tech", "valuation", "analyst"))
    if te and an.get("upside") is not None:
        p = snap["pct"]
        ph = va.get("pe_hist") or {}
        pe_val = ph.get("cur") or va.get("pe_ttm")
        arrow = lambda v: "▲" if v > 0 else "▼" if v < 0 else "■"  # noqa: E731
        tone = lambda v: "up" if v > 0 else "down" if v < 0 else "muted"  # noqa: E731
        pos = ("近年最低區" if ph["pct"] <= 5 else "近年最高區" if ph["pct"] >= 95 else f"近年 {ph['pct']}% 分位") if ph else "近四季"
        return [
            {"label": f"{snap['symbol']} 股價", "value": f"${snap['price']:,.2f}", "delta": f"{arrow(p)} {p:+.2f}%", "tone": tone(p)},
            {"label": "距 200 日線", "value": f"{te['vs200']:+.1f}%", "delta": te.get("trend", ""), "tone": tone(te["vs200"])},
            {"label": "本益比", "value": f"{pe_val:.1f} 倍" if pe_val else "—", "delta": pos, "tone": "muted"},
            {"label": "平均目標價", "value": f"${an['mean']:,.2f}", "delta": f"{arrow(an['upside'])} 較現價 {an['upside']:+.1f}%",
             "tone": tone(an["upside"])},
        ]
    p = snap["pct"]
    r = snap.get("latest") or {}
    rx = r.get("reaction")
    tiles = [
        {"label": f"{snap['symbol']} 股價", "value": f"${snap['price']:,.2f}",
         "delta": f"{'▲' if p > 0 else '▼' if p < 0 else '■'} {p:+.2f}%", "tone": "up" if p > 0 else "down" if p < 0 else "muted"},
        {"label": "市值", "value": earnings.fmt_cap(snap.get("cap")), "delta": snap.get("sector") or "", "tone": "muted"},
        {"label": "EPS 驚喜", "value": f"{r['surprise']:+.1f}%" if r.get("surprise") is not None else "—",
         "delta": f"{earnings.fmt_eps(r.get('eps_act'))} vs {earnings.fmt_eps(r.get('eps_est'))}", "tone": "muted"},
        {"label": "財報後股價", "value": f"{rx:+.2f}%" if rx is not None else "待開盤",
         "delta": (f"{'▲' if rx > 0 else '▼' if rx < 0 else '■'} {r['react_date'][5:].replace('-', '/')} 收盤"
                   if rx is not None else "財報後第一個交易日"),
         "tone": "up" if (rx or 0) > 0 else "down" if (rx or 0) < 0 else "muted"},
    ]
    return tiles


def run_daily(use_ai: bool = True, include_breadth: bool = True, asof_date: str | None = None) -> dict:
    log.info("1/4 抓取市場數據…")
    snap = market.build_snapshot(include_breadth=include_breadth, asof_date=asof_date)
    if asof_date:  # 回補歷史：新聞與財報日曆只有「現在」的，不放
        snap["backfill"] = True
        try:
            snap["macro_today"] = macro.events_on(snap["asof"])
        except Exception:  # noqa: BLE001
            pass
        return _finish("daily", snap, [], use_ai, _cover_tiles_daily(snap))
    log.info("   資料日期 %s", snap["asof"])
    try:
        macro.fetch_calendar()
        snap["macro_today"] = macro.events_on(snap["asof"])
    except Exception as e:  # noqa: BLE001
        log.warning("今日總經數據取得失敗：%s", e)
    try:
        snap["earnings_next"] = earnings.next_session_reports(snap["asof"])
    except Exception as e:  # noqa: BLE001
        log.warning("財報日曆取得失敗：%s", e)

    log.info("2/4 抓取新聞標題…")
    headlines = news.fetch_headlines()
    return _finish("daily", snap, headlines, use_ai, _cover_tiles_daily(snap))


def run_macro(use_ai: bool = True) -> dict:
    log.info("1/4 抓取 FRED 指標與經濟日曆…")
    snap = macro.build_macro_snapshot()
    log.info("   本週 %s，焦點事件 %d 個", snap["week_range"], len(snap["focus"]))
    log.info("2/4 抓取新聞標題…")
    headlines = news.fetch_headlines(hours=72)
    return _finish("macro", snap, headlines, use_ai, _cover_tiles_macro(snap))


def run_earnings(use_ai: bool = True) -> dict:
    log.info("1/4 抓取財報日曆與 EPS…")
    snap = earnings.build_earnings_snapshot()
    log.info("   過去一週 %d 家，接下來 %d 家", len(snap["results"]), len(snap["upcoming"]))
    log.info("2/4 抓取新聞標題…")
    headlines = news.fetch_headlines(hours=72)
    return _finish("earnings", snap, headlines, use_ai, _cover_tiles_earnings(snap))


def run_company(ticker: str, use_ai: bool = True, lite: bool = False) -> dict:
    """lite＝精簡版（8 張重點圖，S&P 500 全面涵蓋用）。"""
    ticker = ticker.strip().upper()
    log.info("1/4 抓取 %s 財報數據…", ticker)
    snap = earnings.build_company_snapshot(ticker)
    if lite:
        snap["lite"] = True
    log.info("2/4 抓取 %s 新聞…", ticker)
    headlines = earnings.company_news(ticker)
    return _finish(f"company_{ticker}", snap, headlines, use_ai, _cover_tiles_company(snap))


def _cover_tiles_quant(snap: dict) -> list[dict]:
    sg, t, lt, v = snap["signals"], snap["trend"], snap["health"]["latest"], snap["vol"]["latest"]
    tone = {"偏多": "up", "偏空": "down"}.get(sg["overall"], "muted")
    arrow = {"偏多": "▲", "偏空": "▼"}.get(sg["overall"], "■")
    ch = lt["above_200"] - lt["above_200_1m"]
    return [
        {"label": "綜合訊號", "value": sg["overall"], "delta": f"{arrow} {sg['pos']} 多／{sg['neg']} 空", "tone": tone},
        {"label": "標普 vs 200 日線", "value": f"{t['vs200']:+.1f}%",
         "delta": f"{'▲ 站上' if t['vs200'] > 0 else '▼ 跌破'}長期均線", "tone": "up" if t["vs200"] > 0 else "down"},
        {"label": "站上 200 日線", "value": f"{lt['above_200']:.0f}%",
         "delta": f"{'▲' if ch > 0 else '▼' if ch < 0 else '■'} {ch:+.0f} 點 vs 上月", "tone": "muted"},
        {"label": "VIX", "value": f"{v['vix']:.1f}", "delta": f"一年第 {v['vix_pct_rank']} 百分位", "tone": "muted"},
    ]


def run_quant(use_ai: bool = True, asof_date: str | None = None) -> dict:
    log.info("1/4 計算量化指標…")
    snap = quant.build_quant_snapshot(asof_date)
    if asof_date:
        snap["backfill"] = True
        return _finish("quant", snap, [], use_ai, _cover_tiles_quant(snap))
    log.info("2/4 抓取新聞標題…")
    headlines = news.fetch_headlines(hours=72)
    return _finish("quant", snap, headlines, use_ai, _cover_tiles_quant(snap))


def _finish(kind: str, snap: dict, headlines: list, use_ai: bool, tiles: list) -> dict:
    out = report_dir(snap["asof"], kind)
    # 新聞分析：過濾、主題、情緒，並對照當天股價（盤後用 500 檔成分股；個股用自己的漲跌）
    try:
        from . import newsan
        moves = dict((snap.get("breadth") or {}).get("moves") or {})
        focus = snap.get("symbol") if kind.startswith("company_") else None
        if focus and snap.get("pct") is not None:
            moves[focus] = round(float(snap["pct"]), 2)
        snap["news_an"] = newsan.analyze(headlines, moves, focus)
    except Exception as e:  # noqa: BLE001  新聞分析失敗不影響報告
        log.warning("新聞分析失敗：%s", e)
    log.info("3/4 產生圖表…")
    chart_paths = blocks.render_charts(snap, load_brand(), out / "charts", kind)
    log.info("4/4 撰寫文字（%s）…", "Claude AI" if use_ai else "範本")
    content, meta = writer.write(kind, snap, headlines, use_ai=use_ai)
    report = {
        "kind": kind, "label": kind_label(kind), "asof": snap["asof"], "snapshot": snap, "news": headlines,
        "charts": chart_paths, "content": content, "meta": meta, "cover_tiles": tiles,
        "blocks": [b.id for b in blocks.available(snap, kind)],
    }
    save(report)
    log.info("完成：%s（文字模式：%s）", out / "report.json", meta["mode"])
    return report


def backfill(kind: str, count: int, use_ai: bool = False, force: bool = False) -> list[str]:
    """用歷史價格回補過去的報告（只支援美股盤後與量化週報；總經、財報的日曆資料沒有歷史版本）。
    盤後：最近 count 個交易日；量化：最近 count 週（每週最後一個交易日）。已存在的日期預設跳過。"""
    if kind not in ("daily", "quant"):
        raise ValueError("只支援 daily、quant")
    idx = market._download(["^GSPC"], period="1y")[0]["^GSPC"].dropna().index
    last = quant.last_session()
    idx = idx[idx <= last]
    if kind == "quant":
        idx = pd.Series(idx, index=idx).groupby(idx.to_period("W-FRI")).max().values
        idx = pd.DatetimeIndex(idx)
    targets = [d.strftime("%Y-%m-%d") for d in idx[-count:]]
    done = []
    for d in targets:
        if not force and (report_dir(d, kind) / "report.json").exists():
            log.info("略過 %s（已存在）", d)
            continue
        log.info("── 回補 %s %s ──", kind, d)
        rep = (run_daily if kind == "daily" else run_quant)(use_ai=use_ai, asof_date=d)
        done.append(rep["asof"])
    return done


def refresh_released(days: int = 7, use_ai: bool = True) -> list[str]:
    """近 days 天的總經週報與盤後報告：有新公布的實際值才重寫（避免每次都重跑 AI）。"""
    from datetime import date, timedelta
    since = (date.today() - timedelta(days=days)).isoformat()
    done = []
    for r in list_reports():
        if r["kind"] not in ("macro", "daily") or r["date"] < since:
            continue
        snap = load(r["date"], r["kind"])["snapshot"]
        events = snap.get("week", []) if r["kind"] == "macro" else snap.get("macro_today", [])
        before = {e["id"]: e.get("actual", "") for e in events}
        fresh = macro.fill_actuals([e for e in macro.load_calendar() if e["id"] in before])
        if any(e["actual"] and e["actual"] != before.get(e["id"]) for e in fresh):
            log.info("更新已公布數據：%s %s", r["date"], kind_label(r["kind"]))
            rewrite(r["date"], r["kind"], use_ai=use_ai)
            done.append(f"{r['date']} {r['kind']}")
    return done


RUNNERS = {"daily": run_daily, "macro": run_macro, "earnings": run_earnings, "quant": run_quant}


def save(report: dict) -> Path:
    from . import validate
    report["checks"] = validate.run(report.get("kind", "daily"), report["snapshot"])
    report["check_summary"] = validate.summary(report["checks"])
    for c in report["checks"]:
        if c["level"] == "error":
            log.warning("資料驗證｜%s：%s", c["area"], c["msg"])
    path = report_dir(report["asof"], report.get("kind", "daily")) / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def _relocate(path: str) -> str:
    """報告裡存的是絕對路徑；專案資料夾搬家後，把舊路徑換成目前 output/ 底下的同一個檔案。"""
    p = Path(path)
    try:
        p.resolve().relative_to(OUTPUT_DIR.resolve())
        return path
    except ValueError:
        pass
    import re
    parts = tuple(x for x in re.split(r"[\\/]", path) if x)  # Windows 存的路徑搬到 Linux（GitHub）也能拆
    if "output" in parts:
        i = len(parts) - 1 - parts[::-1].index("output")
        cand = OUTPUT_DIR.joinpath(*parts[i + 1:])
        if cand.exists():
            return str(cand)
    return path


def load(date: str, kind: str = "daily") -> dict:
    rep = json.loads((report_dir(date, kind) / "report.json").read_text(encoding="utf-8"))
    for theme, m in (rep.get("charts") or {}).items():
        for bid, path in list(m.items()):
            if isinstance(path, str):
                m[bid] = _relocate(path)
    return rep


def rewrite(date: str, kind: str = "daily", use_ai: bool = True) -> dict:
    """只重寫文字（例如補上 AI 憑證、或手動填了實際值之後），不重新抓數據。"""
    report = load(date, kind)
    snap = report["snapshot"]
    if base_kind(kind) == "macro":  # 已公布的數據：補實際值、重選焦點事件、更新 FRED 指標
        macro.refresh_snapshot(snap)
        report["cover_tiles"] = _cover_tiles_macro(snap)
    elif base_kind(kind) == "daily":
        try:
            snap["macro_today"] = macro.events_on(snap["asof"])
        except Exception as e:  # noqa: BLE001
            log.warning("今日總經數據更新失敗：%s", e)
    report["blocks"] = [b.id for b in blocks.available(snap, kind)]
    # 圖表也重畫（套用最新的品牌設定與圖表樣式）
    report["charts"] = blocks.render_charts(report["snapshot"], load_brand(), report_dir(date, kind) / "charts", kind)
    report["content"], report["meta"] = writer.write(kind, report["snapshot"], report["news"], use_ai=use_ai)
    save(report)
    return report


def list_reports() -> list[dict]:
    return sorted(({"date": p.parent.parent.name, "kind": p.parent.name, "label": kind_label(p.parent.name)}
                   for p in OUTPUT_DIR.glob("*/*/report.json") if base_kind(p.parent.name) in KINDS),
                  key=lambda r: (r["date"], r["kind"]), reverse=True)
