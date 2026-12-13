"""新聞分析（不需 AI）：過濾非財經新聞、主題分類、找出被點名的個股並對照當天股價、標題情緒分數。

標題多為英文（CNBC、MarketWatch、Nasdaq…），用關鍵字規則判斷；結果會附在每則新聞上，
並彙整成 snapshot["news_an"] 給圖表與文字用。
"""
from __future__ import annotations

import re
from collections import Counter

# 主題：一則新聞可以屬於多個主題，第一個符合的當主要主題
TOPICS: list[tuple[str, str]] = [
    ("聯準會與利率", r"\bfed\b|federal reserve|powell|\brate (cut|hike)|interest rate|treasur|\byields?\b|fomc|\bbonds?\b|mortgage rate"),
    ("經濟數據", r"inflation|\bcpi\b|\bppi\b|\bpce\b|jobs report|payroll|jobless|unemployment|\bgdp\b|retail sales|consumer (confidence|sentiment)|\bpmi\b|housing starts|home sales|recession|economy|economic"),
    ("財報與財測", r"earnings|quarterly|\bresults\b|revenue|guidance|outlook|forecast|\bprofit|\beps\b|beats?\b|miss(es|ed)?\b|\bq[1-4]\b"),
    ("AI 與科技", r"\bai\b|artificial intelligence|\bchips?\b|semiconductor|data cent(er|re)|\bcloud\b|software|openai|\bllm\b|robot|quantum|\btech\b|technology"),
    ("能源與原物料", r"\boil\b|crude|opec|natural gas|\benergy\b|\bgold\b|silver|copper|commodit|lithium|uranium"),
    ("政策與地緣政治", r"tariff|trade (war|deal|talks)|\bchina\b|sanction|white house|trump|biden|congress|senate|election|\bwar\b|ukraine|russia|israel|iran|regulat|antitrust|lawsuit|\bsec\b|\bftc\b|\bdoj\b|government|shutdown|policy"),
    ("併購與 IPO", r"acqui|merger|\bdeal\b|buyout|takeover|\bipo\b|spin-?off|\bstake\b|to buy\b|bid for"),
    ("加密貨幣", r"bitcoin|crypto|ethereum|stablecoin|coinbase|blockchain"),
    ("消費與零售", r"retail|consumer|shopper|holiday sales|restaurant|travel|airline|e-commerce"),
    ("醫療與製藥", r"\bdrug|pharma|biotech|\bfda\b|vaccine|obesity|glp-1|clinical|healthcare|health care"),
    ("金融與銀行", r"\bbanks?\b|banking|lender|credit|loan|insur|private equity|hedge fund|asset manag"),
]
_TOPIC_RE = [(name, re.compile(rx, re.I)) for name, rx in TOPICS]

# 跟股市無關的生活、理財專欄等，沒有命中任何主題或個股時就剔除
_OFFTOPIC = re.compile(
    r"my (husband|wife|mother|father|mom|dad|son|daughter|sister|brother|partner|family|kids?)|grandmother|grandfather|"
    r"inheritance|\bwill\b.*(estate|grand)|should i\b|dear |advice column|horoscope|recipe|celebrity|wedding|divorce|"
    r"\bnfl\b|\bnba\b|\bmlb\b|world cup|mansion|covid|variant|flu season|dating|romance", re.I)
_MARKET = re.compile(r"stocks?\b|shares?\b|\bmarkets?\b|s&p|\bdow\b|nasdaq|investor|wall street|rally|sell-?off|index|etf|futures", re.I)

# 情緒字典（標題常用字；財經語境）
_POS = re.compile(
    r"\b(surg\w*|soar\w*|jump\w*|rall\w*|gain\w*|rise[sn]?|rising|climb\w*|beat[s]?|record high|tops?\b|upgrade\w*|boost\w*|"
    r"strong\w*|outperform\w*|bullish|rebound\w*|recover\w*|optimis\w*|win[s]?\b|approv\w*|expand\w*|raise[sd]? (guidance|forecast|outlook|dividend)|"
    r"best|higher|growth|profit(s|able)?\b|breakthrough|buyback)", re.I)
