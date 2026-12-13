"""全域設定：標的清單、路徑、配色、品牌。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
BRAND_FILE = ROOT / "config" / "brand.json"
DB_PATH = DATA_DIR / "quantpost.db"

for _d in (DATA_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ── 標的 ────────────────────────────────────────────────────────────
INDICES = {
    "^GSPC": ("S&P 500", "標普500"),
    "^IXIC": ("Nasdaq", "那斯達克"),
    "^DJI": ("Dow Jones", "道瓊"),
    "^RUT": ("Russell 2000", "羅素2000"),
}

SECTORS = {
    "XLK": "科技", "XLC": "通訊服務", "XLY": "非必需消費", "XLF": "金融",
    "XLV": "醫療保健", "XLI": "工業", "XLE": "能源", "XLB": "原物料",
    "XLP": "必需消費", "XLU": "公用事業", "XLRE": "房地產",
}

MAG7 = {
    "AAPL": "蘋果", "MSFT": "微軟", "NVDA": "輝達", "GOOGL": "Alphabet",
    "AMZN": "亞馬遜", "META": "Meta", "TSLA": "特斯拉",
}

# 跨資產：(名稱, 單位/格式, 是否以「點數」表示變化)
CROSS_ASSET = {
    "^VIX": ("VIX 恐慌指數", "{:.2f}", "pt"),
    "^TNX": ("美10年期公債殖利率", "{:.2f}%", "bp"),
    "DX-Y.NYB": ("美元指數 DXY", "{:.2f}", "pct"),
    "CL=F": ("WTI 原油", "${:.2f}", "pct"),
    "GC=F": ("黃金", "${:,.0f}", "pct"),
    "BTC-USD": ("比特幣", "${:,.0f}", "pct"),
}

NEWS_FEEDS = [
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("CNBC 市場", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("CNBC 經濟", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("CNBC 科技", "https://www.cnbc.com/id/19854910/device/rss/rss.html"),
    ("CNBC 財報", "https://www.cnbc.com/id/15839135/device/rss/rss.html"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("MarketWatch 市場", "https://feeds.content.dowjones.io/public/rss/mw_marketpulse"),
    ("Nasdaq", "https://www.nasdaq.com/feed/rssoutbound?category=Markets"),
    ("Seeking Alpha", "https://seekingalpha.com/market_currents.xml"),
    ("Investing.com", "https://www.investing.com/rss/news_25.rss"),
    ("Benzinga", "https://www.benzinga.com/feed"),
    ("聯準會", "https://www.federalreserve.gov/feeds/press_all.xml"),
]

# ── 配色（綠漲紅跌；來源：dataviz 參考調色盤，status good / critical） ──
THEMES = {
    "dark": {
        "bg": "#191919", "panel": "#222222", "text": "#efefef", "muted": "#9c9c9c",
        "grid": "#333333", "up": "#0aac23", "down": "#eb6263", "flat": "#9c9c9c",
        "series": ["#338ced", "#e76624", "#00a888", "#d28e05"],
    },
    "light": {
        "bg": "#ffffff", "panel": "#f6f6f6", "text": "#191919", "muted": "#666666",
        "grid": "#e6e6e6", "up": "#008a17", "down": "#dc3c3d", "flat": "#9c9c9c",
        "series": ["#257de0", "#f47230", "#00b894", "#f2a600"],
    },
}

def _font(env: str, win: str, linux: str) -> str:
    """字型：環境變數優先；Windows 用微軟正黑體；GitHub（Linux）用專案 fonts/ 裡的思源黑體繁中。"""
    import os
    for p in (os.environ.get(env), win, str(ROOT / "fonts" / linux)):
        if p and Path(p).exists():
            return p
    return win


FONT_REGULAR = _font("QP_FONT_REGULAR", "C:/Windows/Fonts/msjh.ttc", "NotoSansTC-Regular.otf")
FONT_BOLD = _font("QP_FONT_BOLD", "C:/Windows/Fonts/msjhbd.ttc", "NotoSansTC-Bold.otf")

DEFAULT_BRAND = {
    "name": "美股量化日報",
    "handle": "@your_handle",
    "watermark": "美股量化日報",
    "accent": "#338ced",
    "logo": "",  # 可填入 PNG 路徑，例如 config/logo.png
    "hashtags": ["美股", "美股盤後", "投資", "量化分析", "SP500", "Nasdaq"],
    "disclaimer": "本內容僅為數據整理與市場觀察，不構成任何投資建議。",
}

AI_MODEL = "claude-opus-5-5"

# 報告種類：key -> 顯示名稱
KINDS = {"daily": "美股盤後", "macro": "總經週報", "earnings": "財報週報", "company": "個股分析", "quant": "量化週報"}

# 財報週報只收市值至少這麼大的公司（美元）
EARNINGS_MIN_CAP = 20e9


def base_kind(slug: str) -> str:
    """報告的資料夾名稱（slug）→ 種類。個股財報的 slug 是 company_<代號>，例如 company_NVDA。"""
    return slug.split("_", 1)[0]


def kind_label(slug: str) -> str:
    base = base_kind(slug)
    if base == "company" and "_" in slug:
        return f"{slug.split('_', 1)[1]} 個股分析"
    return KINDS.get(base, "")


def report_dir(date: str, kind: str) -> Path:
    return OUTPUT_DIR / date / kind


def load_brand() -> dict:
    brand = dict(DEFAULT_BRAND)
    if BRAND_FILE.exists():
        brand.update(json.loads(BRAND_FILE.read_text(encoding="utf-8")))
    return brand
