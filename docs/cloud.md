# 公开站每日更新

[数据源页](https://facet-ashare.zhangxiaoye042.chatgpt.site/terminal/#sources)列出最近采集、生成时间和来源提示。[公开版本记录](https://facet-ashare.zhangxiaoye042.chatgpt.site/feed/current.json)给出当前批次、生成时间、行情日和部分缺失标记。[任务日志](https://github.com/XiaoyeCodes/Facet/actions/workflows/facet-daily.yml)可以查到发布前失败的尝试。

## 运行方式

每天生成四个基准的抄底回测文件。发布前检查原有 216 组策略及 324 组参数的持有日期、去重间隔、收益和回撤，核对原版 10 分与 20% 的逐笔一致性。发布后回读四份公开文件并比对。见[参数组合与时间切分](bottom.md)。

1. GitHub Actions 在北京时间每天 20:35 和 22:35 触发。第二次检查若发现当天已有完整的定时发布，就跳过采集。部分可用、首次未成功或漏跑时会再试。手动执行不会取消当晚的定时任务。周末和休市日也运行，行情日取最近已经收盘的交易日。
2. GitHub 托管的 Ubuntu 执行器读取当前版本并恢复专用云端库。每轮在空目录中运行，重用此前的行情版本、去重标记、观点记录和已确认的交易日历。本机无需开机。公开站没有访问用户电脑或本机 API 配置的通道。
3. 运行 `python -m prism update`，再运行 `python -m cloud.export_public`。收集公开市场数据、可核验公开观点与 V2EX 独立样本。没有平台授权时，小红书、微博、抖音及依赖它们的综合指标保持缺失。详见[社交数据口径](social-sources.md)。
4. 校验四个指数的行情日、收盘价、交易情绪、历史连续性、5/20/60 日结果和所有回测网格。用公开前端代码复核 1,560 组参数组合与 72 组统计问答，同时校验四个基准共用的散户狂热得分与独立切分日期。发布日期不允许倒退。收盘数据缺失、关键校验失败或交易日历无法确认时，公开站保留上次成功版本。辅助来源异常单列提示，允许其他结果更新。
5. 私有状态写入 R2 后下载核对。公开结果只含白名单导出内容，压缩后独立写入。Worker 核验父版本、文件名和长度，使用条件写入切换当前版本。随后回读公网的四个看板、配置和来源，与本次生成内容对比。若切换后回读失败，任务会报错，需核对当前版本，系统不会自动回滚一次已经完成的切换。
6. 浏览器每次打开锁定一个版本，前台每五分钟及重新进入页面时检查新版本。对话框打开或提问尚未提交时推迟自动刷新。保留初始研究快照及近期版本。旧页找不到过期批次时请刷新。

## 上线验证

2026 年 12 月 23 日收盘前在 GitHub 托管环境执行[首次发布](https://github.com/XiaoyeCodes/Facet/actions/runs/51241833299)和[第二次发布](https://github.com/XiaoyeCodes/Facet/actions/runs/51242238918)，分别核对 332、312 条输入，均无新增。第二轮从第一轮云端存档恢复，网页回读可见两轮记录。四个指数的行情截至 12 月 22 日。中证 12 月 17 日日报曾返回 404，另一次读取遇到网络故障，辅助字段保留缺失标记。后续增加了交易日历临时网络故障重试。一共 400 项离线测试通过。手动触发验证了采集、核验、发布和恢复流程，定时触发时间以工作流日志为准。

## 维护

- [GitHub 定时任务规则](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)说明排队可能延迟，公共仓库连续 60 天无活动会自动停用定时任务。请在 Actions 中检查启用状态。可使用 Run workflow 手动补跑，勾选 probe 只测试来源连通性。工作流只允许原仓库 main 分支执行，权限为只读代码。
- 网页显示 36 小时以上未生成时标出延迟。先看 Actions 中最近一次错误，再查数据源页是否部分可用。核实来源后补跑。历史可见时间无法确认的样本不补造。
- 更新凭据只用于站点固定地址，禁止重定向。随机 48 字节生成无填充的 URL 安全 Base64 字符串，GitHub Actions secret 使用 `FACET_PUBLISH_KEY`，站点 secret 使用该字符串 SHA-256 的小写十六进制值 `FACET_PUBLISH_HASH`。轮换时同步修改两端并重新部署站点环境。不要把凭据写到仓库、前端或日志中。采集子进程不会继承发布密钥。
- 公开站默认不接入第三方私有样本。不得把个人数据库、Cookie 或 API 配置作为初始状态。授权样本和外部模型仍仅用于独立本机实例。切换到可公开转载统计的数据服务前，需要核准公开展示权、字段和历史覆盖，再调整导出白名单。

## 重建与验证

现有站点无需重复初始化。代码入口为 [daily.py](../cloud/daily.py)、[工作流](../.github/workflows/facet-daily.yml)及 [Worker](../cloud/site/worker/index.js)。开发时使用 Python 3.12 和 Node.js 22 或更高版本。

- 将 `PRISM_HOME` 指向仅含公开来源的独立库。执行采集和导出后，用 `node cloud/site/tools/check.mjs <公开库>/output/feed` 验证数据。离线测试运行 `python -m pytest -q tests`。
- 另建站点时，准备含独立 `.openai/hosting.json` 的干净暂存目录。声明项目 ID、R2 绑定 BUCKET、D1 为空，省略 static。执行 `python -m cloud.prepare_site <暂存目录> <公开库>/output/feed`，从 web 复用静态依赖，合并公开版页面和已核验初始数据。进入暂存目录运行 `node tools/check.mjs` 和 `node tools/build.mjs`。仅发布生成的 dist，使用站点独立环境配置。
- 初始化新站前，先更新固定域名和仓库限制。用专用云端库生成 `cloud.daily.archive`，经认证 PUT 到新站的 `/api/checkpoint/seed`，GET 复核一致后再打开定时工作流。此步骤只允许首次写入。私有存档和盐值永不进入网页目录。
