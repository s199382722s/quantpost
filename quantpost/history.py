"""歷史比較：從每份報告的快照抽出「關鍵指標」，讓瀏覽頁可以比較兩個日期、列出近期紀錄。

每個指標：name 名稱、v 數值（或文字）、fmt 顯示格式、chg 變化的算法
（"pct"＝相對變化 %、"pt"＝相差幾個百分點、"bp"＝相差幾個基點、"n"＝相差多少、None＝不算變化）、
tone 變化要不要上色（價格類用綠漲紅跌；總經、波動度這類「升降沒有好壞」的用中性色）。
"""
from __future__ import annotations

from .config import base_kind


def _m(name, v, fmt, chg=None, tone=False):
    return {"name": name, "v": v, "fmt": fmt, "chg": chg, "tone": tone}


def _find(rows, key, val):
    return next((r for r in rows or [] if r.get(key) == val), None)


def metrics(kind: str, snap: dict) -> list[dict]:
    k = base_kind(kind)
    out: list[dict] = []
    if k == "daily":
        for t, name in (("^GSPC", "標普500"), ("^IXIC", "那斯達克"), ("^DJI", "道瓊")):
            r = _find(snap.get("indices"), "ticker", t)
            if r:
                out.append(_m(f"{name} 收盤", r["close"], "{:,.2f}", "pct", True))
        r = _find(snap.get("indices"), "ticker", "^GSPC")
        if r and r.get("ytd") is not None:
            out.append(_m("標普500 今年以來", r["ytd"], "{:+.2f}%", "pt", True))
        for t, name, fmt, chg in (("^VIX", "VIX", "{:.2f}", "n"), ("^TNX", "10 年期殖利率", "{:.2f}%", "bp"),
                                  ("DX-Y.NYB", "美元指數", "{:.2f}", "pct"), ("CL=F", "WTI 原油", "${:.2f}", "pct"),
                                  ("GC=F", "黃金", "${:,.0f}", "pct")):
            r = _find(snap.get("cross_asset"), "ticker", t)
            if r:
                out.append(_m(name, r["close"], fmt, chg))
        b = snap.get("breadth")
        if b:
            out += [_m("上漲家數", b["advancers"], "{:d}", "n"), _m("站上 50 日線", b["above_50dma"], "{:.0f}%", "pt"),
                    _m("站上 200 日線", b["above_200dma"], "{:.0f}%", "pt"),
                    _m("52 週新高", b["new_52w_high"], "{:d}", "n"), _m("52 週新低", b["new_52w_low"], "{:d}", "n")]
        if snap.get("sectors"):
            s = snap["sectors"]
            out.append(_m("最強類股", f"{s[0]['name_zh']} {s[0]['pct']:+.2f}%", "{}"))
    elif k == "quant":
        sg, t, lt, v = snap["signals"], snap["trend"], snap["health"]["latest"], snap["vol"]["latest"]
        out += [_m("綜合訊號", sg["overall"], "{}"),
                _m("標普500", t["close"], "{:,.2f}", "pct", True), _m("距 200 日線", t["vs200"], "{:+.1f}%", "pt"),
                _m("站上 50 日線", lt["above_50"], "{:.0f}%", "pt"), _m("站上 200 日線", lt["above_200"], "{:.0f}%", "pt"),
                _m("VIX", v["vix"], "{:.2f}", "n"), _m("VIX 一年百分位", v["vix_pct_rank"], "{:d}", "n")]
        tail = [_m("偏多項數", sg["pos"], "{:d}", "n"), _m("偏空項數", sg["neg"], "{:d}", "n")]
        ra = snap.get("risk") or []
        if ra:
            out.append(_m("風險偏好偏多", sum(1 for r in ra if r["status"] > 0), "{:d}／" + str(len(ra)), "n"))
        d = (snap.get("momentum") or {}).get("deciles", {}).get("1M")
        if d:
            out.append(_m("動能價差（1 個月）", d["spread"], "{:+.1f}", "n"))
        lead = [p["name"] for p in snap.get("rrg", []) if p["quadrant"] == "領先"]
        out.append(_m("RRG 領先類股", len(lead), "{:d}", "n"))
        if snap.get("sectors"):
            s = snap["sectors"][0]
            out.append(_m("最強類股（1 個月）", f"{s['name']} {s['1M']:+.1f}%", "{}"))
        if snap.get("momentum", {}).get("top"):
            out.append(_m("動能第一", snap["momentum"]["top"][0]["ticker"], "{}"))
        out += tail
    elif k == "macro":
        for key in ("cpi_yoy", "core_cpi_yoy", "core_pce_yoy", "unrate", "nfp", "fed_funds", "us2y", "us10y",
                    "spread_10y2y"):
            it = snap.get("indicators", {}).get(key)
            if it:
                chg = "bp" if key in ("fed_funds", "us2y", "us10y", "spread_10y2y") else "pt" if it["unit"] == "%" else "n"
                val = it["latest"]["value"]
                if key == "fed_funds":  # FRED 要隔天才更新：以最新公布的利率決策為準
                    fomc = [e for e in snap.get("week", []) + snap.get("focus", [])
                            if e["title"] == "Federal Funds Rate" and e.get("actual")]
                    if fomc:
                        try:
                            val = float(max(fomc, key=lambda e: e["dt"])["actual"].rstrip("%"))
                        except ValueError:
                            pass
                out.append(_m(it["name_zh"].replace("（上限）", ""), val, it["fmt"], chg))
        for e in snap.get("focus", [])[:3]:
            out.append(_m(e["title_zh"], e["actual"] or "待確認", "{}"))
    elif k == "earnings":
        sc = snap["scorecard"]
        if sc.get("n"):
            out += [_m("公布家數", sc["n"], "{:d}", "n"), _m("優於預期比例", sc["beat_rate"], "{:d}%", "pt"),
                    _m("驚喜中位數", sc["median_surprise"], "{:+.1f}%", "pt"),
                    _m("財報後平均反應", sc["avg_reaction"], "{:+.1f}%", "pt", True)]
        out.append(_m("下週大型財報", len(snap.get("upcoming", [])), "{:d}", "n"))
    elif k == "company":
        te, va, an, ri = (snap.get(x) or {} for x in ("tech", "valuation", "analyst", "risk"))
        ph = va.get("pe_hist") or {}
        out += [_m("股價", snap.get("price"), "${:,.2f}", "pct", True),
                _m("距 200 日線", te.get("vs200"), "{:+.1f}%", "pt", True),
                _m("本益比（近四季）", ph.get("cur"), "{:.1f} 倍", "n"),
                _m("平均目標價", an.get("mean"), "${:,.2f}", "pct"),
                _m("目標價空間", an.get("upside"), "{:+.1f}%", "pt"),
                _m("今年以來", snap.get("ytd"), "{:+.1f}%", "pt", True),
                _m("技術面", te.get("trend"), "{}", None),
                _m("RSI", te.get("rsi"), "{:.0f}", "n"),
                _m("本益比分位", ph.get("pct"), "{:d}%", "pt"),
                _m("預估本益比", snap.get("pe_fwd"), "{:.1f}", "n"),
                _m("看多比例", (an.get("dist") or [{}])[0].get("bull"), "{:d}%", "pt"),
                _m("年化波動", ri.get("vol"), "{:.0f}%", "pt")]
        r = snap.get("latest")
        if r:
            out += [_m("最新 EPS", r["eps_act"], "${:.2f}", "pct"), _m("EPS 驚喜", r["surprise"], "{:+.1f}%", "pt")]
        st = snap.get("stats") or {}
        if st:
            out.append(_m("近 12 次優於預期", st["beats"], "{:d}", "n"))
    return [x for x in out if x["v"] is not None]


