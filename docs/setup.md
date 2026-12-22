# 在 Windows 上启动棱镜

准备好 64 位 Python 3.12 和 Windows 的 `py` 启动器。可以在 PowerShell 里输入
`py -3.12 --version` 检查。以下命令均从包含 `start.cmd` 的项目目录运行。

## 第一次打开

1. 完整解压项目，放在当前账户可写的文件夹内。双击 `start.cmd`。
2. 启动器会复用项目内的 `.venv`。如果它不存在，启动器会创建一个。它会先离线检查运行依赖，缺包或版本不匹配时才调用 pip 安装。首次安装需要联网，可能要等几分钟。
3. 浏览器会打开 [棱镜本机页面](http://127.0.0.1:8767/)。服务只监听本机。使用时请保持命令行窗口打开，结束时在窗口按 `Ctrl+C`。

默认开启自动采集，每天北京时间 20:35 检查更新。若已错过最近一次采集，服务启动后会尝试补采。首次采集完成前可能没有历史数据。关闭服务后不会继续采集。

双击 `stop.cmd` 可让本目录的本机服务退出，包括由后台启动的服务。它只通过本机运行目录向对应实例发出请求，等待当前采集批次结束，不会结束其他 Python 进程或删除研究数据。若用其他端口，可在同一环境执行 `.\.venv\Scripts\python.exe -m prism stop --port 8768`。

同一端口已经在运行棱镜时，再双击启动器会打开已有页面。只想查看已有数据时，先停止已运行的服务，再执行 `.\start.cmd --no-auto`。本次启动会跳过自动采集，仍可手动刷新。

## 命令行操作

也可以手动创建环境、安装运行依赖并启动。已有可用环境时只需执行最后一行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m prism --open
```

省略 `--open` 可只启动服务。若默认端口被其他应用占用，可用以下命令改用 8768，同时在本次启动关闭自动采集。

```powershell
.\.venv\Scripts\python.exe -m prism --no-auto --port 8768 --open
```

## 数据和排错

- 数据库、匿名化所用的随机盐和本地配置默认放在项目的 `.runtime` 目录。迁移前先关闭服务，再完整备份该目录。如需更改存储位置，可以在启动前设置当前 PowerShell 的 `$env:PRISM_HOME` 为目标目录的绝对路径。更改路径不会自动迁移旧数据。
- 浏览器没有自动打开时，先确认命令行窗口中的服务已启动，再手动访问上方本机地址。重复双击时，已有实例会占用端口，直接回到原页面即可。
- 找不到 Python 或虚拟环境损坏时，先确认已安装 Python 3.12 x64 和 `py`。若项目从其他电脑复制而来，请先将旧 `.venv` 文件夹改名保留，再重新双击。重建运行环境时请保留 `.runtime`。
- 安装中断时，检查网络和 pip 软件源，再双击重试。可以运行 `.\.venv\Scripts\python.exe -m pip check` 查看包之间的依赖问题。

## 开发验证

运行页面不需要安装测试工具。下面的命令在单独的环境中安装开发依赖，数据与日常使用隔离。单元测试无需安装 Playwright 浏览器。

```powershell
py -3.12 -m venv .venv-test
.\.venv-test\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:PRISM_HOME = Join-Path $PWD 'scratch\test-profile'
.\.venv-test\Scripts\python.exe -m pytest -q tests
```

请在单独的 PowerShell 窗口运行测试，关闭窗口后，上述环境变量设置随之失效。
