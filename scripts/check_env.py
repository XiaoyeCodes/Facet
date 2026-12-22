"""启动前检查本地解释器和端口。仅在离线依赖检查未通过时调用 pip 安装。"""

import json
import socket
import subprocess
import sys
import webbrowser
from http.client import HTTPConnection, HTTPException
from pathlib import Path


def main():
    if sys.prefix == sys.base_prefix or sys.version_info[:2] != (3, 12) or sys.maxsize <= 2**32:
        sys.exit("需要 Python 3.12 64 位虚拟环境，请检查项目中的 .venv 文件夹。")

    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 8767))
        except OSError:
            # Reopening the launcher should use the running local server.
            conn = HTTPConnection("127.0.0.1", 8767, timeout=2)
            try:
                conn.request("GET", "/api/meta")
                reply = conn.getresponse()
                if (
                    reply.status == 200
                    and json.loads(reply.read(65536)).get("application") == "prism-ashare"
                ):
                    if "--no-auto" in sys.argv:
                        sys.exit("棱镜已启动。若要关闭自动采集，请先停止已有进程。")
                    webbrowser.open("http://127.0.0.1:8767/")
                    print("已打开正在运行的棱镜。")
                    sys.exit(10)
            except (OSError, ValueError, AttributeError, HTTPException):
                pass
            finally:
                conn.close()
            sys.exit("本机端口 8767 不可用。请检查棱镜是否已启动，或按 docs/setup.md 更换端口。")

    requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
    pip = [
        sys.executable,
        "-I",
        "-m",
        "pip",
        "--require-virtualenv",
        "--disable-pip-version-check",
        "--no-input",
        "install",
        "-r",
        str(requirements),
    ]
    print("正在离线检查运行依赖…", flush=True)
    check = subprocess.run(
        [*pip, "--dry-run", "--no-index", "--quiet"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if check.returncode:
        print("正在为项目虚拟环境安装运行依赖，首次启动可能需要几分钟…", flush=True)
        if subprocess.run(pip).returncode:
            sys.exit("依赖安装失败，请查看上方的 pip 提示。")


if __name__ == "__main__":
    main()
