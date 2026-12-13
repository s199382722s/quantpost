"""把瀏覽頁輸出成靜態網站（GitHub Pages 用），以及雲端資料的保留期限整理。

    python -m quantpost export-site --out site --base /quantpost/
    python -m quantpost prune --keep-days 30
"""
from __future__ import annotations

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
    root = f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={base}browse/daily/">' \
           f'<link rel="canonical" href="{base}browse/daily/"><a href="{base}browse/daily/">美股量化日報</a>'
    (out / "index.html").write_text(root, encoding="utf-8")
    (out / "404.html").write_text(root, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return n


def prune(keep_days: int = 30) -> list[str]:
    """雲端只保留近 keep_days 天的報告，並刪掉瀏覽頁用不到的貼文圖卡與草稿（省空間）。"""
    cutoff = (date.today() - timedelta(days=keep_days)).isoformat()
    removed = []
    for d in sorted(p for p in OUTPUT_DIR.iterdir() if p.is_dir()) if OUTPUT_DIR.exists() else []:
        if d.name < cutoff:
            shutil.rmtree(d)
            removed.append(d.name)
            continue
        for k in d.iterdir():
            for sub in ("cards", "posts"):
                if (k / sub).exists():
                    shutil.rmtree(k / sub)
    return removed


def sync_from_github(remote: str = "origin", branch: str = "state") -> list[str]:
    """把 GitHub 每日更新產生、這台電腦還沒有的報告複製過來（本機已有的報告不覆蓋）。"""
    import io
    import subprocess
    import tarfile
    from .config import ROOT
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True).stdout  # noqa: E731
    git("fetch", "-q", remote, branch)
    names = git("ls-tree", "-r", "--name-only", "FETCH_HEAD", "output").decode("utf-8").splitlines()
    have = {p.parent.relative_to(OUTPUT_DIR).as_posix() for p in OUTPUT_DIR.glob("*/*/report.json")}
    new = sorted({"/".join(n.split("/")[1:3]) for n in names if n.endswith("/report.json")} - have)
    if not new:
        return []
    raw = git("archive", "--format=tar", "FETCH_HEAD", *[f"output/{k}" for k in new])
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        t.extractall(ROOT, filter="data")
    return new
