"""公開網址用的登入保護。

瀏覽頁、圖表圖片、ZIP 下載對所有人公開（唯讀）；
發文工作台與所有會抓資料、改檔案的 API 必須登入。
密碼只存雜湊值，放在 config/auth.json（用 `python -m quantpost set-password` 設定）。
"""
from __future__ import annotations

import json
import secrets
import time
from datetime import timedelta
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from ..config import ROOT

AUTH_FILE = ROOT / "config" / "auth.json"

# 不用登入的路徑：瀏覽頁、圖片與下載、唯讀的報告資料、登入頁本身
PUBLIC_PREFIXES = ("/browse", "/files/", "/download/", "/login", "/logout", "/favicon")
PUBLIC_GET = ("/api/reports", "/api/report/", "/api/status")

_fails: dict[str, list[float]] = {}   # 依來源 IP 記錄登入失敗時間，防止猜密碼
MAX_FAILS, WINDOW = 8, 15 * 60


def _load() -> dict:
    try:
        return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _save(d: dict) -> None:
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    AUTH_FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def secret_key() -> str:
    d = _load()
    if not d.get("secret_key"):
        d["secret_key"] = secrets.token_hex(32)
        _save(d)
    return d["secret_key"]


def set_password(pw: str) -> None:
    d = _load()
    d["password_hash"] = generate_password_hash(pw)
    d["secret_key"] = secrets.token_hex(32)   # 換密碼時，所有已登入的裝置都要重新登入
    _save(d)


def has_password() -> bool:
    return bool(_load().get("password_hash"))


def _client_ip() -> str:
    # waitress 已依 Tailscale 轉來的 X-Forwarded-For 換成真正的來源 IP（只信任本機轉發）
    return request.remote_addr or "?"


def _is_local() -> bool:
    """直接在這台電腦上開（不是經 Tailscale 或任何代理轉進來）。第一次設定密碼只允許這種情況。"""
    fwd = ("X-Forwarded-For", "Forwarded", "Tailscale-Funnel-Request", "Tailscale-User-Login")
    return request.remote_addr in ("127.0.0.1", "::1") and not any(h in request.headers for h in fwd)


def _blocked(ip: str) -> bool:
    now = time.time()
    _fails[ip] = [t for t in _fails.get(ip, []) if now - t < WINDOW]
    return len(_fails[ip]) >= MAX_FAILS


def _safe_next(url: str | None) -> str:
    # 只允許站內相對路徑，避免被拿來轉址到別的網站
    if not url or not url.startswith("/") or url.startswith("//") or urlsplit(url).netloc:
        return "/"
    return url


def install(app: Flask) -> None:
    app.secret_key = secret_key()
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=30))

    @app.before_request
    def guard():
        p = request.path
        if p.startswith(PUBLIC_PREFIXES) or (request.method == "GET" and p.startswith(PUBLIC_GET)):
            return None
        if session.get("ok"):
            return None
        if p.startswith("/api/"):
            return jsonify(ok=False, message="需要登入才能更新資料或產生貼文（右上角「登入」）"), 401
        return redirect(f"/login?next={request.full_path.rstrip('?')}")

    @app.context_processor
    def authed():
        return {"authed": bool(session.get("ok"))}

    @app.route("/login", methods=["GET", "POST"])
    def login():
        nxt = _safe_next(request.values.get("next"))
        err = ""
        if request.method == "POST":
            ip = _client_ip()
            d = _load()
            if _blocked(ip):
                err = "嘗試次數太多，請 15 分鐘後再試"
            elif not d.get("password_hash"):
                pw = request.form.get("password", "")
                if not _is_local():
                    err = "尚未設定密碼：請在架站的那台電腦上開 http://127.0.0.1:5000/login 設定"
                elif len(pw) < 10:
                    err = "密碼至少 10 個字元"
                elif pw != request.form.get("confirm", ""):
                    err = "兩次輸入不一樣"
                else:
                    set_password(pw)
                    app.secret_key = secret_key()   # 設定密碼時換了 session 金鑰，伺服器同步換上
                    session.clear()
                    session.permanent = True
                    session["ok"] = True
                    return redirect(nxt)
            elif check_password_hash(d["password_hash"], request.form.get("password", "")):
                _fails.pop(ip, None)
                session.clear()
                session.permanent = True
                session["ok"] = True
                return redirect(nxt)
            else:
                _fails.setdefault(ip, []).append(time.time())
                err = "密碼不正確"
        return render_template("login.html", err=err, nxt=nxt, configured=has_password(),
                               local=_is_local()), (401 if err else 200)

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect("/browse")
