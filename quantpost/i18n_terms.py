"""圖表英文版對照表：EXACT（整句）→ PATTERNS（句型，依序套用）→ TERMS（詞彙，長的先換）。

補新詞：執行 i18n 收集（見 i18n.py 的 MISSING），把還是中文的字串加進來即可。
"""
import re


def _ord(n: str) -> str:
    k = int(n)
    suf = "th" if 10 <= k % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(k % 10, "th")
    return f"{k}{suf}"


def _yi(m) -> str:  # 億 → B（十億）
    v = float(m.group(1).replace(",", "")) / 10
    return f"{v:,.1f}B" if abs(v) < 100 else f"{v:,.0f}B"


def _zhao(m) -> str:  # 兆 → T
    return f"{float(m.group(1).replace(',', '')):,.2f}T"


_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_WD = {"一": "Mon", "二": "Tue", "三": "Wed", "四": "Thu", "五": "Fri", "六": "Sat", "日": "Sun"}

EXACT: dict[str, str] = {
    "標普500  S&P 500": "S&P 500", "那斯達克  Nasdaq": "Nasdaq", "道瓊  Dow Jones": "Dow Jones",
    "羅素2000  Russell 2000": "Russell 2000",
    "站上 200 日線": "Above 200-day MA", "站上 50 日線": "Above 50-day MA", "跌破 50 日線": "Below 50-day MA",
    "50 日線在 200 日線之上": "50-day MA above 200-day", "200日線": "200-day MA",
    "EPS 為調整後；股價反應＝財報後第一個交易日漲跌幅": "Adjusted EPS; reaction = next-session price change",
    "「本季」指尚未公布的這一季": "\"Current Qtr\" = the quarter not yet reported",
    "上層股價、下層估值比率共用時間軸；比率越低代表相對獲利或營收越便宜":
        "Top: price; below: valuation multiples on the same timeline. Lower = cheaper vs earnings or sales",
    "以首日 = 100 標準化，便於比較相對強弱": "Rebased to 100 on day one to compare relative strength",
    "估值看「貴不貴」，體質看「撐不撐得住」｜近四季（TTM）數字":
        "Valuation: is it expensive? Health: can it hold up? | Trailing four quarters (TTM)",
    "依 12-1 動能把成分股分成 10 組，看分組之後各組的平均報酬｜價差為正＝動能延續，為負＝動能反轉":
        "Constituents sorted into deciles by 12-1 momentum; average return after sorting | "
        "positive spread = momentum persists, negative = reversal",
    "依會計季度結束月份；斜線為分析師對下一季的平均預估": "By fiscal quarter-end month; hatched = consensus for next quarter",
    "依會計季度結束月份｜最新一季的財報表尚未更新（通常晚幾天）":
        "By fiscal quarter-end month | latest quarter's statements not filed yet (usually a few days later)",
    "判斷依常用門檻自動產生，描述現況，不是買賣建議":
        "Verdicts use common rule-of-thumb thresholds; descriptive only, not investment advice",
    "門檻為常用經驗值；訊號描述現況，不是買賣建議":
        "Thresholds are common rules of thumb; signals describe conditions, not investment advice",
    "基金利率為年底值，殖利率為全年平均；* 今年以來": "Fed funds = year-end; yields = annual average; * year to date",
    "年度數字為全年平均；* 今年以來": "Annual figures are yearly averages; * year to date",
    "失業率為全年平均；新增就業為全年合計": "Unemployment = annual average; payrolls = annual total",
    "年增率；虛線為聯準會 2% 目標（以 PCE 衡量）": "Year over year; dashed = Fed 2% target (PCE-based)",
    "綠＝上漲、紅＝下跌，顏色越深幅度越大（各欄分開比較）":
        "Green = up, red = down; darker = larger move (each column scaled separately)",
    "聯邦基金利率上限（2008 年底起）vs. 2 年、10 年期公債殖利率（月底值）":
        "Fed funds upper bound (since late 2008) vs 2Y and 10Y Treasury yields (month-end)",
    "虛線為 10 年中位數；灰底為經濟衰退期": "Dashed = 10-year median; shaded = recessions",
    "過去 7 天已公布的高影響數據；市場反應為公布當天收盤變化":
        "High-impact releases in the past 7 days; reaction = close-to-close change on release day",
    "風險調整＝12-1 報酬 ÷ 年化波動；12-1＝過去 12 個月報酬扣掉最近 1 個月":
        "Risk-adjusted = 12-1 return ÷ annualized volatility; 12-1 = past 12 months excluding the latest month",
    "盤前≈台灣當天晚上，盤後≈台灣隔天清晨": "BMO ≈ evening in Taiwan; AMC ≈ next morning in Taiwan",
    "相對動能（4 週變化）→ 越上越在加速": "Relative momentum (4-week change) → higher = accelerating",
    "相對強弱（類股 ÷ SPY，相對 10 週均值）→ 越右越強": "Relative strength (sector ÷ SPY vs 10-week avg) → right = stronger",
    "●● 高影響　● 中影響": "●● High impact   ● Medium impact",
    "利率、美元、商品、加密貨幣": "Rates, dollar, commodities, crypto",
    "動能延續，強者恆強": "Momentum persists: winners keep winning",
    "TTM＝近四季合計（GAAP）": "TTM = sum of last four quarters (GAAP)",
    "GAAP 財報數字，依會計季度結束月份": "GAAP figures, by fiscal quarter-end month",
    "信用↓、消費↓、風格↓、景氣↓（近 20 日）": "Credit ↓  Consumer ↓  Style ↓  Cycle ↓ (20 days)",
}

