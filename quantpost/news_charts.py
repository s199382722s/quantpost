"""新聞分析圖：左邊主題分布（依情緒分色），右邊新聞點名的個股與當天漲跌。"""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib import font_manager

from . import i18n
from .charts import DPI, FONT_BOLD, W, _save, _title, signed

BOLD = lambda size: font_manager.FontProperties(fname=FONT_BOLD, size=size)  # noqa: E731

TOPIC_EN = {
    "聯準會與利率": "Fed & rates", "經濟數據": "Economic data", "財報與財測": "Earnings & guidance",
    "AI 與科技": "AI & tech", "能源與原物料": "Energy & commodities", "政策與地緣政治": "Policy & geopolitics",
    "併購與 IPO": "M&A & IPOs", "加密貨幣": "Crypto", "消費與零售": "Consumer & retail",
    "醫療與製藥": "Healthcare & pharma", "金融與銀行": "Banks & finance", "市場動態": "Market moves",
}


def _mood(score: int) -> str:
    if i18n.is_en():
        return "positive" if score >= 15 else "negative" if score <= -15 else "neutral"
    return "偏正面" if score >= 15 else "偏負面" if score <= -15 else "中性"


def news_analysis(snap: dict, th: dict, brand: dict, path: Path) -> str:
    a = snap["news_an"]
    en = i18n.is_en()
    topics = a["topics"][:8][::-1]          # 最多的畫在最上面
    n = max(len(topics), 3)
    fig = plt.figure(figsize=(W, max(5.6, 0.52 * n + 3.0)), dpi=DPI)
    fig.patch.set_facecolor(th["bg"])
    ax = fig.add_axes([0.20, 0.12, 0.38, 0.62])
    ax.set_facecolor(th["bg"])
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(th["grid"])
    ax.tick_params(colors=th["muted"], labelsize=11, length=0)

    # 依情緒分三段：正面（綠）、中性（灰）、負面（紅）；段與段之間留底色細縫
    parts = [("pos", th["up"], "Positive" if en else "正面"), ("neu", th["flat"], "Neutral" if en else "中性"),
             ("neg", th["down"], "Negative" if en else "負面")]
    y = range(len(topics))
    left = [0] * len(topics)
    for key, col, lab in parts:
        vals = [t[key] for t in topics]
        ax.barh(y, vals, left=left, height=0.62, color=col, edgecolor=th["bg"], linewidth=2, label=lab, zorder=2)
        left = [l + v for l, v in zip(left, vals)]
    for i, t in enumerate(topics):
        ax.text(t["n"], i, f"  {t['n']}", va="center", color=th["text"], fontsize=11, fontproperties=BOLD(11))
    ax.set_yticks(list(y), [TOPIC_EN.get(t["name"], t["name"]) if en else t["name"] for t in topics],
                  color=th["text"], fontsize=12)
    ax.set_xlim(0, max([t["n"] for t in topics] + [1]) * 1.18)
    ax.xaxis.set_visible(False)
    # 文字綁在面板上（x 用整張圖座標、y 用面板座標）：版面微調移動面板時一起移動，左緣對齊標題
    from matplotlib.transforms import blended_transform_factory
    from .charts import LEFT
    T = blended_transform_factory(fig.transFigure, ax.transAxes)
    ax.text(LEFT, 1.04, "Stories by theme & tone" if en else "各主題新聞數與情緒",
            transform=T, color=th["muted"], fontsize=11)
    leg = ax.legend(loc="lower right", frameon=False, fontsize=10, ncol=3, handlelength=1.0, columnspacing=1.0,
                    bbox_to_anchor=(1.0, 1.0), labelcolor=th["muted"])
    leg.set_in_layout(False)

    # 右側：新聞點名的個股（含當天漲跌），和左邊小標同一條基線
    x0, x1, x2 = 0.66, 0.82, 0.95
    kw = dict(xycoords=T, textcoords="offset points", annotation_clip=False)
    ax.text(x0, 1.04, "Stocks in the news" if en else "新聞點名的個股", transform=T, color=th["text"],
            fontsize=12, fontproperties=BOLD(12))
    ms = a["mentions"][:8]
    if not ms:
        ax.annotate("No specific stocks named today" if en else "今天的新聞沒有點名特定個股", (x0, 1.04),
                    xytext=(0, -28), color=th["muted"], fontsize=11, va="top", **kw)
    has_pct = any(m["pct"] is not None for m in ms)
    if ms:
        if has_pct:
            ax.annotate("Day" if en else "當日", (x1, 1.04), xytext=(0, -12), color=th["muted"], fontsize=10,
                        va="top", ha="right", **kw)
        ax.annotate("Stories" if en else "則數", (x2, 1.04), xytext=(0, -12), color=th["muted"], fontsize=10,
                    va="top", ha="right", **kw)
    for i, m in enumerate(ms):
        dy = -34 - i * 27
        ax.annotate(m["t"], (x0, 1.04), xytext=(0, dy), color=th["text"], fontsize=12.5, va="top",
                    fontproperties=BOLD(12.5), **kw)
        if m["pct"] is not None:
            col = th["up"] if m["pct"] > 0 else th["down"] if m["pct"] < 0 else th["flat"]
            ax.annotate(signed(m["pct"]), (x1, 1.04), xytext=(0, dy), color=col, fontsize=12, va="top", ha="right", **kw)
        ax.annotate(str(m["n"]), (x2, 1.04), xytext=(0, dy), color=th["muted"], fontsize=12, va="top", ha="right", **kw)

    mood = _mood(a["score"])
    if en:
        drop = f" ({a['dropped']} off-topic removed)" if a["dropped"] else ""
        sub = (f"{snap['asof']} | {a['kept']} market stories{drop} | "
               f"tone {mood} {a['score']:+d} ({a['pos']} positive / {a['neg']} negative)")
        ttl = "News Analysis: Themes, Tone & Stocks in the News"
    else:
        drop = f"（濾掉 {a['dropped']} 則無關）" if a["dropped"] else ""
        sub = (f"{snap['asof']}｜{a['kept']} 則財經新聞{drop}｜"
               f"整體情緒{mood} {a['score']:+d}（正面 {a['pos']}／負面 {a['neg']}）")
        ttl = "新聞分析：主題、情緒與點名個股"
    _title(fig, th, ttl, sub)
    if snap.get("symbol"):  # 個股分析的新聞來自 Yahoo Finance
        src = "Source: Yahoo Finance news" if en else "資料來源：Yahoo Finance 新聞｜情緒與主題為關鍵字規則判讀"
    else:
        src = "Source: CNBC, MarketWatch, Nasdaq, Seeking Alpha and other news feeds" if en else \
            "資料來源：CNBC、MarketWatch、Nasdaq、Seeking Alpha 等新聞｜情緒與主題為關鍵字規則判讀"
    fig.text(0.04, 0.02, f"{src}｜{brand.get('watermark', '')}", color=th["muted"], fontsize=10, va="bottom")
    return _save(fig, path)
