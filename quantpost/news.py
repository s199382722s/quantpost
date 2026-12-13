"""從公開 RSS 抓取財經新聞標題，作為 AI 市場解讀的佐證。"""
from __future__ import annotations

import html
import logging
import time
from datetime import datetime, timedelta, timezone

import feedparser
import requests

from .config import NEWS_FEEDS

log = logging.getLogger(__name__)
UA = {"User-Agent": "Mozilla/5.0 (quantpost news reader)"}


def fetch_headlines(hours: int = 30, limit: int = 120) -> list[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items, seen = [], set()
    for source, url in NEWS_FEEDS:
        try:
            resp = requests.get(url, headers=UA, timeout=15)
            feed = feedparser.parse(resp.content)
        except Exception as e:  # noqa: BLE001
            log.warning("新聞來源 %s 失敗：%s", source, e)
            continue
        for entry in feed.entries:
            title = html.unescape(entry.get("title") or "").strip()
            key = title.lower()[:80]
            if not title or key in seen:
                continue
            ts = entry.get("published_parsed") or entry.get("updated_parsed")
            published = datetime.fromtimestamp(time.mktime(ts), timezone.utc) if ts else None
            if published and published < cutoff:
                continue
            seen.add(key)
            items.append({
                "source": source,
                "title": title,
                "summary": _clean(entry.get("summary", ""))[:300],
                "link": entry.get("link", ""),
                "published": published.isoformat() if published else "",
            })
    items.sort(key=lambda x: x["published"], reverse=True)
    return items[:limit]


def _clean(html: str) -> str:
    import html as _html
    import re
    return _html.unescape(re.sub(r"<[^>]+>", "", html)).strip()
