"""網頁儀表板（Flask）。只綁定 127.0.0.1；對外由 Tailscale Funnel 轉進來，工作台需登入（見 auth.py）。"""
from __future__ import annotations

import io
import logging
import re
import threading
import traceback
import zipfile
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file, send_from_directory

from .. import composer, history, macro, pipeline
from ..blocks import block_title
from ..config import KINDS, OUTPUT_DIR, base_kind, kind_label, load_brand

log = logging.getLogger(__name__)
_job = {"running": False, "message": "", "error": ""}


def _url(path: str) -> str:
    rel = Path(path).resolve().relative_to(OUTPUT_DIR.resolve())
    return "/files/" + rel.as_posix()


SLUG = re.compile(r"^[a-z]+(_[A-Z0-9.\-]{1,10})?$")
TICKER = re.compile(r"^[A-Za-z0-9.\-]{1,10}$")


def _load(kind: str, date: str) -> dict:
    if not SLUG.match(kind) or base_kind(kind) not in KINDS:
        abort(404)
    try:
        return pipeline.load(date, kind)
    except FileNotFoundError:
        abort(404)


POPULAR = ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "TSM", "AMD", "NFLX", "COST", "JPM", "LLY"]


_NAME_CACHE: dict[str, tuple[float, str, bool]] = {}


def _ticker_names(reps: list[dict]) -> dict:
    """每個代號最新一份報告裡的公司名稱（給選股列顯示）；依檔案修改時間快取，500 檔也不用每次重讀。"""
    import json
    out = {}
    for r in sorted(reps, key=lambda r: r["date"]):
        f = OUTPUT_DIR / r["date"] / r["kind"] / "report.json"
        try:
            mt = f.stat().st_mtime
            hit = _NAME_CACHE.get(str(f))
            if not hit or hit[0] != mt:
                snap = json.loads(f.read_text(encoding="utf-8"))["snapshot"]
                hit = _NAME_CACHE[str(f)] = (mt, snap.get("name") or "", bool(snap.get("lite")))
            out[r["kind"].split("_", 1)[1]] = hit[1]
        except Exception:  # noqa: BLE001
            pass
    return out


