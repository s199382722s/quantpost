"""貼文組合器：把報告整理成各平台的「專業發文」格式（文字 + 圖片），並匯出成資料夾 / zip。

所有平台共用同一套結構（結論先行）：
標題 → 三個重點 → 分析師觀點（結論／分析／觀察）→ 關鍵數據（附與上一期比較）→ 圖表說明 → 資料來源與免責聲明。
各平台只差在長度與排版：IG 長文、Threads 與 X 用串文、部落格與電子報是完整文章、LINE 精簡版。
文字一律在句子結尾截斷，不會切在半句；範本模式的提示文字不會出現在貼文裡。
"""
from __future__ import annotations

import html
import re
import shutil
from pathlib import Path

from . import cards, history
from .blocks import BLOCK_MAP, block_title
from .config import base_kind, kind_label, load_brand, report_dir

PLATFORMS = {
    "ig": "Instagram / Facebook 輪播",
    "threads": "Threads 串文",
    "x": "X 串文",
    "blog": "部落格 / 方格子 / Medium",
    "newsletter": "電子報（HTML）",
    "line": "LINE / Telegram",
}
LIMITS = {"ig": 2200, "threads": 500, "x": 280, "line": 1500}

KIND_TAGS = {
    "daily": ["美股盤後", "美股"],
    "macro": ["總經", "聯準會", "美國經濟"],
    "earnings": ["財報", "財報季", "美股"],
    "company": ["個股分析", "美股", "財報"],
    "quant": ["量化投資", "類股輪動", "美股"],
}
SOURCES = {
    "daily": "Yahoo Finance、Wikipedia（S&P 500 成分股）",
    "macro": "FRED、Nasdaq 經濟日曆、Yahoo Finance",
    "earnings": "Nasdaq 財報日曆、Yahoo Finance",
    "company": "Yahoo Finance（股價、財報、估值、分析師預估）",
    "quant": "Yahoo Finance、Wikipedia（S&P 500 成分股）",
}
TEMPLATE_NOTE = re.compile(r"（目前為範本模式[^）]*）\s*")


# ── 共用工具 ─────────────────────────────────────────────────────────

def _x_len(text: str) -> int:
    """X 的字數規則：中日韓字元算 2，其餘算 1，上限 280。"""
    return sum(2 if ord(c) > 0x2E80 else 1 for c in text)


def _clean(text: str) -> str:
    return TEMPLATE_NOTE.sub("", text or "").strip()


def _fit(text: str, limit: int, measure=len) -> str:
    """在 limit 之內，盡量在句子結尾（。；！？）截斷；真的沒有句點才硬切並加「…」。"""
    text = text.strip()
    if measure(text) <= limit:
        return text
    cut = ""
    for piece in re.split(r"(?<=[。；！？])", text):
        if measure(cut + piece) > limit:
            break
        cut += piece
    if cut:
        cut = cut.strip()
        return cut[:-1] + "。" if cut.endswith("；") else cut
    out = ""
    for c in text:
        if measure(out + c) > limit - 1:
            break
        out += c
    return out + "…"


def _block_text(report: dict, bid: str) -> str:
    ai = report["content"]
    if bid == "market_view":
        return _clean(ai.get("market_view", ""))
    if bid == "news":
        return "\n".join(f"・{n['title_zh']}：{n['why']}" for n in ai.get("news_digest", []))
    return _clean(ai.get("blocks", {}).get(bid, ""))


def view_parts(report: dict) -> list[tuple[str, str]]:
    """把解讀拆成 [(結論, …), (分析, …), (觀察, …)]；AI 沒照格式寫時整段當「解讀」。"""
    view = _clean(report["content"].get("market_view", ""))
    parts = [(k, v.strip()) for k, v in re.findall(r"【(.+?)】(.*?)(?=【|$)", view, flags=re.S) if v.strip()]
    return parts or ([("解讀", view)] if view else [])


def short_headline(h: str) -> str:
    """標題去掉重複的報告名稱前綴（例如「量化週報：」），貼文標題另外會加【報告名｜日期】。"""
    return re.sub(r"^(量化週報|財報週報|本週總經|總經週報|美股盤後)：", "", h).strip()


def _tags(brand: dict, report: dict | None = None, n: int = 10) -> str:
    report = report or {}
    kind = base_kind(report.get("kind", "daily"))
    sym = (report.get("snapshot") or {}).get("symbol")
    tags = ([sym] if sym else []) + KIND_TAGS.get(kind, []) + [t for t in brand.get("hashtags", []) if t != "美股盤後" or kind == "daily"]
    return " ".join(f"#{t}" for t in list(dict.fromkeys(tags))[:n])


def _previous(report: dict) -> dict | None:
    """同一種報告的上一期（用來做「較上期」比較）。"""
    from .pipeline import list_reports, load
    kind = report.get("kind", "daily")
    older = [r["date"] for r in list_reports() if r["kind"] == kind and r["date"] < report["asof"]]
    if not older:
        return None
    try:
        return load(max(older), kind)
    except FileNotFoundError:
        return None