PATTERNS: list = [(re.compile(p), r) for p, r in [
    # 公司標題
    (r"^(\S+) (.+?)：個股體檢$", r"\1 \2: Stock Checkup"),
    # 數字單位
    (r"市值 (\d+) 億美元以上", lambda m: f"mkt cap ≥ ${int(m.group(1)) // 10}B"),
    (r"(-?[\d,]+(?:\.\d+)?) ?兆", _zhao),
    (r"(-?[\d,]+(?:\.\d+)?) ?億", _yi),
    (r"(\d[\d,]*(?:\.\d+)?) ?倍", r"\1x"),
    (r"位於過去一年第 (\d+) 百分位", lambda m: f"at the {_ord(m.group(1))} percentile of the past year"),
    (r"一年第 (\d+) 百分位", lambda m: f"{_ord(m.group(1))} pctl of past year"),
    (r"處於近年 (\d+)% 分位", lambda m: f"{_ord(m.group(1))} percentile of recent years"),
    (r"(\d+)% 分位", lambda m: f"{_ord(m.group(1))} pctl"),
    # 日期：月份、星期
    (r"^0?(\d{1,2}) ?月$", lambda m: _MON[int(m.group(1)) - 1]),
    (r"(\d{1,2}) 月平均", lambda m: f"{_MON[int(m.group(1)) - 1]} avg"),
    (r"(?<![一-鿿])([一二三四五六日]) (\d{1,2}/\d{1,2})", lambda m: f"{_WD[m.group(1)]} {m.group(2)}"),
    # 句型
    (r"(\d{4}) 年以來各月平均報酬與上漲機率（藍色為本月與下個月）",
     r"Avg return & hit rate by month since \1 (blue = this & next month)"),
    (r"近 (\d+) 日新高 (\d+)、新低 (\d+) 檔次", r"\1D: \2 new highs, \3 new lows"),
    (r"近 (\d+) 日淨新高", r"\1D net new highs"),
    (r"成分股 (\d+) 家（以公司計）", r"\1 constituents (one per company)"),
    (r"成分股 (\d+) 檔", r"\1 constituents"),
    (r"▲ 上漲 (\d+) [家檔]", r"▲ \1 advancing"),
    (r"下跌 (\d+) [家檔] ▼", r"\1 declining ▼"),
    (r"■ 平盤 (\d+) [家檔]", r"■ \1 unchanged"),
    (r"(信用|消費|風格|景氣)([↑↓])", lambda m: {"信用": "Credit", "消費": "Consumer", "風格": "Style", "景氣": "Cycle"}[m.group(1)] + " " + m.group(2)),
    (r"前 10% 以(.+?) 家最多", r"top decile led by \1"),
    (r"(\d+) 家公布", r"\1 reported"),
    (r"(\d+) 家 EPS 優於預期", r"\1 beat EPS estimates"),
    (r"市值 (\S+) 以上", r"mkt cap ≥ \1"),
    (r"▲ 上漲 (\d+) 家", r"▲ \1 advancing"),
    (r"下跌 (\d+) 家 ▼", r"\1 declining ▼"),
    (r"新高 (\d+)、新低 (\d+) 檔次", r"\1 new highs, \2 new lows"),
    (r"近 (\d+) 次有 (\d+) 次優於預期，連續 (\d+) 次", r"beat in \2 of last \1, \3 in a row"),
    (r"(\d+) 漲 (\d+) 跌", r"\1 up / \2 down"),
    (r"近 (\d+) 年營收年複合成長", r"\1-year revenue CAGR"),
    (r"(\d{4}) 年以來平均", r"avg since \1"),
    (r"(\d{4}) 年以來 ([\d,.]+x)、年化", r"\2 since \1, CAGR"),
    (r"(\d{4}) 年以來", r"since \1"),
    (r"(\d{4}) 年底起", r"since late \1"),
    (r"(\d{4}) 年起", r"since \1"),
    (r"近 (\d+) 個月贏大盤 (\S+) 個百分點", r"beat market by \2 pp over \1M"),
    (r"近 (\d+) 個月輸大盤 (\S+) 個百分點", r"lagged market by \2 pp over \1M"),
    (r"看多比例近 (\d+) 個月 (\S+) 個百分點", r"bullish share \2 pp over \1M"),
    (r"較上月 (\S+) 點", r"\1 pts vs last month"),
    (r"(\d+)／(\d+) 項偏多", r"\1/\2 bullish"),
    (r"(\d+) 項(偏多|中性|偏空)", r"\1 \2"),
    (r"(\d+) 位分析師", r"\1 analysts"),
    (r"(\d+) 個月前", r"\1M ago"),
    (r"近 (\d+) 個月", r"\1M"),
    (r"(\d+) 個月", r"\1M"),
    (r"近 (\d+) 週", r"\1W"),
    (r"(\d+) 週", r"\1W"),
    (r"近 (\d+) 日", r"\1D"),
    (r"(\d+) ?日(?![線均])", r"\1D"),
    (r"(\d+) 年債", r"\1Y"),
    (r"(\d+) 年中位", r"\1Y median"),
    (r"(\d+) 個類股", r"\1 sectors"),
    (r"(\d+) 大類股", r"\1 sectors"),
    (r"類股 (X[A-Z]+)", r" \1"),
    (r" ?個百分點", r" pp"),
    (r" ?個基點", r" bp"),
    (r"(\d+) [家檔]", r"\1 stocks"),
    (r"上漲 (\d+%)", r"up \1"),
    (r"看多 (\d+%)", r"bullish \1"),
]]

