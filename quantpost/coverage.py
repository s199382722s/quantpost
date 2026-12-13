"""S&P 500 個股分析輪流更新（GitHub 每日執行）。

- 涵蓋範圍：S&P 500 全部成分股＋熱門清單（含 TSM、ASML 等非成分股）＋ config/watchlist.txt
- 熱門清單與自選清單做完整版（14 張圖）；其他做精簡版（8 張重點圖，解析度 0.8 倍）
- 每次挑「最久沒更新」的 N 檔（從沒做過的優先），每週約輪完一次

    python -m quantpost companies --count 100 --no-ai
"""
from __future__ import annotations

import logging
import time

from .config import OUTPUT_DIR, ROOT

log = logging.getLogger(__name__)

POPULAR = [
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "BRK-B", "JPM", "LLY", "V", "MA", "UNH", "XOM",
    "COST", "WMT", "HD", "PG", "JNJ", "NFLX", "ORCL", "CRM", "AMD", "ADBE", "KO", "PEP", "MRK", "ABBV", "BAC",
    "TSM", "PLTR", "MU", "INTC", "QCOM", "TXN", "IBM", "CSCO", "DIS", "NKE", "MCD", "SBUX", "BA", "CAT", "GS",
    "UBER", "COIN", "SMCI", "ARM", "ASML",
]
WATCHLIST = ROOT / "config" / "watchlist.txt"


def full_list() -> list[str]:
    """做完整版的代號：熱門 50 檔＋自選清單（config/watchlist.txt，一行一個代號，# 開頭為註解）。"""
    extra = []
    if WATCHLIST.exists():
        for line in WATCHLIST.read_text(encoding="utf-8").splitlines():
            t = line.split("#")[0].strip().upper()
            if t:
                extra.append(t)
    return list(dict.fromkeys(POPULAR + extra))


def latest_dates() -> dict[str, str]:
    """每個代號最新一份個股分析的日期。"""
    out: dict[str, str] = {}
    for p in OUTPUT_DIR.glob("*/company_*/report.json"):
        t, d = p.parent.name.split("_", 1)[1], p.parent.parent.name
        if d > out.get(t, ""):
            out[t] = d
    return out


def plan(count: int) -> list[tuple[str, bool]]:
    """回傳這次要更新的 [(代號, 是否精簡版)]。"""
    from .market import sp500_constituents
    full = full_list()
    universe = list(dict.fromkeys(full + sp500_constituents()["ticker"].tolist()))
    last = latest_dates()
    rank = {t: i for i, t in enumerate(universe)}
    order = sorted(universe, key=lambda t: (last.get(t, ""), rank[t]))  # 沒做過的（""）最前面，其次最舊
    return [(t, t not in full) for t in order[:count]]


def run(count: int = 100, use_ai: bool = False, pause: float = 1.0) -> dict:
    from .pipeline import run_company
    todo = plan(count)
    ok, fail = [], []
    t0 = time.time()
    for i, (t, lite) in enumerate(todo, 1):
        try:
            run_company(t, use_ai=use_ai, lite=lite)
            ok.append(t)
        except Exception as e:  # noqa: BLE001  單一檔失敗（下市、資料不全）不影響其他檔
            log.warning("個股 %s 失敗：%s", t, e)
            fail.append(t)
        if i % 10 == 0:
            log.info("個股輪更：%d/%d（%.0f 秒）", i, len(todo), time.time() - t0)
        time.sleep(pause)  # 對資料來源客氣一點
    log.info("個股輪更完成：成功 %d、失敗 %d（%s）", len(ok), len(fail), "、".join(fail[:20]))
    return {"ok": ok, "fail": fail}
