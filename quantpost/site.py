"""把瀏覽頁輸出成靜態網站（GitHub Pages 用），以及雲端資料的保留期限整理。

    python -m quantpost export-site --out site --base /quantpost/
    python -m quantpost prune --keep-days 30
"""
from __future__ import annotations

import gzip
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

from .config import KINDS, OUTPUT_DIR, base_kind
from . import pipeline


def _write(out: Path, rel: str, html: str) -> None:
    p = out / rel / "index.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")


def export(out: Path, base: str = "/") -> int:
    """輸出全部報告頁；回傳頁數。base 是網站根路徑（GitHub Pages 專案頁為 /<repo>/）。"""
    from .web.app import create_app
    if not base.endswith("/"):
        base += "/"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    app = create_app()
    app.config["STATIC_BASE"] = base
    c = app.test_client()

    def page(url: str) -> str:
        r = c.get(url)
        if r.status_code != 200:
            raise RuntimeError(f"{url} → {r.status_code}")
        html = r.get_data(as_text=True)
        # 圖片與下載都改成網站內的檔案路徑
        return html.replace('"/files/', f'"{base}files/').replace('"/download/', f'"{base}files/')

    reps = pipeline.list_reports()
    n = 0
    index: list[dict] = []
    for kind in KINDS:
        mine = [r for r in reps if base_kind(r["kind"]) == kind]
        _write(out, f"browse/{kind}", page(f"/browse/{kind}"))
        n += 1
        slugs = sorted({r["kind"] for r in mine})
        for slug in slugs:
            ticker = slug.split("_", 1)[1] if "_" in slug else ""
            q = f"ticker={ticker}&" if ticker else ""
            prefix = f"browse/{kind}/" + (f"{ticker}/" if ticker else "")
            dates = sorted({r["date"] for r in mine if r["kind"] == slug}, reverse=True)
            if ticker:
                _write(out, prefix, page(f"/browse/{kind}?{q}"))
                n += 1
            for d in dates:
                _write(out, prefix + d, page(f"/browse/{kind}?{q}date={d}"))
                n += 1
                src = OUTPUT_DIR / d / slug / "charts"
                if src.exists():
                    shutil.copytree(src, out / "files" / d / slug / "charts", dirs_exist_ok=True)
                # 報告資料（壓縮）與目錄：給本機 sync 下載用
                rj = OUTPUT_DIR / d / slug / "report.json"
                (out / "files" / d / slug).mkdir(parents=True, exist_ok=True)
                (out / "files" / d / slug / "report.json.gz").write_bytes(gzip.compress(rj.read_bytes(), 9))
                files = sorted(x.relative_to(OUTPUT_DIR / d / slug).as_posix() for x in src.rglob("*.png")) \
                    if src.exists() else []
                index.append({"date": d, "kind": slug, "files": files})
    (out / "files" / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    root = f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={base}browse/daily/">' \
           f'<link rel="canonical" href="{base}browse/daily/"><a href="{base}browse/daily/">美股量化日報</a>'
    (out / "index.html").write_text(root, encoding="utf-8")
    (out / "404.html").write_text(root, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return n


def prune(keep_days: int = 30) -> list[str]:
    """雲端只保留近 keep_days 天的市場報告；個股分析每檔只留最新一份（不論日期）；
    並刪掉瀏覽頁用不到的貼文圖卡與草稿（省空間）。"""
    cutoff = (date.today() - timedelta(days=keep_days)).isoformat()
    removed = []
    if not OUTPUT_DIR.exists():
        return removed
    latest: dict[str, str] = {}
    for p in OUTPUT_DIR.glob("*/company_*/report.json"):
        k, d = p.parent.name, p.parent.parent.name
        latest[k] = max(latest.get(k, ""), d)
    for d in sorted(p for p in OUTPUT_DIR.iterdir() if p.is_dir()):
        for k in [x for x in d.iterdir() if x.is_dir()]:
            old = latest.get(k.name, d.name) > d.name if k.name.startswith("company_") else d.name < cutoff
            if old:
                shutil.rmtree(k)
                removed.append(f"{d.name}/{k.name}")
                continue
            for sub in ("cards", "posts"):
                if (k / sub).exists():
                    shutil.rmtree(k / sub)
        if not any(d.iterdir()):
            d.rmdir()
    return removed


def site_url() -> str:
    """公開網站網址：預設從 git remote 推算 https://<帳號>.github.io/<repo>/，也可用 QUANTPOST_SITE 指定。"""
    import os
    import re
    import subprocess
    from .config import ROOT
    if os.environ.get("QUANTPOST_SITE"):
        return os.environ["QUANTPOST_SITE"].rstrip("/") + "/"
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True).stdout
    m = re.search(r"github\.com[:/]([^/]+)/([^/.\s]+)", url)
    if not m:
        raise RuntimeError("找不到 GitHub 網址，請設定環境變數 QUANTPOST_SITE")
    owner, repo = m.groups()
    return f"https://{owner.lower()}.github.io/" + ("" if repo.endswith(".github.io") else f"{repo}/")


def sync_from_site(all_companies: bool = False) -> list[str]:
    """從公開網站下載本機還沒有的報告（本機已有的不覆蓋）。

    個股分析只下載完整版清單（熱門 50 檔＋自選）與本機已經在追的代號；all_companies=True 則 500 檔全抓。
    下載來的個股分析有新版時，刪掉舊的下載版（自己在本機產生的不會動）。
    """
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor
    from .coverage import full_list
    base = site_url() + "files/"
    ua = {"User-Agent": "quantpost personal-research/1.0"}

    def get(rel: str) -> bytes:
        import time
        import urllib.error
        for i in range(6):  # 網站偶爾回 503／連線中斷：等一下再試
            try:
                with urllib.request.urlopen(urllib.request.Request(base + rel, headers=ua), timeout=60) as r:
                    return r.read()
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if isinstance(e, urllib.error.HTTPError) and e.code not in (429, 500, 502, 503, 504):
                    raise
                if i == 5:
                    raise
                time.sleep(2 ** i)

    index = json.loads(get("index.json"))
    have = {p.parent.relative_to(OUTPUT_DIR).as_posix() for p in OUTPUT_DIR.glob("*/*/report.json")}
    mine = {p.parent.name for p in OUTPUT_DIR.glob("*/company_*/report.json")}
    want = set(full_list())
    new = []
    for e in sorted(index, key=lambda e: e["date"]):
        key = f"{e['date']}/{e['kind']}"
        if key in have:
            continue
        if e["kind"].startswith("company_") and not all_companies:
            if e["kind"].split("_", 1)[1] not in want and e["kind"] not in mine:
                continue
        dest = OUTPUT_DIR / e["date"] / e["kind"]
        tmp = dest.with_name(dest.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        for f in e["files"]:
            (tmp / f).parent.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(4) as ex:  # 一份報告約 40 張圖，同時下載 4 張
            for f, data in zip(e["files"], ex.map(lambda f: get(f"{key}/{f}"), e["files"])):
                (tmp / f).write_bytes(data)
        (tmp / "report.json").write_bytes(gzip.decompress(get(f"{key}/report.json.gz")))
        (tmp / ".synced").write_text("從公開網站下載", encoding="utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.rename(dest)
        new.append(key)
        if e["kind"].startswith("company_"):  # 同一檔較舊的下載版刪掉
            for old in OUTPUT_DIR.glob(f"*/{e['kind']}/.synced"):
                if old.parent.parent.name < e["date"]:
                    shutil.rmtree(old.parent)
    return new