TERMS: dict[str, str] = {
    # 指數、資產
    "標普500": "S&P 500", "標普": "S&P", "那斯達克": "Nasdaq", "道瓊": "Dow", "羅素2000": "Russell 2000",
    "美10年期公債殖利率": "US 10Y yield", "10 年期公債殖利率": "10Y Treasury yield", "美元指數 DXY": "US Dollar Index (DXY)",
    "美元": "USD", "黃金": "Gold", "WTI 原油": "WTI crude", "比特幣": "Bitcoin", "VIX 恐慌指數": "VIX",
    # 類股、公司
    "非必需消費": "Cons. Discretionary", "必需消費": "Cons. Staples", "醫療保健": "Health Care", "科技": "Technology",
    "金融": "Financials", "能源": "Energy", "工業": "Industrials", "原物料": "Materials", "公用事業": "Utilities",
    "房地產": "Real Estate", "通訊服務": "Comm. Services",
    "蘋果": "Apple", "微軟": "Microsoft", "輝達": "NVIDIA", "亞馬遜": "Amazon", "特斯拉": "Tesla", "谷歌": "Alphabet",
    "字母": "Alphabet",
    # 圖表標題
    "美股四大指數": "Major US Indices", "近一個月指數走勢": "Index Trend, Past Month", "類股表現": "Sector Performance",
    "七巨頭表現": "Magnificent 7", "市場廣度": "Market Breadth", "漲跌幅排行": "Top Movers", "跨資產觀察": "Cross-Asset Monitor",
    "今日總經數據": "Today's Macro Data", "財報行事曆": "Earnings Calendar", "焦點事件與市場反應": "Key Events & Market Reaction",
    "本週經濟日曆": "Economic Calendar This Week", "總經儀表板": "Macro Dashboard", "通膨長期走勢": "Inflation, Long Term",
    "利率長期走勢": "Interest Rates, Long Term", "就業市場：失業率長期走勢與非農新增就業": "Labor Market: Unemployment & Payrolls",
    "本週財報成績單": "Earnings Scorecard This Week", "財報後股價反應": "Post-Earnings Price Reaction",
    "財報驚喜 vs 股價反應": "Earnings Surprise vs Price Reaction", "量化訊號總覽": "Quant Signal Dashboard",
    "類股相對輪動（RRG）": "Sector Rotation (RRG)", "類股輪動": "Sector Rotation", "因子表現": "Factor Performance",
    "動能因子檢驗": "Momentum Factor Check", "動能領先股（風險調整）": "Momentum Leaders (Risk-Adjusted)",
    "動能落後股（風險調整）": "Momentum Laggards (Risk-Adjusted)", "市場寬度": "Market Breadth", "風險偏好": "Risk Appetite",
    "波動度": "Volatility", "季節性": "Seasonality",
    "估值歷史：股價 vs 估值比率": "Valuation History: Price vs Multiples", "估值與財務體質": "Valuation & Financial Health",
    "分析師目標價與評等": "Analyst Targets & Ratings", "分析師預估": "Analyst Estimates", "利潤率": "Margins",
    "回檔與風險": "Drawdown & Risk", "季營收": "Quarterly Revenue", "歷次財報後股價反應": "Post-Earnings Price Reactions",
    "每股盈餘：實際 vs 預期": "EPS: Actual vs Estimate", "相對強弱": "Relative Strength", "股價與均線": "Price & Moving Averages",
    "長期營收、淨利與 EPS": "Revenue, Net Income & EPS", "長期股價走勢": "Long-Term Price History",
    "估值位置（近 10 年）": "Valuation Percentile (10 years)", "評等分布（近 4 個月）": "Rating Distribution (last 4 months)",
    "12 個月目標價區間": "12-month target range",
    # 總經
    "核心 CPI 年增率": "Core CPI YoY", "核心 CPI 月增率": "Core CPI MoM", "核心 PCE 年增率": "Core PCE YoY",
    "CPI 年增率": "CPI YoY", "CPI 月增率": "CPI MoM", "核心 CPI": "Core CPI", "核心 PCE": "Core PCE",
    "非農新增就業（近 24 個月，千人）": "Nonfarm payrolls (last 24 months, thousands)",
    "非農新增就業": "Nonfarm payrolls", "初領失業金人數": "Initial jobless claims", "失業率": "Unemployment rate",
    "全年新增就業": "Annual payrolls", "聯準會利率決策": "Fed rate decision", "鮑爾／主席記者會": "Powell press conference",
    "FOMC 會後聲明": "FOMC statement", "FOMC 經濟預測（點陣圖）": "FOMC projections (dot plot)", "談話": "speaks",
    "聯邦基金利率（上限）": "Fed funds (upper)", "基金利率": "Fed funds", "殖利率": "Yield", "10Y−2Y 利差": "10Y−2Y spread",
    "2% 目標": "2% target", "灰底為美國經濟衰退期（NBER）": "shaded = US recessions (NBER)",
    "灰底為經濟衰退期": "shaded = recessions", "經濟日曆": "economic calendar",
    "各指標最新公布值與近 3 年走勢": "Latest readings & 3-year trend", "去年同期": "Year ago", "前值": "Prior",
    "市場預期": "Consensus", "待公布": "Pending", "公布（美東）": "Released (ET)", "日期（美東）": "Date (ET)",
    "時間（台灣）": "Time (Taiwan)", "（美東日期）": " (ET date)", "（台灣）": " (Taiwan)", "（同日）": " (same day)",
    "高影響": "High impact", "中影響": "Medium impact", "事件": "Event", "指標": "Indicator", "讀數": "Reading",
    "年底收盤": "Year-end close", "全年漲跌": "Annual change", "年度": "Year", "今年以來": "YTD", "今年": "YTD",
    # 財報
    "優於預期但股價下跌": "beat but stock fell", "符合預期": "In line", "優於預期": "beat", "股價反應": "Price reaction",
    "財報後第一個交易日漲跌幅": "Next-session move after earnings", "平均波動": "avg move",
    "EPS 驚喜幅度（實際 vs 預期）": "EPS surprise (actual vs estimate)", "數字為驚喜幅度": "labels = surprise",
    "調整後 EPS，依公布日期": "Adjusted EPS by report date", "實際 EPS": "Actual EPS", "EPS 實際": "EPS actual",
    "EPS 預估": "EPS est.", "EPS 預期": "EPS est.", "EPS 年增": "EPS YoY", "營收預估": "Revenue est.",
    "下次財報": "Next earnings", "接下來一週": "Next week", "盤前": "BMO", "盤後": "AMC", "未定": "TBD", "待開盤": "Pre-open",
    "本會計年度": "Current FY", "下會計年度": "Next FY", "下一季": "Next Qtr", "下季": "Next Qtr", "本季": "Current Qtr",
    "時段": "Session", "公司": "Company", "驚喜": "Surprise", "預期": "Est.", "預估本益比": "Fwd P/E", "預估": "Est.",
    "實際": "Actual",
    # 個股
    "會計年度，SEC 10-K 申報數字（GAAP）": "Fiscal years, SEC 10-K filings (GAAP)",
    "月收盤價（已調整分割），對數刻度": "Monthly close (split-adjusted), log scale",
    "月收盤價（已調整分割）": "Monthly close (split-adjusted)", "股價（月收盤）": "Price (monthly close)",
    "稀釋 EPS（美元，已調整分割）": "Diluted EPS (USD, split-adjusted)",
    "本益比（股價 ÷ 近四季稀釋 EPS）": "P/E (price ÷ TTM diluted EPS)", "本益比（近四季）": "P/E (TTM)",
    "股價營收比（市值 ÷ 近四季營收）": "P/S (mkt cap ÷ TTM revenue)", "股價營收比": "P/S", "股價淨值比": "P/B",
    "本益比": "P/E", "自由現金流殖利率": "FCF yield", "自由現金流": "Free cash flow", "營業利益率": "Op margin",
    "營收年增": "Revenue YoY", "毛利率": "Gross margin", "淨利率": "Net margin", "淨利": "Net income", "營收": "Revenue",
    "淨現金": "Net cash", "淨負債": "Net debt", "年增": "YoY", "獲利與體質": "Profitability & health",
    "基本面": "Fundamentals", "技術面": "Technicals", "估值": "Valuation", "風險": "Risk", "分析師": "Analysts",
    "面向": "Factor", "判斷": "Verdict", "依據": "Basis", "近年最低區": "multi-year low zone", "近年最高區": "multi-year high zone",
    "中位數": "median", "中位": "Median", "區間": "Range", "平均目標價較現價": "avg target vs price",
    "平均目標價": "Avg target", "潛在上漲": "upside", "共識評等": "consensus", "共識": "consensus",
    "強力買進": "Strong Buy", "強力賣出": "Strong Sell", "買進": "Buy", "賣出": "Sell", "持有": "Hold",
    "近一年日線": "1-year daily", "多頭排列": "Bullish MA alignment", "空頭排列": "Bearish MA alignment",
    "長線偏弱、短線反彈": "Long-term weak, short-term bounce", "死亡交叉": "death cross", "黃金交叉": "golden cross",
    "距 200 日線": "vs 200-day MA", "距 50 日線": "vs 50-day MA", "200 日線": "200-day MA", "50 日線": "50-day MA",
    "跌破 50 日均線": "below 50-day MA", "站上 50 日均線": "above 50-day MA",
    "52 週高": "52W high", "52 週低": "52W low", "創 52 週新高": "52-week highs", "創 52 週新低": "52-week lows",
    "近一年起點＝100": "Rebased to 100 one year ago", "相對大盤（百分點）": "vs market (pp)",
    "距近一年高點的跌幅": "Drawdown from 1-year high", "近一年最大回檔": "1-year max drawdown", "最大回檔": "Max drawdown",
    "年化波動／Beta": "Ann. vol / Beta", "年化波動": "Ann. vol", "年化": "annualized", "大盤": "market", "目前": "now",
    "收盤": "close", "市值": "mkt cap", "現價": "Price", "股價": "Price", "高點": "High", "最高": "High", "最低": "Low",
    "平均": "Avg", "看好": "Bullish", "強健": "Strong", "疲弱": "Weak", "偏貴": "Expensive", "便宜": "Cheap", "合理": "Fair",
    "▲ 低": "▲ Low", "▼ 高": "▼ High", "短期趨勢": "Short-term trend", "長期趨勢": "Long-term trend",
    "以 6 個月前＝100": "6 months ago = 100",
    # 量化
    "綜合判斷": "Overall", "偏多": "Bullish", "偏空": "Bearish", "中性": "Neutral", "訊號": "Signal", "解讀": "Reading",
    "比值上升＝資金偏向風險資產": "Rising ratio = money moving to risk assets",
    "信用｜高收益債 ÷ 中期公債（HYG/IEF）": "Credit | High yield ÷ Treasuries (HYG/IEF)",
    "消費｜非必需 ÷ 必需消費（XLY/XLP）": "Consumer | Discretionary ÷ Staples (XLY/XLP)",
    "風格｜高貝塔 ÷ 低波動（SPHB/SPLV）": "Style | High beta ÷ Low vol (SPHB/SPLV)",
    "景氣｜銅 ÷ 黃金（CPER/GLD）": "Cycle | Copper ÷ Gold (CPER/GLD)", "風格": "Style",
    "週資料（平滑後），尾巴為近 4 週軌跡，通常依 改善→領先→轉弱→落後 順時針輪動":
        "Weekly, smoothed; tails = last 4 weeks; rotation usually runs clockwise Improving→Leading→Weakening→Lagging",
    "領先": "Leading", "轉弱": "Weakening", "落後": "Lagging", "改善": "Improving",
    "正值＝跑贏 SPY": "Positive = beat SPY", "相對標普500（SPY）的超額報酬，單位：百分點": "Excess return vs S&P 500 (SPY), pp",
    "SPY 本身": "SPY itself", "動能因子": "Momentum factor", "動能": "Momentum", "品質": "Quality", "價值": "Value",
    "低波動": "Low vol", "小型股": "Small caps", "等權重": "Equal weight", "風險調整": "Risk-adjusted",
    "12-1 報酬中位數": "median 12-1 return", "12-1 報酬": "12-1 return", "強弱價差": "Top–bottom spread",
    "最強－最弱": "top − bottom", "分組": "sorted", "過去": "Past", "最強": "Strongest", "最弱": "Weakest",
    "成分股": "constituents", "一個月前": "1M ago", "站上": "above", "跌破": "below", "新高 vs 新低": "New highs vs lows",
    "淨新高": "Net new highs", "（新高－新低）": " (highs − lows)", "新高": "new highs", "新低": "new lows", "檔次": "",
    ">60% 健康、<40% 偏弱": ">60% healthy, <40% weak", "今日": "Today",
    "VIX＝選擇權隱含的預期波動": "VIX = option-implied expected volatility",
    "實現波動＝標普500 近 20 日實際波動（年化）": "realized = S&P 500 20-day actual volatility (annualized)",
    "實現波動＝S&P 500 20D實際波動（年化）": "realized = S&P 500 20-day actual volatility (annualized)",
    "高於 VIX：近期震盪比預期劇烈": "above VIX: recent swings bigger than expected",
    "低於 VIX：近期震盪比預期溫和": "below VIX: recent swings calmer than expected",
    "實現波動": "Realized vol", "實際波動": "actual volatility",
    "本月至今": "MTD", "歷史平均": "hist. avg", "歷史統計，不是預測": "historical stats, not a forecast",
    "本月": "This month", "上漲": "Up", "下跌": "Down", "平盤": "Flat", "期間": "Period", "類股": "Sector",
    "前五強與前五弱": "Top 5 gainers & losers", "依近 1 個月排序": "sorted by 1M", "依1M排序": "sorted by 1M",
    "報酬": "returns", "SPDR ETF": "SPDR ETFs",
    # 共用
    "處於近年最低區": "in multi-year low zone", "處於近年最高區": "in multi-year high zone",
    "利率、美元、商品、加密貨幣": "Rates, dollar, commodities, crypto", "近 1 月": "1M",
    "下一個交易日財報": "Earnings next session", "分析師共識（平均值）": "Analyst consensus (mean)",
    "動能反轉，落後股反彈": "Momentum reversal: laggards rebounding",
    "VIX 較高：市場在為後續風險付溢價": "VIX higher: market paying up for future risk",
    "四大指數": "Major Indices", "近一個月走勢": "Past-Month Trend", "個股漲跌排行": "Top Movers", "七巨頭": "Magnificent 7",
    "重點新聞": "Top News", "新聞分析": "News Analysis", "市場解讀": "Market Commentary", "通膨": "Inflation", "就業市場": "Labor Market",
    "利率與殖利率曲線": "Rates & Yield Curve", "個股體檢": "Stock Checkup", "估值歷史": "Valuation History",
    "類股報酬": "Sector Returns", "動能領先股": "Momentum Leaders", "動能落後股": "Momentum Laggards",
    "上漲家數": "Advancers", "10 年期殖利率": "10Y yield", "美元指數": "Dollar index", "52 週新高": "52-week highs",
    "52 週新低": "52-week lows", "最強類股（1 個月）": "Top sector (1M)", "最強類股": "Top sector",
    "聯邦基金利率": "Fed funds rate", "2 年期公債殖利率": "2Y Treasury yield", "公布家數": "Companies reported",
    "優於預期比例": "Beat rate", "驚喜中位數": "Median surprise", "財報後平均反應": "Avg post-earnings move",
    "下週大型財報": "Large caps reporting next week", "綜合訊號": "Overall signal", "VIX 一年百分位": "VIX 1Y percentile",
    "風險偏好偏多": "Risk-on ratios", "動能價差（1 個月）": "Momentum spread (1M)", "RRG 領先類股": "RRG leading sectors",
    "動能第一": "Top momentum stock", "偏多項數": "Bullish signals", "偏空項數": "Bearish signals",
    "目標價空間": "Target upside", "本益比分位": "P/E percentile", "看多比例": "Bullish ratings", "最新 EPS": "Latest EPS",
    "近 12 次優於預期": "Beats in last 12", "相同": "unchanged", "總整理": "Summary", "本篇圖表": "Charts in this post",
    "美股盤後": "US Market Close", "總經週報": "Macro Weekly", "財報週報": "Earnings Weekly", "量化週報": "Quant Weekly",
    "個股分析": "Stock Analysis", "總經": "Macro",
    "資料來源": "Source", "美股量化日報": "US Stock Quant Daily", "以公司計": "one per company",
}