def key_data(report: dict, n: int = 6) -> tuple[list[dict], str | None]:
    """關鍵數據（附與上一期比較）。回傳 (rows, 上一期日期)。"""
    snap = report["snapshot"]
    prev = _previous(report)
    if prev:
        rows = history.compare(report["kind"], snap, prev["snapshot"])
        return rows[:n], prev["asof"]
    return [{"name": m["name"], "cur": history.fmt(m), "old": "—", "text": "", "cls": "muted"}
            for m in history.metrics(report["kind"], snap)[:n]], None


def _data_lines(rows: list[dict], prev_date: str | None) -> list[str]:
    out = []
    for r in rows:
        if prev_date and "→" in r["text"]:
            chg = f"（上期 {r['old']}）"
        elif prev_date and r["text"] not in ("", "—", "相同"):
            chg = f"（{r['text']}）"
        else:
            chg = ""
        out.append(f"・{r['name']}：{r['cur']}{chg}")
    return out


def _footer(brand: dict, report: dict) -> list[str]:
    return [f"資料來源：{SOURCES.get(base_kind(report.get('kind', 'daily')), 'Yahoo Finance')}",
            f"⚠️ {brand.get('disclaimer', '')}"]


# ── 主程式 ───────────────────────────────────────────────────────────

# ── 依勾選的圖表整理重點摘要 ─────────────────────────────────────────

# 個股分析：積木 → 體檢面向（摘要的第一點只講有勾選到的面向）
_AREA = {"st_price": "技術面", "st_longprice": "技術面", "st_relative": "技術面", "st_pe": "估值", "st_metrics": "估值",
         "st_years": "基本面", "co_eps": "基本面", "co_revenue": "基本面", "co_margins": "基本面",
         "co_reaction": "基本面", "st_analyst": "分析師", "co_outlook": "分析師", "st_risk": "風險"}
_SKIP = {"news", "market_view", "st_score"}


def _takeaway(text: str, n: int = 60) -> str:
    """一段說明 → 一句重點：取第一個有數字的句子，太短就接下一句，太長在逗號處截短。"""
    text = _clean(text)
    text = re.sub(r"[一二三四五六日] \d{1,2}/\d{1,2} \d{1,2}:\d{2} ", "", text)  # 去掉清單裡的時間
    sents = [x.strip(" ・；。\n") for x in re.split(r"[。；\n]", text)]
    sents = [x for x in sents if x and not x.endswith("：")]
    if not sents:
        return ""
    start = next((i for i, x in enumerate(sents[:3]) if re.search(r"\d", x)), 0)
    out = sents[start]
    for nxt in sents[start + 1:]:
        if len(out) >= 26 or len(out) + len(nxt) + 1 > n:
            break
        out += "；" + nxt
    if len(out) <= n:
        return out
    cut = out[:n]
    k = max(cut.rfind("，"), cut.rfind("、"), cut.rfind("；"))
    return cut[:k] if k > n * 0.5 else cut.rstrip() + "…"


def _summary_template(report: dict, sel: list[str]) -> dict:
    kind = report.get("kind", "daily")
    snap = report.get("snapshot") or {}
    points = []
    # 個股：先用勾選到的面向做一句綜合判斷（一致／背離）
    if base_kind(kind) == "company" and snap.get("score"):
        areas = []
        for b in sel:
            a = _AREA.get(b)
            if a and a not in areas:
                areas.append(a)
        if "st_score" in sel:
            areas = [c["name"] for c in snap["score"]]
        cards_ = [c for c in snap["score"] if c["name"] in areas and c["verdict"] != "—"]
        if cards_:
            pos = [f"{c['name']}{c['verdict']}" for c in cards_ if c["tone"] == "up"]
            neg = [f"{c['name']}{c['verdict']}" for c in cards_ if c["tone"] == "down"]
            mid = [f"{c['name']}{c['verdict']}" for c in cards_ if c["tone"] == "flat"]
            if pos and neg:
                lead = f"綜合：{'、'.join(pos)}，但{'、'.join(neg)}，訊號分歧"
            elif pos:
                lead = f"綜合：{'、'.join(pos + mid)}，各面向大致偏正面"
            elif neg:
                lead = f"綜合：{'、'.join(neg + mid)}，各面向大致偏保守"
            else:
                lead = f"綜合：{'、'.join(mid)}"
            points.append(lead)
    # 每張勾選的圖表各取一句重點
    for b in sel:
        if b in _SKIP:
            continue
        t = _takeaway(_block_text(report, b))
        title = block_title(kind, b)
        m = re.match(r"^([^：，、]{1,8})：", t)
        if m and m.group(1) in title:  # 「七巨頭｜七巨頭：…」→「七巨頭｜…」
            t = t[m.end():]
        if t:
            points.append(f"{title}｜{t}")
    # 有勾選「解讀」時，補上結論的第一句
    if "market_view" in sel:
        concl = next((v for k, v in view_parts(report) if k in ("結論", "解讀")), "")
        t = _takeaway(concl, 70)
        if t:
            points.append(f"結論｜{t}")
    an, concl = _opinion_template(report, sel)
    return {"points": points[:6], "analysis": an, "conclusion": concl, "mode": "template"}


# ── 觀點分析與總結（依勾選的圖表）─────────────────────────────