_NEG = re.compile(
    r"\b(tumbl\w*|plung\w*|sink\w*|sank|slump\w*|fall\w*|fell|drop\w*|slid\w*|slide|declin\w*|miss(es|ed)?\b|cut[s]?\b|downgrade\w*|"
    r"weak\w*|warn\w*|fear\w*|worr\w*|crash\w*|loss(es)?\b|lawsuit|probe|investigat\w*|recall\w*|layoff\w*|job cuts|recession|"
    r"bearish|selloff|sell-off|slow\w*|lower|risk[s]?\b|concern\w*|cyber|hack\w*|bankrupt\w*|default\w*|delay\w*|halt\w*|tariff\w*|"
    r"worst|lowest|underperform\w*|disappoint\w*|struggl\w*|pressure)", re.I)

# 公司名第一個字太常見、會誤判的不單獨比對（仍可用全名比對）
_COMMON = {
    "target", "ball", "block", "align", "waters", "progressive", "public", "booking", "live", "news", "monster", "universal",
    "united", "american", "general", "first", "national", "international", "global", "digital", "southern", "ross", "arch",
    "best", "cardinal", "regions", "state", "health", "essex", "avery", "simon", "american", "eastman", "dominion", "republic",
    "fair", "match", "intuitive", "expedia", "equity", "realty", "advanced", "applied", "analog", "motorola", "texas", "west",
    "western", "north", "northern", "pacific", "atlantic", "zebra", "keysight", "trade", "insight", "fortive", "masco", "lamb",
    "axon", "ecolab", "edison", "entergy", "xcel", "consolidated", "constellation", "deckers", "williams", "jacobs", "baker",
    "cooper", "johnson", "smith", "parker", "carrier", "tapestry", "paramount", "warner", "comcast", "fox", "copart", "ralph",
    "super", "las", "royal", "carnival", "norwegian", "marathon", "devon", "diamondback", "hess", "apa", "coterra", "henry",
    "church", "hormel", "kellanova", "conagra", "campbell", "hershey", "mondelez", "kraft", "tyson", "estee", "clorox", "colgate",
    "church", "procter", "kimberly", "sherwin", "ppg", "dow", "linde", "air", "crown", "packaging", "international", "steel",
    "nucor", "freeport", "newmont", "martin", "vulcan", "mohawk", "lennar", "pulte", "nvr", "home", "lowe's", "dollar", "tractor",
    "genuine", "autozone", "o'reilly", "carmax", "ford", "general", "aptiv", "borgwarner", "tesla", "rocket", "quanta",
    "solventum", "veralto", "vistra", "everest", "loews", "corpay", "builders", "smurfit", "ventas", "welltower",
}
# 常見的簡稱、舊名（Wikipedia 名稱比對不到的）
_ALIASES = {
    "Google": "GOOGL", "Alphabet": "GOOGL", "Facebook": "META", "Meta": "META", "Nvidia": "NVDA", "Tesla": "TSLA",
    "Apple": "AAPL", "Microsoft": "MSFT", "Amazon": "AMZN", "Netflix": "NFLX", "Broadcom": "AVGO", "JPMorgan": "JPM",
    "Berkshire": "BRK-B", "Lilly": "LLY", "Eli Lilly": "LLY", "Walmart": "WMT", "Costco": "COST", "Exxon": "XOM",
    "ExxonMobil": "XOM", "Chevron": "CVX", "Boeing": "BA", "Intel": "INTC", "AMD": "AMD", "Oracle": "ORCL",
    "Salesforce": "CRM", "Disney": "DIS", "Coca-Cola": "KO", "Coke": "KO", "PepsiCo": "PEP", "Pepsi": "PEP",
    "McDonald's": "MCD", "Starbucks": "SBUX", "Nike": "NKE", "UnitedHealth": "UNH", "Goldman": "GS",
    "Goldman Sachs": "GS", "Morgan Stanley": "MS", "Bank of America": "BAC", "Wells Fargo": "WFC", "Citigroup": "C",
    "Citi": "C", "Palantir": "PLTR", "Micron": "MU", "Qualcomm": "QCOM", "Adobe": "ADBE", "IBM": "IBM", "Cisco": "CSCO",
    "Uber": "UBER", "Airbnb": "ABNB", "PayPal": "PYPL", "Visa": "V", "Mastercard": "MA", "Home Depot": "HD",
    "Target Corp": "TGT", "Target's": "TGT", "CrowdStrike": "CRWD", "Super Micro": "SMCI", "Johnson & Johnson": "JNJ",
    "J&J": "JNJ", "Pfizer": "PFE", "Merck": "MRK", "AbbVie": "ABBV", "Moderna": "MRNA", "Caterpillar": "CAT",
    "Ford": "F", "General Motors": "GM", "GM": "GM", "Delta": "DAL", "FedEx": "FDX", "UPS": "UPS", "AT&T": "T",
    "Verizon": "VZ", "T-Mobile": "TMUS", "Comcast": "CMCSA", "Warner Bros": "WBD", "Dell": "DELL", "HP": "HPQ",
    "Texas Instruments": "TXN", "Applied Materials": "AMAT", "Lam Research": "LRCX", "ServiceNow": "NOW",
    "Workday": "WDAY", "Intuit": "INTU", "Lowe's": "LOW", "Dollar General": "DG", "Dollar Tree": "DLTR",
    "Principal Financial": "PFG", "Dow Inc": "DOW", "Ball Corp": "BALL", "Charles Schwab": "SCHW", "Schwab": "SCHW", "BlackRock": "BLK", "Coinbase": "COIN",
}
_SUFFIX = re.compile(r"[,.]?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.?|Holdings?|Group|plc|Ltd\.?|"
                     r"Limited|N\.V\.|S\.A\.|L\.P\.|\(The\)|Class [A-C])$", re.I)
