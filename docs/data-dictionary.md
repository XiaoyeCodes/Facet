# 数据字典和本机接口

## 导入前

从「数据源 → 接入授权数据」下载对应的空模板。文件须为 UTF-8 编码的 CSV，可带 BOM，最大 12 MB。每批 1 至 100,000 条有效记录。保留标识符前导零。时间戳须带明确时区，例如 2026-12-21T18:30:00+08:00。系统按北京时间处理。不要将凭据、电话、私信、敏感身份或无权使用的内容写入 CSV。

每一批在写入前校验。数据库写入错误会回滚本批，不影响其他批次。重复抓取不会变成新数据。最近读取时间表示来源返回了已接收的记录，重复也算读取。它不表示样本一定覆盖到当天。更新日志与快照可以留作复查。

## 一　授权社交主帖

| 字段 | 说明 |
| --- | --- |
| platform, source | xhs、weibo、douyin 或 v2ex，二者一致。source 留空则采用平台代码 |
| post_id, author_id | 各平台内稳定的原帖和作者代号。使用匿名代号，跨站不尝试合并身份 |
| text | 许可范围内的标题、正文或视频描述。在本机提取规则特征，不落库原文 |
| published_at | 主帖发布时间 |
| available_at | 首次有权使用此记录的时间。留空按导入时刻。补录历史必须能证明当时可得，否则不回填 |
| url | 对应平台的 HTTPS 原帖 URL。入库去除查询和片段 |
| scope | 标识采样版本、平台范围与关键词清单。规则变化必须更新 |
| sampling | general 为有完整分母的总体抽样，keyword 为固定关键词口径，truncated 为截断样本。热榜或最近一页不能冒充全量 |

主帖和作者代号在本机使用独立密盐生成匿名标记，原帖公开 URL 仍可用于核验。该处理降低直接暴露，不能保证不可重新识别。SQLite 数据库和密盐均不应上传。按「社交平台接入」给出的服务端环境变量配置许可接口，每个来源需要 URL、TOKEN、MAP。未配时跳过。只有合法且采样定义稳定的主帖可进入目标指数。

## 二　历史估值

模板字段顺序必须为 code,series,date,value,available_at,source,url。

- code 取 000300、000905、000852、000001。series 为 pe 或 pb。date 是估值所属日，YYYY-MM-DD。value 为有限正数倍数，须小于 1,000,000。
- available_at 不得早于观测日或晚于当前时间。source 使用 import_ 开头再接 1 至 28 个英数字或下划线。url 用公开 HTTPS 来源链接，不附加授权参数。
- 同批内相同来源、日期、基准和指标不可重复。新的修订保留时间戳，不反写历史信号。同口径全部导入后，在 .runtime/settings.json 内切换选用来源并重启。切换对四个基准生效。只有一个指数时其他基准该项留空，不与默认来源拼接。

例如已经有权使用并已导入来源 import_authorized 的 PB 历史时，本机设置可采用下列片段。片段只指定来源，不含估值观测。

```json
{"valuation_sources":{"pb":"import_authorized"}}
```

## 三　公开观点

| 字段 | 说明 |
| --- | --- |
| id, source, url | 事件唯一标识、来源编码、原件链接。核验已发现候选时使用相同原件链接 |
| published_at, source_available_at | 发表时刻、来源可证时刻。若仅精确到分钟且后者空白，采用该分钟结束 |
| available_at | 本系统或授权档案已留痕并核验的时间，留空按导入时刻。须依次满足发表 ≤ 来源可证 ≤ 核验 ≤ 当前 |
| kind, timestamp | 形式及可选视频时间码。视频、直播、播客等必须有时间码才可计分，例 00:01:20-00:01:55 |
| summary, reason | 自己撰写的简短概述和方向判断依据。请保留原件供复核 |
| scope, horizon, condition | 市场、期限和条件。仅范围明确为 A股 方可入分，单一行业或境外市场单列 |
| verified, direction | true 或 false，方向只能填 −2 至 2 的整数或空。CSV 负号用半角。未核验必须留空 |
| related_urls | 同一发言的其他可核验链接，用竖线分隔。重复转载不会增加权重 |

标注须经实际复核。上传已核验记录可升级未核验候选。系统不会以转载或后来的意见覆盖既有核实事件。来源和时间码规则见观点文档。

## 本机 API

服务默认地址为 http://127.0.0.1:8767/ 。只绑定回环地址，供当前电脑研究。写操作必须由同源页面或本机脚本提交请求头 X-Prism 值 local。没有多用户认证或公开网络部署配置。不要将本机端口转发到公网。

| 请求 | 返回或用途 |
| --- | --- |
| GET /api/meta、/api/status | 非敏感配置、可用信号名、模型配置状态，或当前更新进度及近期任务 |
| GET /api/overview?code=000300 | 截面、最近收盘、因子贡献、预警、相似阶段、下跌事件与月报档案 |
| GET /api/history?code=000300&length=252&fields=close,fear | 日期列与等长数值列。0 表示完整历史，字段不传表示全部。空值为 null |
| GET /api/compare、/api/trends?code=000300&length=252 | 最新四个截面，或同一区间的相对价格与温度曲线 |
| GET /api/trace?date=YYYY-MM-DD&code=000300 | 指定交易日的输入、来历、排名计数。vintage=recorded 只查同日快照 |
| GET /api/social、/api/opinions、/api/sources | 平台聚合、公开观点与来源运行状态 |
| GET /api/backtest?signal=fear&threshold=80&split=0.7&vintage=history | 5、20、60 个交易日的对照、敏感性及最近事件。全量事件用导出接口 |
| GET /api/independent?horizon=20&split=0.7&vintage=history | 收益预测增量和训练期联系最强的其他指标。回顾观点不参与 |
| GET /api/template/social、/api/template/valuation、/api/template/opinions | 三类 CSV 空模板 |
| POST /api/import/类别 | 请求体为 CSV 纯文本。返回读取数、写入数和来源编码 |
| POST /api/update | 异步增量更新。full=true 请求公开历史，月报按缺口分批。已有任务返回 409 |
| POST /api/ask | JSON 提交 question、signal、code、horizon、remote。默认 remote 为 false，开启时只对外发送问题与数值摘要 |
| GET /api/docs/文档名 | 文档 UTF-8 原文，不带 .md 后缀 |

## 导出

GET /api/export/种类，默认使用配置中的基准。历史检验可同时传 code、signal、threshold、split、horizon、vintage。vintage 可选 history（历史重建）或 recorded（当日留痕）。所有 CSV 使用 UTF-8 BOM。导出是结果归档，导入请使用空模板。

- history 为按可得日期对齐的数据与全部因子，archive 是单列的事后 PB 月报记录，snapshots 为留痕 JSON，social 为平台汇总，opinions 为去重观点。
- rows 是分组统计，events 为每个窗口的实际入场和期末日期，sensitivity 为门槛扰动，independent 为样本外预测误差。period 的 train、test、all、purged 分别为开发期、样本外、全期及跨界窗口。回测表中的 pp 是百分点。
- close 为价格指数点位，volume 为股，amount、margin_buy 为元。pe、pb 为倍数，bond10 和年化波动率为百分数。涨跌幅 1 表示 1%，不是小数 1。缺失字段导出为空。绝对分数范围 0 至 100，fear_coverage 为 0 至 1。
- 本地文件位于 .runtime 下。prism.sqlite 使用 WAL 日志。停止进程后备份整个目录，保留 anonymize.salt 与设置，否则无法稳定去重。不要用其他库的密盐覆盖本机。模型凭据由环境变量或本机独立文件提供，不写入数据库。