# 積木 → 解讀文字裡的關鍵字：只留下和勾選圖表有關的分析句子
_TOPIC = {
    "indices": r"標普|那斯達克|道瓊|羅素|指數|全面", "trend": r"近 ?5 日|近 ?1 個月|走勢",
    "sectors": r"類股|抗跌|領漲|落後", "mag7": r"七巨頭", "breadth": r"廣度|家數|站上|成分股",
    "movers": r"漲跌幅排行|個股", "cross_asset": r"VIX|殖利率|美元|債市|黃金|原油|避險|比特幣",
    "macro_today": r"CPI|PCE|數據|公布|就業|預期", "earnings_next": r"財報",
    "focus": r"決策|升息|降息|當天|反應|聯準會", "calendar": r"本週|數據", "dashboard": r"CPI|失業|利率|殖利率",
    "inflation": r"CPI|PCE|通膨|物價|目標", "labor": r"失業|就業|非農|初領", "rates": r"殖利率|利差|利率|曲線|降息|升息",
    "results": r"優於預期|驚喜|公布|財報", "reactions": r"股價|反應|財測", "upcoming": r"接下來|財報",
    "q_signals": r"綜合判斷", "q_rrg": r"輪動|象限|類股", "q_sectors": r"類股|指數", "q_factors": r"因子|風格",
    "q_deciles": r"動能", "q_leaders": r"動能", "q_laggards": r"動能", "q_breadth": r"200 日線|寬度|50 日線",
    "q_risk": r"風險偏好|防禦|資金", "q_vol": r"VIX|波動", "q_season": r"季節|月份",
    "st_score": r".", "st_price": r"技術面|均線|52 週|排列", "st_relative": r"大盤|類股|落後|領先",
    "st_longprice": r"長期|年以來|技術面", "st_pe": r"估值|本益比|折價", "st_metrics": r"估值|毛利|現金|營業利益",
    "st_years": r"營收|基本面|成長", "co_eps": r"EPS|財報|優於預期", "co_revenue": r"營收", "co_margins": r"毛利|利益率",
    "co_reaction": r"財報後|波動", "co_outlook": r"預估|下次財報", "st_analyst": r"分析師|目標價|評等|看多",
    "st_risk": r"風險|波動|回檔|Beta",
}
# 帶有判斷的句子（不是單純列數字）優先
_JUDGE = r"代表|顯示|意味|說明|更可能|屬於|可能|受限|偏|轉向|切換|不一致|背離|折價|壓縮|止穩|延長|風格|資金|避險"


def _clauses(text: str) -> list[str]:
    return [x.strip(" ；。") for x in re.split(r"(?<=[。；])", _clean(text)) if x.strip(" ；。")]


def _opinion_template(report: dict, sel: list[str]) -> tuple[str, str]:
    parts = dict(view_parts(report))
    pats = [_TOPIC[b] for b in sel if b in _TOPIC]
    pat = "|".join(f"(?:{x})" for x in pats) if pats else "."
    concl_cls = _clauses(parts.get("結論") or parts.get("解讀") or "")
    pool = concl_cls[1:] + _clauses(parts.get("分析", ""))
    hit = [c for c in pool if re.search(pat, c)]
    # 判斷句優先，再補數據句，最多 5 句、約 360 字
    hit = sorted(hit, key=lambda c: (not re.search(_JUDGE, c), pool.index(c)))
    out, n = [], 0
    for c in hit:
        if n + len(c) > 360 and out:
            break
        out.append(c)
        n += len(c)
    out.sort(key=pool.index)  # 依原本的論述順序
    analysis = "；".join(out) + "。" if out else _fit(parts.get("分析", ""), 360)
    # 總結：整體判斷（結論第一句）＋接下來觀察的條件（優先和勾選圖表有關的）
    lead = concl_cls[0] if concl_cls else ""
    watch = _clauses(parts.get("觀察", ""))
    w = [c for c in watch if re.search(pat, c)] or watch
    concl = (lead + "。" if lead else "")
    if w:
        concl += "接下來觀察：" + "；".join(w[:2]) + "。"
    return analysis, concl


def _summary_ai(report: dict, sel: list[str]) -> dict:
    import json

    import anthropic

    from .config import AI_MODEL
    kind = report.get("kind", "daily")
    items = [{"圖表": block_title(kind, b), "說明": _block_text(report, b)} for b in sel if b not in ("news",)]
    user = (f"以下是 {report['asof']}「{kind_label(kind)}」報告中，使用者勾選要放進貼文的圖表與說明：\n<charts>\n"
            f"{json.dumps(items, ensure_ascii=False)}\n</charts>\n\n"
            "請只根據這些內容寫三樣東西：\n"
            "1. points：發文用的重點摘要 3–5 點，每點 45 字以內，每點都要有具體數字；第一點是綜合判斷，指出這幾張圖之間是一致還是背離。\n"
            "2. analysis：觀點分析 150–300 字。不要重複列數字，要說明數字代表什麼、彼此如何印證或矛盾、背後可能的原因。\n"
            "3. conclusion：總結 60–120 字。一句話整體判斷，再寫接下來要觀察的 1–2 個具體條件（價位、數據或時間點）。\n"
            "不要提沒有勾選的內容，不給買賣建議，不預測價格。")
    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=AI_MODEL, max_tokens=2000,
        system="你是資深美股分析師，用台灣慣用的繁體中文寫作；漲跌一律附 ▲▼ 或正負號。",
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": {
            "type": "object", "additionalProperties": False, "required": ["points", "analysis", "conclusion"],
            "properties": {"points": {"type": "array", "items": {"type": "string"}},
                           "analysis": {"type": "string"}, "conclusion": {"type": "string"}}}}},
    )
    text = next(b.text for b in resp.content if b.type == "text")
    d = json.loads(text)
    return {"points": [p.strip() for p in d["points"] if p.strip()][:6], "analysis": d["analysis"].strip(),
            "conclusion": d["conclusion"].strip(), "mode": "claude"}


