# 棱镜 Facet · A 股情绪、估值与风险观察

[抄底策略回测](https://facet-ashare.zhangxiaoye042.chatgpt.site/terminal/#bottom)支持九组情绪拐点与 PE 分位参数和原有六种策略切换。可对照开发期、样本外及全样本，查看去重交易、新增信号和剔除最佳一笔后的表现。详见[计算口径与样本限制](docs/bottom.md)。

[公开网站](https://facet-ashare.zhangxiaoye042.chatgpt.site/) · [社交情绪](https://facet-ashare.zhangxiaoye042.chatgpt.site/terminal/#social) · [采集记录](https://facet-ashare.zhangxiaoye042.chatgpt.site/terminal/#sources) · [GitHub Actions](https://github.com/XiaoyeCodes/Facet/actions/workflows/facet-daily.yml)

[散户狂热指数](https://facet-ashare.zhangxiaoye042.chatgpt.site/terminal/#frenzy)跟踪沪市融资买入强度、小盘成交占比及相对涨幅。可切换四个基准、比较持有期、查看分位计算和导出历史。详见[计算与历史检验](docs/frenzy.md)和[免登录来源核验](docs/frenzy-sources.md)。

公开站每天北京时间 20:35 计划更新，必要时 22:35 补跑。任务由 GitHub 托管，电脑关机也可运行。详见[云端更新和故障处理](docs/cloud.md)。下文介绍独立运行的本机版。

默认跟踪沪深 300，可切换中证 500、中证 1000 和上证指数。用交易数据观察风险偏好，用获准的社交样本和有出处的观点检验假设。每个分数都可以追到观测日期、来源与计算方法。没有样本时留空。

## 打开网站

Windows 11 x64 实测。准备 Python 3.12 x64 和 `py` 启动器，完整解压后双击 [start.cmd](start.cmd)。首次启动自动安装依赖并打开[玻璃首页](http://127.0.0.1:8767/)。服务已启动时直接访问即可。浏览器不支持 WebGL 2 或开启减弱动态效果时可使用静态入口。图形库和字体都在本地，无需 Node.js、构建工具或模型账户。

- **停止与保留数据**　双击 [stop.cmd](stop.cmd)，命令行前台运行时也可按 Ctrl+C。仅关闭标签页不会停止服务。运行、端口、依赖和备份详见 [Windows 指南](docs/setup.md)。
- **每日更新**　服务运行时默认每天北京时间 20:35 采集。启动后检查最近一次错过的批次。未运行期间不会在后台采集，无法追补当天实际未存的信号快照。可用 `.\start.cmd --no-auto` 启动只手动更新的实例。
- **首次采集**　新目录初始无行情。打开[数据源](http://127.0.0.1:8767/#sources)看分源进度、时间和缺口。历史月报按批补取。某个来源失败时已有数据保留，刷新按钮可以重试。网站只监听本机 `127.0.0.1:8767`，不要将这个个人研究实例代理到公网。
- **仓库内容**　克隆仓库或下载源码后，首次运行会在本机建立独立数据目录。仓库提供程序、说明、经整理的公开观点索引、前端依赖和测试。账户配置、个人盐值、私有样本及行情库均保留在本机。

## 第一次走读

| 打开页面 | 可以核对什么 |
| --- | --- |
| [市场总览](http://127.0.0.1:8767/#overview) | 指数点位、交易情绪、社交覆盖、估值和四指数对比。点铃铛查看异常，点「溯源当日」核对日期和分母。 |
| [社交情绪](http://127.0.0.1:8767/#social) | 逐平台查看股票讨论量、增速、首次出现作者、进取与恐慌表达。小红书、跨平台情绪和梭哈意愿分开检验。 |
| [李大霄观点](http://127.0.0.1:8767/#views) | 查看公开时间、核验依据、方向、强度、适用市场与变向情况。未核实候选不计分。 |
| [估值与下跌](http://127.0.0.1:8767/#valuation) | 比较 PE、PB、股债收益率差、相似阶段及跌幅达到 20% 的历史区间。查看月报参照和估值口径。 |
| [恐惧与贪婪](http://127.0.0.1:8767/#fear) | 拆开动量、波动率、成交量与换手率、市场宽度、融资。VIX 单列，历史样本缺项时可查有效权重。 |
| [历史回测](http://127.0.0.1:8767/#backtest) | 先看实际事件和非重叠窗口，再比较未来 5、20、60 个交易日收益、最大回撤及波动率。可改阈值、时间切分、查看独立预测检验并导出。 |
| [数据源](http://127.0.0.1:8767/#sources) | 查看采集日志、指标手册、原始出处，下载空模板并导入获准的 CSV。 |
| [研究问答](http://127.0.0.1:8767/#ai) | 试问「李大霄是反向指标吗」或「哪些指标有独立预测力」。先用本地计算，再从回答的证据跳回检验。 |

## 怎样解释读数

1. 恐贪分 F 和跨平台情绪 B 分别衡量交易行为与样本中的表达。**综合市场温度 = 0.5 × F + 0.5 × B**，两项同日有效才发布。0–100 表示相对位置，不能直接解读成涨跌概率。小红书指数与俗称的「宝妈指数」使用本项目公开的研究定义，无法确认与付鹏提及的原始算法一致。系统不推断作者的家庭身份。
2. 默认要求每个平台每天至少 10 条合格股票讨论，过去 60 个交易日中至少 20 个有效日，跨平台至少两家达标。没有获准的小红书、微博和抖音连续主帖样本时，这些检验不能得出结论。V2EX 的有限公开样本独立显示。分平台接口和导入说明见[社交来源](docs/social-sources.md)。
3. 最新估值按观测日展示，回测按能获得信息的日期对齐。历史重建中部分发布时间采用保守估计，首次采集前的历史修订无法完全恢复。「本机留痕」只使用当天实际保存、参数一致的快照。旧闻回顾、事后确认的低点、月报 PB 参照和相似阶段都不能充当当时已知的实时预测。
4. 默认将前 70% 时间留作开发期，后 30% 作样本外检验。信号日的下一个交易日收盘进入观察。窗口重叠、样本偏差、多次比较和数据源变化会影响结论。结果基于价格指数，不含分红、费用与滑点。请用作研究记录，不能据此直接推算可交易收益。

## 接入数据和模型

从「数据源」下载 `social`、`opinions`、`valuation` 对应模板。保留列名、时区和可核验的出处。只导入有权使用的数据，先备份本机库。支持对接已授权的 HTTPS 数据服务，按平台设置 `PRISM_XHS_API_URL`、`PRISM_XHS_API_TOKEN`、`PRISM_XHS_API_MAP`。微博与抖音分别把 `XHS` 换为 `WEIBO` 和 `DOUYIN`。字段、批次、时间和匿名化规则见[数据字典](docs/data-dictionary.md)与[平台接入](docs/social-sources.md)。

默认问答只在本地做统计。选择外部模型并提交问题后，服务端才发送系统提示、问题和本次汇总证据，可能产生费用。请勿在问题里填写账户信息、原帖或个人资料。DeepSeek 优先从 `PRISM_DEEPSEEK_FILE` 指定的文件读取，默认查找当前用户桌面的 `deepseek配置.txt`，只认官方接口对应的凭据。文件不存在时才读取 `DEEPSEEK_API_KEY`。可改用其他 HTTPS 兼容服务，详见 [AI 配置与证据约束](docs/ai.md)。

## 本机目录与常用命令

`.runtime/prism.sqlite` 保存观测、来源、导入结果和快照。`.runtime/anonymize.salt` 用于同一研究库内对作者去重。迁移前请停止服务，再完整备份 `.runtime`。`PRISM_HOME` 可指向其他本机数据目录。对照 [默认参数](config/defaults.json) 在 `.runtime/settings.json` 中写需要修改的字段，重启生效。例如 `{"daily_time":"21:10","alert_level":85}`。更改窗口或权重会改变分数可比性。

下列命令从项目根目录的 PowerShell 运行。日常用网页即可。要单独运行写入命令，请先停止网站，避免两个进程同时采集和缓存不同的结果。

```powershell
.\.venv\Scripts\python.exe -m prism status
.\.venv\Scripts\python.exe -m prism update
.\.venv\Scripts\python.exe -m prism update --full
.\.venv\Scripts\python.exe -m prism import --kind social --file "D:\data\authorized.csv"
.\.venv\Scripts\python.exe -m prism --open
.\.venv\Scripts\python.exe -m prism stop
```

`update --full` 会重新请求可取得的历史，保留首版记录和来源边界，不能恢复平台从未开放的数据。导入文件路径请换成本机实际文件，另支持 `--kind valuation` 和 `--kind opinions`。

## 复现与文档

已取得行情后运行 `.\.venv\Scripts\python.exe scripts\report.py`，从现有库重算 `artifacts/实证检验.html`、`artifacts/实证检验.md`、`artifacts/各指标检验.csv` 和 `artifacts/statistics.json`。双击 HTML 文件可在离线状态切换观察期限、比较收益和查阅问题。可指定 `--out` 写入新目录，避免覆盖已有报告。输出中无样本的统计量为空。新采集、修订或参数调整都会改变结果。

保持本机服务运行，在同一快照下使用 `.\.venv\Scripts\python.exe scripts\audit_report.py` 独立核对分组、日期、收益、回撤、波动率和非重叠计数。复核使用本机 API 提供的信号和库中的首版收盘价，不调用回测函数。

- [实际测试记录和复现步骤](docs/test-results.md) · [指标与权重](docs/indicators.md) · [事件、区间和预测增量](docs/backtesting.md) · [文献与开源项目核查](docs/research.md)
- [市场数据](docs/market-sources.md) · [估值来源](docs/valuation-sources.md) · [PB 月报档案](docs/pb-archive.md) · [中债曲线](docs/bond.md)
- [中文文本分类](docs/sentiment.md) · [历史社交数据评估](docs/social-datasets.md) · [观点核验方法](docs/opinion-sources.md)

`prism/` 包含 FastAPI、本机 SQLite、采集和计算，`web/` 包含前端，`tests/` 包含隔离测试。项目代码采用 [MIT 许可](LICENSE)。前端依赖随附 [Three.js 与 RoomEnvironment 的 MIT 许可](web/vendor/three/LICENSE)、[Apache ECharts 许可](web/vendor/echarts.LICENSE)及[声明](web/vendor/echarts.NOTICE)、[Inter 字体许可](web/vendor/inter-LICENSE)。各数据提供方保留其数据权利，公开可访问不等于允许任意再发布。