def create_app() -> Flask:
    app = Flask(__name__)
    app.json.ensure_ascii = False
    app.config["TEMPLATES_AUTO_RELOAD"] = True  # 改版面後重新整理就生效，不用重開伺服器
    from . import auth
    auth.install(app)
    # 靜態版（GitHub Pages）：STATIC_BASE 為網站根路徑，例如 "/quantpost/"；連結改成資料夾路徑、隱藏需要伺服器的功能
    app.config.setdefault("STATIC_BASE", None)

    @app.context_processor
    def static_ctx():
        base = app.config["STATIC_BASE"]

        def link(kind: str, date: str = "", ticker: str = "") -> str:
            if base:
                return f"{base}browse/{kind}/" + (f"{ticker}/" if kind == "company" and ticker else "") + \
                       (f"{date}/" if date else "")
            q = "&".join(x for x in (f"date={date}" if date else "", f"ticker={ticker}" if kind == "company" and ticker else "") if x)
            return f"/browse/{kind}" + (f"?{q}" if q else "")
        return {"STATIC": bool(base), "B": base or "/", "link": link}

    @app.get("/")
    def index():
        return render_template("index.html", platforms=composer.PLATFORMS, brand=load_brand(), kinds=KINDS)

    @app.get("/browse")
    @app.get("/browse/<kind>")
    def browse(kind: str = "daily"):
        """閱讀用的瀏覽頁：每種報告一個分頁，各自選日期（個股另外選代號）。"""
        if kind not in KINDS:
            abort(404)
        reps = [r for r in pipeline.list_reports() if base_kind(r["kind"]) == kind]
        tickers = sorted({r["kind"].split("_", 1)[1] for r in reps if "_" in r["kind"]}) if kind == "company" else []
        if len(tickers) > 40:
            # 涵蓋 S&P 500 時不列 500 個按鈕：只列熱門／自選的完整版，其他用搜尋框（可打代號或公司名稱）
            from ..coverage import full_list
            have = set(tickers)
            chips = [t for t in full_list() if t in have]
        else:
            chips = tickers
        ticker = (request.args.get("ticker") or (chips or tickers or [""])[0]).strip().upper()
        if ticker and not TICKER.match(ticker):
            ticker = ""
        slug = f"company_{ticker}" if kind == "company" else kind
        dates = sorted({r["date"] for r in reps if r["kind"] == slug}, reverse=True)
        date = request.args.get("date") or (dates[0] if dates else "")
        rep = None
        if date in dates:
            rep = _load(slug, date)
        cmp = request.args.get("cmp", "")
        if cmp not in dates or cmp == date:
            cmp = ""
        ctx = {"brand": load_brand(), "kinds": KINDS, "kind": kind, "dates": dates, "date": date, "cmp": cmp,
               "tickers": tickers, "ticker": ticker, "label": kind_label(slug),
               "names": _ticker_names(reps) if kind == "company" else {},
               "popular": [t for t in POPULAR if t not in tickers]}
        ctx["chips"] = chips
        if rep:
            c = rep["content"]
            view = c.get("market_view", "")
            mode_note = ""
            if view.startswith("（目前為範本模式"):
                mode_note, _, view = view.partition("\n\n")
            parts = re.findall(r"【(.+?)】(.*?)(?=【|$)", view, flags=re.S)
            old = _load(slug, cmp) if cmp else None
            sections = []
            for i, b in enumerate(x for x in rep["blocks"] if x not in ("news", "market_view")):
                ch = {th: _url(m[b]) for th, m in rep["charts"].items() if b in m}
                och = {th: _url(m[b]) for th, m in old["charts"].items() if b in m} if old else {}
                sections.append({"n": i + 1, "id": b, "title": block_title(slug, b),
                                 "text": composer._block_text(rep, b), "charts": ch, "old_charts": och,
                                 "old_text": composer._block_text(old, b) if old and b in old["blocks"] else ""})
            if old:
                ctx["compare"] = history.compare(slug, rep["snapshot"], old["snapshot"])
                ctx["old_tiles"] = old.get("cover_tiles", [])
                ctx["old_headline"] = old["content"].get("headline", "")
            recent = [d for d in dates if d <= date][:8]
            if len(recent) >= 2:
                ctx["hist"] = history.table(slug, [(d, rep["snapshot"] if d == date else _load(slug, d)["snapshot"])
                                                   for d in recent])
            from .. import validate
            checks = validate.run(slug, rep["snapshot"])  # 每次開頁都用最新規則重驗
            ctx.update(checks=checks, check_sum=validate.summary(checks))
            ctx.update(rep=rep, content=c, tiles=rep.get("cover_tiles", []), sections=sections, news=rep["news"],
                       view_parts=[(k, v.strip()) for k, v in parts] or ([("解讀", view.strip())] if view.strip() else []),
                       mode_note=mode_note, meta=rep["meta"])
        return render_template("browse.html", **ctx)

    @app.get("/browse/<kind>/charts.zip")
    def browse_zip(kind: str):
        """把某份報告的圖表打包下載：theme＝dark、light 或 all。檔名帶日期、編號與標題。"""
        slug = f"company_{(request.args.get('ticker') or '').upper()}" if kind == "company" else kind
        date = request.args.get("date", "")
        rep = _load(slug, date)
        theme = request.args.get("theme", "dark")
        themes = list(rep["charts"]) if theme == "all" else [theme]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            order = [b for b in rep["blocks"] if b not in ("news", "market_view")]
            for th in themes:
                for n, b in enumerate(order, start=1):
                    p = rep["charts"].get(th, {}).get(b)
                    if p and Path(p).exists():
                        title = re.sub(r'[\\/:*?"<>|]', "", block_title(slug, b))
                        if th.endswith("_en"):
                            from .. import i18n
                            title = re.sub(r'[\\/:*?"<>|]', "", i18n.tr(block_title(slug, b)))
                        z.write(p, f"{th}/{n:02d}_{title}.png")
        buf.seek(0)
        name = f"{date}_{kind_label(slug)}_圖表{'' if theme == 'all' else '_' + theme}.zip"
        return send_file(buf, as_attachment=True, download_name=name, mimetype="application/zip")

    @app.get("/api/reports")
    def reports():
        return jsonify(pipeline.list_reports())

    @app.get("/api/report/<kind>/<date>")
    def report(kind: str, date: str):
        rep = _load(kind, date)
        charts = {th: {b: _url(p) for b, p in m.items()} for th, m in rep["charts"].items()}
        blocks = [{"id": b, "title": block_title(kind, b), "text": composer._block_text(rep, b)} for b in rep["blocks"]]
        events = rep["snapshot"].get("week", []) if kind == "macro" else rep["snapshot"].get("macro_today", [])
        return jsonify({"kind": kind, "label": kind_label(kind), "asof": rep["asof"], "meta": rep["meta"],
                        "content": rep["content"], "charts": charts, "blocks": blocks,
                        "tiles": rep.get("cover_tiles", []), "news": rep["news"], "events": events})

    @app.post("/api/report/<kind>/<date>/text")
    def save_text(kind: str, date: str):
        """儲存你在網頁上修改過的文字（標題、重點、各段落）。"""
        rep = _load(kind, date)
        body = request.get_json()
        c = rep["content"]
        if "headline" in body:
            c["headline"] = body["headline"]
        if "key_points" in body:
            c["key_points"] = [p for p in body["key_points"] if p.strip()]
        if "short_post" in body:
            c["short_post"] = body["short_post"]
        for bid, text in body.get("blocks", {}).items():
            if bid == "market_view":
                c["market_view"] = text
            elif bid != "news":
                c.setdefault("blocks", {})[bid] = text
        pipeline.save(rep)
        return jsonify(ok=True)

    @app.post("/api/actual")
    def set_actual():
        """手動填入經濟數據實際值；之後按「重寫文字」會一併更新圖表與文字。"""
        body = request.get_json()
        macro.set_actual(body["id"], body.get("actual", ""))
        return jsonify(ok=True)

    @app.post("/api/summary")
    def summary():
        body = request.get_json()
        rep = _load(body.get("kind", "daily"), body["date"])
        return jsonify(composer.summarize(rep, body.get("blocks", []), use_ai=bool(body.get("use_ai", True))))

    @app.post("/api/compose")
    def compose():
        body = request.get_json()
        rep = _load(body.get("kind", "daily"), body["date"])
        post = composer.compose(rep, body["blocks"], body["platform"], body.get("theme", "dark"),
                                body.get("card_size", "4:5"), summary=body.get("summary"),
                                analysis=body.get("analysis"), conclusion=body.get("conclusion"),
                                lang=body.get("lang", "zh"), recap=bool(body.get("recap", True)))
        zip_path = composer.export(rep, post)
        post["image_urls"] = [_url(p) for p in post["images"]]
        post["zip_url"] = _url(str(zip_path))
        post.pop("images")
        return jsonify(post)

    @app.post("/api/run")
    def run():
        if _job["running"]:
            return jsonify(ok=False, message="已經在執行中"), 409
        body = request.get_json(silent=True) or {}
        use_ai = bool(body.get("use_ai", True))
        kind = body.get("kind", "daily")
        rewrite_date = body.get("rewrite")
        ticker = (body.get("ticker") or "").strip().upper()
        if not SLUG.match(kind) or base_kind(kind) not in KINDS:
            abort(400)
        if kind == "company" and not rewrite_date and not TICKER.match(ticker):
            return jsonify(ok=False, message="請輸入股票代號，例如 NVDA"), 400

        def work():
            _job.update(running=True, message="執行中…", error="")
            try:
                if rewrite_date:
                    rep = pipeline.rewrite(rewrite_date, kind, use_ai=use_ai)
                elif kind == "company":
                    rep = pipeline.run_company(ticker, use_ai=use_ai)
                else:
                    rep = pipeline.RUNNERS[kind](use_ai=use_ai)
                _job["message"] = f"完成：{rep['asof']} {kind_label(rep['kind'])}（文字模式：{rep['meta']['mode']}）"
                _job["result"] = {"date": rep["asof"], "kind": rep["kind"]}
            except Exception as e:  # noqa: BLE001
                log.error(traceback.format_exc())
                _job["error"] = f"{type(e).__name__}: {e}"
            finally:
                _job["running"] = False

        threading.Thread(target=work, daemon=True).start()
        return jsonify(ok=True)

    @app.get("/api/status")
    def status():
        return jsonify(_job)

    @app.get("/files/<path:sub>")
    def files(sub: str):
        return send_from_directory(OUTPUT_DIR, sub)

    @app.get("/download/<path:sub>")
    def download(sub: str):
        p = (OUTPUT_DIR / sub).resolve()
        if OUTPUT_DIR.resolve() not in p.parents or not p.exists():
            abort(404)
        return send_file(p, as_attachment=True)

    return app