_AI_DOWN = {"until": 0.0, "error": ""}  # AI 失敗後 10 分鐘內不再嘗試（沒有憑證時每次要等很久）


def summarize(report: dict, block_ids: list[str], use_ai: bool = True) -> dict:
    """依勾選的積木整理重點摘要。AI 失敗（例如沒有憑證）時用範本。"""
    import time
    sel = [b for b in block_ids if b in BLOCK_MAP]
    if use_ai and time.time() >= _AI_DOWN["until"]:
        try:
            return _summary_ai(report, sel)
        except Exception as e:  # noqa: BLE001
            _AI_DOWN.update(until=time.time() + 600, error=f"{type(e).__name__}: {str(e)[:120]}")
    out = _summary_template(report, sel)
    if use_ai and _AI_DOWN["error"]:
        out["error"] = _AI_DOWN["error"]
    return out


def compose(report: dict, block_ids: list[str], platform: str, theme: str = "dark",
            card_size: str = "4:5", summary: list[str] | None = None, lang: str = "zh", recap: bool = True,
            analysis: str | None = None, conclusion: str | None = None) -> dict:
    brand = load_brand()
    ai = report["content"]
    date = report["asof"]
    kind = report.get("kind", "daily")
    label = kind_label(kind)
    day_dir = report_dir(date, kind)
    T = lambda bid: block_title(kind, bid)  # noqa: E731
    # 圖片語言：英文版用 dark_en / light_en（舊報告沒有英文圖時退回中文）
    en = lang == "en" and f"{theme}_en" in report["charts"]
    chart_paths = report["charts"].get(f"{theme}_en" if en else theme, {})
    card_key = f"{theme}_en" if en else theme
    sel = [b for b in block_ids if b in BLOCK_MAP]
    with_chart = [b for b in sel if b in chart_paths]
    rows, prev_date = key_data(report)
    headline = ai["headline"]
    summary = [x.strip() for x in (summary or []) if x and x.strip()]
    # 每篇貼文都有「觀點分析」與「總結」：工作台傳來的（可能手動改過）優先，沒有就依勾選的圖表自動產生
    if analysis is None or conclusion is None or not summary:
        auto = _summary_template(report, sel)
        summary = summary or auto["points"]
        analysis = auto["analysis"] if analysis is None else analysis
        conclusion = auto["conclusion"] if conclusion is None else conclusion
    parts = [(k, v.strip()) for k, v in (("觀點分析", analysis or ""), ("總結", conclusion or "")) if v and v.strip()]
    points = summary or ai.get("key_points", [])[:3]

    def card_for(bid: str, i: int, n: int) -> str:
        p = day_dir / "cards" / card_key / card_size.replace(":", "x") / f"{bid}.png"
        if en:  # 英文卡片：英文標題＋圖表，不放中文短評
            from . import i18n
            return cards.make_card(chart_paths[bid], i18n.tr(T(bid)), "", date, brand, theme, p, card_size,
                                   page=f"{i}/{n}", lang="en")
        return cards.make_card(chart_paths[bid], T(bid), _block_text(report, bid), date,
                               brand, theme, p, card_size, page=f"{i}/{n}")

    def cover() -> str:
        p = day_dir / "cards" / theme / card_size.replace(":", "x") / "cover.png"
        cover_pts = [re.sub(r"^[^｜]{1,14}｜", "", x) for x in points[:3]]  # 封面只放內容，去掉「圖表名｜」
        return cards.make_cover(headline, cover_pts, date, brand, theme, p, card_size,
                                tiles=report.get("cover_tiles"), label=label)

    def recap_card() -> list[str]:
        """總整理圖卡：以數據為主；英文圖片時出英文版。"""
        if not recap:
            return []
        lg = "en" if en else "zh"
        p = day_dir / "cards" / card_key / card_size.replace(":", "x") / "summary.png"
        data, pdate = key_data(report, n=15)
        ttl = short_headline(headline)
        if en:  # 中文標題機器換字不通順，英文版用「報告名稱：日期」
            from . import i18n
            ttl = f"{i18n.tr(label)}: {date}"
        return [cards.make_summary(ttl, data, conclusion or "", [T(b) for b in with_chart], date, label, brand,
                                   theme, p, card_size, prev_date=pdate, lang=lg)]

    title = f"【{label}｜{date[5:].replace('-', '/')}】{short_headline(headline)}"
    result: dict = {"platform": platform, "platform_name": PLATFORMS.get(platform, platform), "title": title}

    def slides() -> list[str]:
        """IG / Threads 輪播：中文＝封面＋圖卡＋總整理；英文＝圖卡＋總整理（封面是中文，不放）。最多 10 張。"""
        rc = recap_card()
        head = [] if en else [cover()]
        k = 10 - len(head) - len(rc)
        n = len(head) + min(len(with_chart), k) + len(rc)
        return head + [card_for(b, len(head) + i + 1, n) for i, b in enumerate(with_chart[:k])] + rc

    if platform == "ig":
        imgs = slides()
        result.update(text=_ig_caption(report, brand, title, points, parts, rows, prev_date,
                                       [T(b) for b in with_chart[:9]]), images=imgs)

    elif platform == "threads":
        imgs = slides()
        posts = _threads(report, brand, title, points, parts, rows, prev_date)
        result.update(text="\n\n━━━━━━\n\n".join(posts), parts=posts, images=imgs,
                      part_limit=LIMITS["threads"], part_measure="len")

    elif platform == "x":
        posts = _x_thread(report, brand, headline, label, date, points, parts, rows, prev_date)
        result.update(text="\n\n━━━━━━\n\n".join(posts), parts=posts,
                      images=(recap_card() + [chart_paths[b] for b in with_chart])[:4],
                      part_limit=LIMITS["x"], part_measure="x", x_len=max(_x_len(p) for p in posts))

    elif platform == "blog":
        md, imgs = _blog(report, brand, sel, chart_paths, title, points, parts, rows, prev_date)
        rc = recap_card()
        if rc:  # 總整理圖放在文章最前面
            head, _, rest = md.partition("\n\n")
            md = f"{head}\n\n![總整理](images/{Path(rc[0]).name})\n\n{rest}"
            imgs = rc + imgs
        result.update(text=md, images=imgs, html=_md_to_html(md))

    elif platform == "newsletter":
        rc = recap_card()
        h = _newsletter_html(report, sel, chart_paths, brand, theme, points, parts, rows, prev_date)
        if rc:  # 總整理圖放在電子報第一段之前
            tag = (f'<tr><td style="padding:16px 0 0"><img src="images/{Path(rc[0]).name}" width="600" alt="總整理" '
                   f'style="width:100%;max-width:600px;display:block"></td></tr>')
            i = h.find("<tr><td style=\"padding:24px 0 0\">")
            h = h[:i] + tag + h[i:] if i >= 0 else h
        result.update(text=_newsletter_plain(report, sel, points, parts, rows, prev_date, brand),
                      images=rc + [chart_paths[b] for b in with_chart], html=h)

    elif platform == "line":
        lines = [f"📈 {title}", ""] + [f"{i}. {p}" for i, p in enumerate(points, 1)] + [""]
        for k, v in parts:
            lines += [f"▍{k}", _fit(v, 260 if k == "觀點分析" else 200), ""]
        if rows:
            lines += ["▍關鍵數據"] + _data_lines(rows[:5], prev_date) + [""]
        lines += _footer(brand, report)
        result.update(text=_fit_lines(lines, LIMITS["line"]), images=recap_card() + [chart_paths[b] for b in with_chart])
    else:
        raise ValueError(f"未知平台：{platform}")
    result["checks"] = check(report, result)
    return result


