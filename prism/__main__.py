import argparse
import json
import secrets
import sys
import threading
import time
import webbrowser
from pathlib import Path


def _state(path):
    try:
        value = json.loads(path.read_text("utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _stop(path):
    """Request shutdown only from the instance in this private application directory."""
    current = _state(path)
    if not current.get("active") or not current.get("instance"):
        print("该数据目录没有运行中的棱镜。")
        return
    path.with_suffix(".stop").write_text(current["instance"], encoding="ascii")
    for _ in range(80):
        state = _state(path)
        if state.get("instance") != current["instance"] or not state.get("active"):
            print("本机服务已退出，数据已保留。")
            return
        time.sleep(0.1)
    print("已发出停止请求。采集进行时会在当前批次结束后退出，若进程已关闭则无需处理。")


def _serve(app, port, open_page, path):
    import uvicorn

    url = f"http://127.0.0.1:{port}/"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False))
    instance = secrets.token_hex(16)
    done = threading.Event()

    def save(active):
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"instance": instance, "active": active}), "utf-8")
        tmp.replace(path)

    def control():
        while not server.started:
            if done.wait(0.1):
                return
        save(True)
        if open_page:
            webbrowser.open(url)
        request = path.with_suffix(".stop")
        while not done.wait(0.6):
            if not request.is_file():
                continue
            try:
                if request.read_text("ascii").strip() != instance:
                    continue
            except (OSError, UnicodeError):
                continue
            if not app.state.updates.lock.locked():
                server.should_exit = True
                return

    threading.Thread(target=control, daemon=True).start()
    print(f"棱镜 · 本机研究工作台  {url}", flush=True)
    try:
        server.run()
    finally:
        done.set()
        if _state(path).get("instance") == instance:
            save(False)


def main():
    parser = argparse.ArgumentParser(description="棱镜 · A 股研究工具")
    parser.add_argument(
        "action", nargs="?", choices=["serve", "update", "status", "import", "stop"], default="serve"
    )
    parser.add_argument("--full", action="store_true", help="重新请求历史，保留首版记录")
    parser.add_argument("--no-auto", action="store_true", help="本次服务不自动采集")
    parser.add_argument("--open", action="store_true", help="启动后打开研究页")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--kind", choices=["valuation", "social", "opinions"])
    parser.add_argument("--file", type=Path)
    args = parser.parse_args()
    from .settings import HOME, settings

    if not 1 <= args.port <= 65535:
        parser.error("端口须为 1 至 65535")
    path = HOME / f"service-{args.port}.json"
    if args.action == "stop":
        _stop(path)
        return
    from .db import Store

    db = Store()
    cfg = settings()
    if args.action == "serve":
        from .app import create_app

        if args.no_auto:
            cfg["update_enabled"] = False
        app = create_app(db, cfg, auto=not args.no_auto)
        _serve(app, args.port, args.open, path)
        return
    from .research import Research
    from .update import Updates

    books = Research(db, cfg)
    updater = Updates(db, cfg, books.invalidate, books.snapshot)
    if args.action == "update":
        updater.start(full=args.full, background=False, name="命令行更新")
        out = db.jobs(1)[0]
    elif args.action == "import":
        if not args.kind or not args.file:
            parser.error("需要 --kind 与 --file")
        out = updater.ingest(args.kind, args.file.read_text(encoding="utf-8-sig"))
    else:
        out = {"sources": db.stats(), "jobs": db.jobs(3)}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if out.get("status") == "failed":
        sys.exit(1)


if __name__ == "__main__":
    main()