_TICKER_TAG = re.compile(r"\((?:NASDAQ|NYSE|NYSEARCA|AMEX|Nasdaq|NYSE American)\s*:\s*([A-Z.\-]{1,6})\)|\$([A-Z]{1,5})\b")


def _norm(name: str) -> str:
    n = name.strip()
    for _ in range(3):
        n = _SUFFIX.sub("", n).strip()
    return re.sub(r"^The\s+", "", n)


def _name_index(cons) -> list[tuple[re.Pattern, str]]:
    """S&P 500 公司名 → 代號的比對規則：全名、獨特的第一個字、常見簡稱。長的先比，避免短名誤中。"""
    keys: dict[str, str] = {}
    firsts = Counter()
    rows = [(r["ticker"], _norm(str(r["name"]))) for _, r in cons.iterrows()] if cons is not None and len(cons) else []
    for _, n in rows:
        firsts[n.split()[0].lower()] += 1
    for t, n in rows:
        if " " in n or n.lower() not in _COMMON:  # 只有一個常見字的公司名（Dow、Target、Ball）不單獨比對
            keys[n] = t
        f = n.split()[0]
        if firsts[f.lower()] == 1 and f.lower() not in _COMMON and re.fullmatch(r"[A-Za-z][A-Za-z\-]{3,}", f):
            keys.setdefault(f, t)
    keys.update(_ALIASES)
    out = []
    for k in sorted(keys, key=len, reverse=True):
        out.append((re.compile(r"(?<![\w&])" + re.escape(k) + r"(?:'s|’s)?(?![\w&])"), keys[k]))
    return out


_INDEX_CACHE: list | None = None