def _fit_lines(lines: list[str], limit: int) -> str:
    text = "\n".join(lines)
    while len(text) > limit and len(lines) > 3:
        lines = lines[:-3] + lines[-2:]  # 從尾端前面的內容開始拿掉，保留來源與免責
        text = "\n".join(lines)
    return text[:limit]


# ── IG / FB ──────────────────────────────────────────────────────────

def _ig_caption(report, brand, title, points, parts, rows, prev_date, chart_titles) -> str:
    head = [title, ""] + [f"📌 重點摘要" if len(points) != 3 else "📌 三個重點"] + [f"{i}. {p}" for i, p in enumerate(points, 1)] + [""]
    icon = {"結論": "🔎", "分析": "📊", "觀察": "👀", "解讀": "🔎", "觀點分析": "📊", "總結": "✅"}
    budget = {"結論": 260, "分析": 520, "觀察": 300, "解讀": 700, "觀點分析": 520, "總結": 260}
    view = []
    for k, v in parts:
        view += [f"{icon.get(k, '▍')} {k}", _fit(v, budget.get(k, 300)), ""]
    data = []
    if rows:
        data = [f"📈 關鍵數據{'（較 ' + prev_date[5:].replace('-', '/') + '）' if prev_date else ''}"] + \
               _data_lines(rows, prev_date) + [""]
    charts = []
    if chart_titles:
        charts = [f"👉 往右滑看 {len(chart_titles)} 張圖表：" + "、".join(chart_titles), ""]
    tail = _footer(brand, report) + ["", _tags(brand, report)]
    # 超過 2200 字時，依序縮短：分析 → 數據 → 圖表清單
    for _ in range(6):
        text = "\n".join(head + view + data + charts + tail)
        if len(text) <= LIMITS["ig"]:
            return text
        if any(budget[k] > 200 for k in budget):
            budget = {k: max(160, int(b * 0.75)) for k, b in budget.items()}
            view = []
            for k, v in parts:
                view += [f"{icon.get(k, '▍')} {k}", _fit(v, budget.get(k, 300)), ""]
        elif len(data) > 4:
            data = data[:-2] + [""]
        else:
            charts = []
    return _fit("\n".join(head + view + data + tail), LIMITS["ig"])


