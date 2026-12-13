"""命令列入口。

    python -m quantpost daily            # 抓今日數據、出圖、AI 寫稿
    python -m quantpost daily --no-ai    # 不呼叫 AI，改用範本文字
    python -m quantpost macro            # 總經週報：本週日曆、焦點事件、通膨／就業／利率
    python -m quantpost earnings         # 財報週報：過去一週財報成績單、股價反應、接下來的財報
    python -m quantpost company NVDA     # 個股分析：技術面、估值、基本面、財報、分析師目標價、風險
    python -m quantpost quant            # 量化週報：動能、類股輪動、因子、市場體質、波動度、季節性
    python -m quantpost rewrite 2026-12-09 --kind macro   # 只重寫某份報告的文字（個股用 company_NVDA）
    python -m quantpost backfill daily --count 10   # 用歷史價格回補過去 10 個交易日的盤後報告（量化：--count 週數）
    python -m quantpost refresh          # 近 7 天的總經、盤後報告：有新公布的實際值就更新
    python -m quantpost serve            # 開啟網頁儀表板 http://127.0.0.1:5000
    python -m quantpost serve --prod     # 正式伺服器（開機自動啟動、給 Tailscale 遠端連線用）
"""
from __future__ import annotations

import argparse
import logging
import sys


def main() -> None:
    for st in (sys.stdout, sys.stderr):  # pythonw（背景、無視窗）時沒有 stdout
        if st is not None:
            st.reconfigure(encoding="utf-8")
    log_file = next((sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == "--log"), None)
    if log_file:
        from pathlib import Path
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%m-%d %H:%M:%S" if log_file else "%H:%M:%S",
                        **({"filename": log_file, "encoding": "utf-8"} if log_file else {}))
    p = argparse.ArgumentParser(prog="quantpost")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("daily")
    d.add_argument("--no-ai", action="store_true")
    d.add_argument("--no-breadth", action="store_true", help="略過 S&P 500 成分股廣度計算（較快）")
    m = sub.add_parser("macro")
    m.add_argument("--no-ai", action="store_true")
    e = sub.add_parser("earnings")
    e.add_argument("--no-ai", action="store_true")
    c = sub.add_parser("company")
    c.add_argument("ticker")
    c.add_argument("--no-ai", action="store_true")
    q = sub.add_parser("quant")
    q.add_argument("--no-ai", action="store_true")
    r = sub.add_parser("rewrite")
    r.add_argument("date")
    r.add_argument("--kind", default="daily", help="daily、macro、earnings、quant 或 company_<代號>")
    r.add_argument("--no-ai", action="store_true")
    b = sub.add_parser("backfill")
    b.add_argument("kind", choices=["daily", "quant"])
    b.add_argument("--count", type=int, default=10, help="盤後＝交易日數；量化＝週數")
    b.add_argument("--force", action="store_true", help="已存在的日期也重做")
    b.add_argument("--ai", action="store_true", help="用 AI 寫文字（預設用範本，比較快）")
    f = sub.add_parser("refresh")
    f.add_argument("--days", type=int, default=7)
    f.add_argument("--no-ai", action="store_true")
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=5000)
    s.add_argument("--prod", action="store_true", help="用 waitress 正式伺服器（長時間開著、給 Tailscale 用）")
    s.add_argument("--log", help="記錄檔路徑（背景執行時用）")
    sub.add_parser("set-password", help="設定發文工作台的登入密碼（公開網址用）")
    x = sub.add_parser("export-site", help="把瀏覽頁輸出成靜態網站（GitHub Pages）")
    x.add_argument("--out", default="site")
    x.add_argument("--base", default="/", help="網站根路徑，GitHub 專案頁為 /<repo>/")
    cv = sub.add_parser("companies", help="S&P 500 個股分析輪流更新（最久沒更新的優先）")
    cv.add_argument("--count", type=int, default=100)
    cv.add_argument("--no-ai", action="store_true")
    sy = sub.add_parser("sync", help="從公開網站下載 GitHub 每日更新、本機還沒有的報告")
    sy.add_argument("--all", action="store_true", help="S&P 500 個股分析全部下載（預設只下載完整版清單與本機在追的代號）")
    sy.add_argument("--log", help="記錄檔路徑（排程背景執行時用）")
    pr = sub.add_parser("prune", help="只保留近 N 天的報告，刪掉貼文圖卡與草稿")
    pr.add_argument("--keep-days", type=int, default=30)
    args = p.parse_args()

    if args.cmd == "daily":
        from .pipeline import run_daily
        run_daily(use_ai=not args.no_ai, include_breadth=not args.no_breadth)
    elif args.cmd == "macro":
        from .pipeline import run_macro
        run_macro(use_ai=not args.no_ai)
    elif args.cmd == "earnings":
        from .pipeline import run_earnings
        run_earnings(use_ai=not args.no_ai)
    elif args.cmd == "company":
        from .pipeline import run_company
        run_company(args.ticker, use_ai=not args.no_ai)
    elif args.cmd == "quant":
        from .pipeline import run_quant
        run_quant(use_ai=not args.no_ai)
    elif args.cmd == "rewrite":
        from .pipeline import rewrite
        rep = rewrite(args.date, args.kind, use_ai=not args.no_ai)
        print("文字模式：", rep["meta"])
    elif args.cmd == "backfill":
        from .pipeline import backfill
        print("回補完成：", backfill(args.kind, args.count, use_ai=args.ai, force=args.force))
    elif args.cmd == "refresh":
        from .pipeline import refresh_released
        print("已更新：", refresh_released(args.days, use_ai=not args.no_ai) or "沒有新公布的數據")
    elif args.cmd == "export-site":
        from pathlib import Path
        from .site import export
        print(f"已輸出 {export(Path(args.out), args.base)} 頁到 {args.out}")
    elif args.cmd == "companies":
        from .coverage import run
        r = run(args.count, use_ai=not args.no_ai)
        print(f"個股輪更：成功 {len(r['ok'])}、失敗 {len(r['fail'])}")
    elif args.cmd == "sync":
        from .site import sync_from_site
        got = sync_from_site(all_companies=args.all)
        logging.getLogger(__name__).info("sync 已從 GitHub 取回：%s", got or "沒有新的報告")
        print("已從 GitHub 取回：", got or "沒有新的報告")
    elif args.cmd == "prune":
        from .site import prune
        print("已刪除：", prune(args.keep_days) or "沒有過期的報告")
    elif args.cmd == "set-password":
        import getpass
        from .web.auth import set_password
        pw = getpass.getpass("新密碼（至少 10 個字元，輸入時不會顯示）：")
        if len(pw) < 10:
            sys.exit("密碼太短，至少 10 個字元")
        if getpass.getpass("再輸入一次：") != pw:
            sys.exit("兩次輸入不一樣，沒有變更")
        set_password(pw)
        print("已設定。所有裝置需要重新登入；伺服器不用重開。")
    elif args.cmd == "serve":
        import socket
        with socket.socket() as sk:  # 已經有一份在跑（排程每 5 分鐘檢查一次）就直接結束
            if sk.connect_ex(("127.0.0.1", args.port)) == 0:
                logging.getLogger(__name__).info("連接埠 %d 已有伺服器在跑，不重複啟動", args.port)
                return
        from .web.app import create_app
        app = create_app()
        if args.prod:
            from waitress import serve
            logging.getLogger(__name__).info("正式伺服器啟動：http://127.0.0.1:%d（只聽本機，外部用 Tailscale Serve 連）", args.port)
            serve(app, host="127.0.0.1", port=args.port, threads=8, trusted_proxy="127.0.0.1",
                  trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto", "x-forwarded-host"}, clear_untrusted_proxy_headers=True)
        else:
            app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