def _index():
    global _INDEX_CACHE
    if _INDEX_CACHE is None:
        try:
            from .market import sp500_constituents
            _INDEX_CACHE = _name_index(sp500_constituents(companies_only=False))
        except Exception:  # noqa: BLE001  拿不到成分股就只用簡稱表
            _INDEX_CACHE = _name_index(None)
    return _INDEX_CACHE


def tickers_in(title: str, valid: set | None = None) -> list[str]:
    found: list[str] = []
    for m in _TICKER_TAG.finditer(title):
        t = (m.group(1) or m.group(2)).replace(".", "-")
        if t not in found and (valid is None or t in valid):
            found.append(t)
    text = title
    for rx, t in _index():
        if rx.search(text):
            if t not in found:
                found.append(t)
            text = rx.sub(" ", text)  # 已比對到的字拿掉，避免 "Bank of America" 又中 "America"
    return found


def sentiment(title: str) -> int:
    """標題情緒：正面字數 − 負面字數，限制在 −2～+2。"""
    s = len(_POS.findall(title)) - len(_NEG.findall(title))
    return max(-2, min(2, s))


def analyze(headlines: list[dict], moves: dict | None = None, focus: str | None = None) -> dict:
    """在每則新聞加上 topic / topics / tickers / sent，並回傳彙整（主題分布、情緒、被點名的個股）。
    moves：{代號: 當日漲跌%}；focus：個股分析的主角代號（會排在點名清單最前面）。"""
    moves = moves or {}
    kept, dropped = [], 0
    for h in headlines:
        title = h.get("title", "")
        # 主題先看標題；標題看不出來才看摘要
        topics = [name for name, rx in _TOPIC_RE if rx.search(title)] or \
                 [name for name, rx in _TOPIC_RE if rx.search(h.get("summary", "")[:200])]
        tick = tickers_in(title)
        if focus and focus not in tick and re.search(re.escape(focus), title, re.I):
            tick.insert(0, focus)
        relevant = bool(topics or tick or _MARKET.search(title)) and not (_OFFTOPIC.search(title) and not tick)
        h["relevant"] = relevant
        if not relevant:
            dropped += 1
            continue
        h["topics"] = topics
        h["topic"] = topics[0] if topics else "市場動態"
        h["sent"] = sentiment(title)
        h["tickers"] = [{"t": t, "pct": moves.get(t)} for t in tick]
        kept.append(h)

    topic_n = Counter()
    topic_sent: dict[str, list[int]] = {}
    for h in kept:
        topic_n[h["topic"]] += 1
        topic_sent.setdefault(h["topic"], [0, 0, 0])
        topic_sent[h["topic"]][0 if h["sent"] > 0 else 2 if h["sent"] < 0 else 1] += 1
    pos = sum(1 for h in kept if h["sent"] > 0)
    neg = sum(1 for h in kept if h["sent"] < 0)
    score = round((pos - neg) / len(kept) * 100) if kept else 0

    named: dict[str, dict] = {}
    for h in kept:
        for x in h["tickers"]:
            d = named.setdefault(x["t"], {"t": x["t"], "pct": x["pct"], "n": 0, "sent": 0, "title": h["title"]})
            d["n"] += 1
            d["sent"] += h["sent"]
    mentions = sorted(named.values(), key=lambda d: (d["t"] != focus, -(abs(d["pct"]) if d["pct"] is not None else -1), -d["n"]))
    return {
        "total": len(headlines), "kept": len(kept), "dropped": dropped,
        "topics": [{"name": k, "n": v, "pos": topic_sent[k][0], "neu": topic_sent[k][1], "neg": topic_sent[k][2]}
                   for k, v in topic_n.most_common()],
        "pos": pos, "neg": neg, "neu": len(kept) - pos - neg, "score": score,
        "mentions": mentions[:12],
        "top": sorted(kept, key=lambda h: (-abs(h["sent"]), -len(h["tickers"])))[:6],
    }


def mood(score: int) -> str:
    return "偏正面" if score >= 15 else "偏負面" if score <= -15 else "中性"