# ── Threads / X 串文 ─────────────────────────────────────────────────

def _threads(report, brand, title, points, parts, rows, prev_date) -> list[str]:
    lim = LIMITS["threads"]
    first = "\n".join([title, ""] + [f"{i}. {p}" for i, p in enumerate(points, 1)] + ["", "🧵 完整分析往下看"])
    posts = [_fit(first, lim)]
    for k, v in parts:
        posts.append(_fit(f"【{k}】{v}", lim))
    if rows:
        posts.append(_fit("\n".join([f"📈 關鍵數據{'（較 ' + prev_date[5:].replace('-', '/') + '）' if prev_date else ''}"]
                                    + _data_lines(rows, prev_date)), lim))
    posts.append(_fit("\n".join(_footer(brand, report) + ["", _tags(brand, report, 3)]), lim))
    return posts


def _pack(text: str, lim: int, measure=len) -> list[str]:
    """把一段文字依句子切成多則，每則不超過 lim。"""
    out, cur = [], ""
    for piece in [x for x in re.split(r"(?<=[。；！？])", text) if x.strip()]:
        if measure(cur + piece) <= lim:
            cur += piece
            continue
        if cur:
            out.append(cur.strip())
        cur = piece if measure(piece) <= lim else _fit(piece, lim, measure)
    if cur:
        out.append(cur.strip())
    return [c[:-1] + "。" if c.endswith("；") else c for c in out]


def _x_thread(report, brand, headline, label, date, points, parts, rows, prev_date) -> list[str]:
    lim = LIMITS["x"] - 6  # 預留「1/5 」編號
    first = f"【{label}】{short_headline(headline)}\n"
    for pt in points:  # 放得下幾點就放幾點，不把一點切一半
        cand = first + f"\n・{pt}"
        if _x_len(cand) > lim:
            break
        first = cand
    posts = [_fit(first, lim, _x_len)]
    rest = points[len(first.split("\n・")) - 1:]
    if rest:  # 放不下的重點接在第二則
        posts += _pack("重點（續）｜" + "；".join(rest) + "。", lim, _x_len)
    for k, v in parts:
        posts += _pack(f"{k}｜{v}", lim, _x_len)
    if rows:
        posts.append(_fit("\n".join(["關鍵數據"] + [f"{r['name']} {r['cur']}" for r in rows[:5]]), lim, _x_len))
    tags = " ".join(_tags(brand, report).split()[:2])
    posts.append(_fit(f"{date} {label}｜資料來源：{SOURCES.get(base_kind(report.get('kind', 'daily')), '')}。"
                      f"非投資建議。{tags}", lim, _x_len))
    n = len(posts)
    return [f"{i}/{n} {p}" for i, p in enumerate(posts, 1)]


# ── 部落格 ───────────────────────────────────────────────────────────

def _blog(report, brand, sel, chart_paths, title, points, parts, rows, prev_date):
    kind = report.get("kind", "daily")
    T = lambda bid: block_title(kind, bid)  # noqa: E731
    md = [f"# {title}", "", f"> {brand.get('name', '')}｜資料日期 {report['asof']}｜{kind_label(kind)}", "",
          "## 重點摘要", ""] + [f"- {p}" for p in points] + [""]
    if parts:
        for k, v in parts:
            md += [f"## {k}", "", v, ""]
    if rows:
        md += [f"## 關鍵數據", ""]
        if prev_date:
            md += [f"| 指標 | {report['asof']} | {prev_date} | 變化 |", "|---|---:|---:|---:|"]
            md += [f"| {r['name']} | {r['cur']} | {r['old']} | {r['text']} |" for r in rows]
        else:
            md += [f"| 指標 | {report['asof']} |", "|---|---:|"] + [f"| {r['name']} | {r['cur']} |" for r in rows]
        md += [""]
    imgs = []
    n = 0
    for b in sel:
        if b in ("market_view", "news"):
            continue
        n += 1
        md += [f"## 圖表 {n}｜{T(b)}", ""]
        if b in chart_paths:
            imgs.append(chart_paths[b])
            md += [f"![{T(b)}](images/{Path(chart_paths[b]).name})", ""]
        t = _block_text(report, b)
        if t:
            md += [t, ""]
    if "news" in sel and report.get("news"):
        md += ["## 新聞來源", ""] + [f"- [{x['title']}]({x['link']})（{x['source']}）" for x in report["news"][:6]] + [""]
    md += ["---", f"資料來源：{SOURCES.get(base_kind(kind), '')}", "", f"*{brand.get('disclaimer', '')}*", "",
           _tags(brand, report)]
    return "\n".join(md), imgs