def fmt(m: dict) -> str:
    try:
        return m["fmt"].format(m["v"])
    except (ValueError, TypeError):
        return str(m["v"])


def change(cur: dict, old: dict | None) -> dict:
    """回傳 {'text': '▲ +1.2%', 'cls': 'up'|'down'|'muted'}；無法比較時 text 為 '—'。"""
    if not old or cur["chg"] is None or not isinstance(cur["v"], (int, float)) or not isinstance(old["v"], (int, float)):
        if not old:
            return {"text": "—", "cls": "muted"}
        if str(old["v"]) == str(cur["v"]):
            return {"text": "相同", "cls": "muted"}
        return {"text": f"{fmt(old)} → {fmt(cur)}", "cls": "muted"}
    a, b = float(cur["v"]), float(old["v"])
    kind = cur["chg"]
    if kind == "pct":
        if b == 0:
            return {"text": "—", "cls": "muted"}
        d, txt = (a / b - 1) * 100, "{:+.2f}%"
    elif kind == "pt":
        d, txt = a - b, "{:+.1f} 個百分點"
    elif kind == "bp":
        d, txt = (a - b) * 100, "{:+.0f} 個基點"
    else:
        d = a - b
        txt = "{:+.0f}" if float(d).is_integer() else "{:+.2f}"
    arrow = "▲" if d > 0 else "▼" if d < 0 else "■"
    cls = ("up" if d > 0 else "down" if d < 0 else "muted") if cur["tone"] else "muted"
    return {"text": f"{arrow} {txt.format(d)}", "cls": cls}


def compare(kind: str, cur_snap: dict, old_snap: dict) -> list[dict]:
    old = {m["name"]: m for m in metrics(kind, old_snap)}
    rows = []
    for m in metrics(kind, cur_snap):
        o = old.get(m["name"])
        rows.append({"name": m["name"], "cur": fmt(m), "old": fmt(o) if o else "—", **change(m, o)})
    return rows


def table(kind: str, snaps: list[tuple[str, dict]]) -> dict:
    """近期紀錄：snaps＝[(日期, 快照)]（新到舊）。回傳 {'dates': [...], 'rows': [{'name', 'cells': [...]}]}。"""
    per = [(d, {m["name"]: m for m in metrics(kind, s)}) for d, s in snaps]
    names: list[str] = []
    for _, ms in per:
        for n in ms:
            if n not in names:
                names.append(n)
    rows = []
    for n in names:
        cells = []
        for i, (_, ms) in enumerate(per):
            m = ms.get(n)
            prev = per[i + 1][1].get(n) if i + 1 < len(per) else None
            cells.append({"text": fmt(m) if m else "—", **({"chg": change(m, prev)} if m and prev else {})})
        rows.append({"name": n, "cells": cells})
    return {"dates": [d for d, _ in per], "rows": rows}