def export(report: dict, post: dict) -> Path:
    """把貼文存成資料夾（post.txt / post.html / images/）並壓成 zip，回傳 zip 路徑。"""
    folder = report_dir(report["asof"], report.get("kind", "daily")) / "posts" / post["platform"]
    if folder.exists():
        shutil.rmtree(folder)
    (folder / "images").mkdir(parents=True)
    (folder / "post.txt").write_text(post["text"], encoding="utf-8")
    for i, p in enumerate(post.get("parts") or [], 1):  # 串文：每一則各存一個檔，方便逐則貼上
        (folder / f"part_{i:02d}.txt").write_text(p, encoding="utf-8")
    for i, img in enumerate(post["images"], 1):
        shutil.copy(img, folder / "images" / f"{i:02d}_{Path(img).name}")
    if post.get("html"):
        h = post["html"]
        for i, img in enumerate(post["images"], 1):
            h = h.replace(f"images/{Path(img).name}", f"images/{i:02d}_{Path(img).name}")
        (folder / "post.html").write_text(h, encoding="utf-8")
    zip_path = shutil.make_archive(str(folder), "zip", folder)
    return Path(zip_path)


def _inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[(.+?)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


def _md_to_html(md: str) -> str:
    out, table, in_list = [], [], False

    def flush_table():
        if not table:
            return
        rows = [[c.strip() for c in r.strip("|").split("|")] for r in table if not re.match(r"^\|[-:| ]+\|$", r)]
        head, body = rows[0], rows[1:]
        cell = 'style="padding:6px 10px;border-bottom:1px solid #ddd;text-align:{}"'
        h = "".join(f"<th {cell.format('left' if i == 0 else 'right')}>{_inline(c)}</th>" for i, c in enumerate(head))
        b = "".join("<tr>" + "".join(f"<td {cell.format('left' if i == 0 else 'right')}>{_inline(c)}</td>"
                                     for i, c in enumerate(r)) + "</tr>" for r in body)
        out.append(f'<table style="border-collapse:collapse;width:100%"><tr>{h}</tr>{b}</table>')
        table.clear()

    for line in md.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush_table()
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("# "):
            out.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{_inline(line[2:])}</blockquote>")
        elif line.startswith("!["):
            alt, src = line[2:].split("](", 1)
            out.append(f'<p><img src="{src[:-1]}" alt="{html.escape(alt)}" style="max-width:100%"></p>')
        elif line == "---":
            out.append("<hr>")
        elif line.strip():
            t = line.strip()
            out.append(f"<p><em>{_inline(t.strip('*'))}</em></p>" if t.startswith("*") and not t.startswith("**")
                       else f"<p>{_inline(t)}</p>")
    flush_table()
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


# ── 電子報 ───────────────────────────────────────────────────────────

def _newsletter_plain(report, sel, points, parts, rows, prev_date, brand) -> str:
    T = lambda bid: block_title(report.get("kind", "daily"), bid)  # noqa: E731
    out = [report["content"]["headline"], ""] + [f"• {p}" for p in points] + [""]
    for k, v in parts:
        out += [f"【{k}】{v}", ""]
    if rows:
        out += ["關鍵數據"] + _data_lines(rows, prev_date) + [""]
    for b in sel:
        if b in ("market_view",):
            continue
        t = _block_text(report, b)
        if t:
            out += [T(b), t, ""]
    return "\n".join(out + _footer(brand, report))


def _newsletter_html(report, sel, chart_paths, brand, theme, points, parts, rows, prev_date) -> str:
    from .config import THEMES
    th = THEMES[theme]
    ai = report["content"]
    kind = report.get("kind", "daily")
    T = lambda bid: block_title(kind, bid)  # noqa: E731
    acc = brand.get("accent")
    sec = []
    if parts:
        cells = "".join(f'<tr><td style="padding:10px 0;border-top:1px solid {th["grid"]}"><strong style="color:{acc}">'
                        f'{html.escape(k)}</strong><div style="line-height:1.75;margin-top:4px">{html.escape(v)}</div></td></tr>'
                        for k, v in parts)
        sec.append(f'<tr><td style="padding:24px 0 0"><h2 style="font-size:18px;margin:0 0 8px">觀點分析與總結</h2>'
                   f'<table width="100%" cellpadding="0" cellspacing="0">{cells}</table></td></tr>')
    if rows:
        tr = "".join(f'<tr><td style="padding:7px 0;border-top:1px solid {th["grid"]}">{html.escape(r["name"])}</td>'
                     f'<td align="right" style="border-top:1px solid {th["grid"]}"><strong>{html.escape(r["cur"])}</strong></td>'
                     + (f'<td align="right" style="border-top:1px solid {th["grid"]};color:{th["muted"]}">{html.escape(r["text"])}</td>'
                        if prev_date else "") + "</tr>" for r in rows)
        sec.append(f'<tr><td style="padding:24px 0 0"><h2 style="font-size:18px;margin:0 0 8px">關鍵數據'
                   f'{"（較 " + prev_date + "）" if prev_date else ""}</h2>'
                   f'<table width="100%" cellpadding="0" cellspacing="0" style="font-size:15px">{tr}</table></td></tr>')
    n = 0
    for b in sel:
        if b in ("market_view", "news"):
            continue
        n += 1
        img = (f'<img src="images/{Path(chart_paths[b]).name}" width="600" style="width:100%;max-width:600px;display:block">'
               if b in chart_paths else "")
        txt = html.escape(_block_text(report, b)).replace("\n", "<br>")
        sec.append(f'<tr><td style="padding:28px 0 0"><div style="color:{acc};font-size:12px;font-weight:700">圖表 {n}</div>'
                   f'<h2 style="margin:2px 0 12px;font-size:18px">{html.escape(T(b))}</h2>{img}'
                   f'<p style="line-height:1.75;margin:12px 0 0">{txt}</p></td></tr>')
    pts = "".join(f"<li style='margin:6px 0'>{html.escape(p)}</li>" for p in points)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(ai['headline'])}</title></head>
<body style="margin:0;background:{th['bg']};color:{th['text']};font-family:'Microsoft JhengHei','PingFang TC',sans-serif">
<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">
<table width="640" cellpadding="0" cellspacing="0" style="max-width:640px;padding:24px">
<tr><td style="border-top:4px solid {acc};padding-top:20px">
<div style="color:{th['muted']};font-size:13px">{html.escape(brand.get('name', ''))}｜{report['asof']} {kind_label(kind)}</div>
<h1 style="font-size:26px;line-height:1.4;margin:8px 0 14px">{html.escape(ai['headline'])}</h1>
<ul style="padding-left:20px;line-height:1.6;margin:0">{pts}</ul></td></tr>
{''.join(sec)}
<tr><td style="padding-top:32px;color:{th['muted']};font-size:12px;line-height:1.7">
資料來源：{html.escape(SOURCES.get(base_kind(kind), ''))}<br>{html.escape(brand.get('disclaimer', ''))}</td></tr>
</table></td></tr></table></body></html>"""


# ── 發文前檢查 ───────────────────────────────────────────────────────

def check(report: dict, post: dict) -> list[dict]:
    """回傳 [{'level': 'error'|'warn'|'ok', 'msg': …}]。error＝發出去會出問題；warn＝建議再看一下。"""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    out = []
    text = post.get("text", "")
    plat = post["platform"]
    if TEMPLATE_NOTE.search(text) or "Claude API" in text:
        out.append({"level": "error", "msg": "貼文含有「範本模式」提示文字"})
    if report["meta"].get("mode") == "template":
        out.append({"level": "warn", "msg": "文字為範本模式（規則產生），發布前建議潤飾成自己的語氣"})
    bad = sorted({m for m in re.findall(r"待確認|待公布|(?<![A-Za-z])(?:None|nan|NaN|null)(?![A-Za-z])", text)})
    if bad:
        out.append({"level": "warn", "msg": "內容有尚未取得的數值：" + "、".join(bad)})
    # 數據是否最新（只看盤後、量化：用美東時間推算最近一個收盤日，不含假日）
    if base_kind(report.get("kind", "")) in ("daily", "quant"):
        now = datetime.now(ZoneInfo("America/New_York"))
        d = now.date() if (now.hour, now.minute) >= (16, 15) else now.date() - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        if report["asof"] < d.isoformat():
            out.append({"level": "warn", "msg": f"資料日期 {report['asof']}，最近收盤日可能是 {d.isoformat()}（遇假日除外）"})
    from . import validate  # 資料驗證：只列出有問題的項目；全部通過時給一行 ok
    vc = validate.run(report.get("kind", "daily"), report["snapshot"])
    bad = [c for c in vc if c["level"] != "ok"]
    for c in bad:
        out.append({"level": c["level"], "msg": f"資料驗證｜{c['area']}：{c['msg']}"})
    if vc and not bad:
        out.append({"level": "ok", "msg": f"資料驗證 {len(vc)} 項全部通過"})
    if report["snapshot"].get("backfill"):
        out.append({"level": "warn", "msg": "這是歷史回補的報告，沒有當日新聞"})
    lim = LIMITS.get(plat)
    if post.get("parts"):
        meas = _x_len if plat == "x" else len
        over = [i for i, p in enumerate(post["parts"], 1) if meas(p) > post.get("part_limit", lim)]
        out.append({"level": "error", "msg": f"第 {'、'.join(map(str, over))} 則超過字數上限"} if over
                   else {"level": "ok", "msg": f"共 {len(post['parts'])} 則，每則都在 {post.get('part_limit', lim)} 字以內"})
    elif lim:
        out.append({"level": "error", "msg": f"超過 {lim} 字上限（{len(text)} 字）"} if len(text) > lim
                   else {"level": "ok", "msg": f"{len(text)} / {lim} 字"})
    n_img = len(post.get("images", []))
    if plat in ("ig", "threads") and n_img > 10:
        out.append({"level": "error", "msg": f"圖片 {n_img} 張，超過 10 張上限"})
    if n_img == 0 and plat not in ("newsletter",):
        out.append({"level": "warn", "msg": "沒有圖片：勾選有圖表的積木"})
    if load_brand().get("disclaimer", "") and load_brand()["disclaimer"] not in text and "非投資建議" not in text:
        out.append({"level": "warn", "msg": "沒有免責聲明"})
    if not any(c["level"] in ("error", "warn") for c in out):
        out.append({"level": "ok", "msg": "檢查通過，可以發布"})
    return out
