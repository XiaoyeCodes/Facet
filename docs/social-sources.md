# 社交主帖的来源与导入

截至 2026 年 12 月 22 日，默认可直接更新的中文社区样本来自 V2EX。小红书、微博和抖音支持导入获准的主帖 CSV，也能通过已获授权的数据服务接入。三家平台的官方说明页均已在本机读取，尚无已授权的线上主帖数据。没有数据时应显示缺失，不能记录为 0 条或 0 分。

## 哪些数据可以免登录查看

[社交情绪页](https://facet-ashare.zhangxiaoye042.chatgpt.site/terminal/#social)无需登录。2026 年 12 月 23 日首次云端发布时，V2EX 的 12 月 22 日批次共有 20 个主帖，筛选后 4 条 A 股讨论、4 个作者账号。后续读取会去重。该样本不计入宝妈指数。三平台没有同口径的授权数据，个人登录不解决历史覆盖与公开展示权限。请勿提供密码、验证码或 Cookie。

本机「社交情绪」可按需查询[上交所个人开户月报](https://www.sse.com.cn/aboutus/publication/monthly/investor/)。按沪市 A 股个人新开户数统计，以户为单位，环比和同比按准确月份匹配。2026 年 12 月 23 日免登录实测覆盖 2021 年 1 月至 2026 年 11 月共 71 个月。历史报表的查询时间不能代替原始发布时间。该项只在本机展示，不参与评分或回测。公开版提供官方链接。

## 实测范围

| 来源与依据 | 实测结果 | 采样边界与许可 |
| --- | --- | --- |
| V2EX [站方节点接口说明](https://www.v2ex.com/t/1187622) · [公平使用规则](https://www.v2ex.com/p/7v9TEc53) · [社区规则](https://www.v2ex.com/about) | 北京时间 2026-12-22 15:45 起按 [股票](https://www.v2ex.com/api/topics/show.json?node_name=stock) 和 [投资](https://www.v2ex.com/api/topics/show.json?node_name=invest) 两个节点各取一页，分别收到 10 条公开主帖，合计 20 条、18 个账号。发帖日分布在 11 月 9 日至 12 月 19 日。多个时点读取成功，尚未验证连续多日覆盖 | 站方鼓励 API 用于学术研究。项目仅在本地分析文本，展示统计和原帖链接，不转载全文。旧版接口有截断，实测页长不保证固定，不翻页、不取评论。每次刷新最多请求两次，本进程对 v1 设置每滚动小时 120 次上限。其他进程可能共用同一 IP 的配额 |
| 小红书 [授权范围](https://openaccount.xiaohongshu.com/docs/scope) · [聚光 Marketing API](https://ad.xiaohongshu.com/openApiDoc?articleId=3047&categoryId=761) | 文档可读，尚未取得主帖或历史序列 | 2026-12-14 的权限表将 `read_notes` 和 `read_topic_notes` 列为内测。前者读取获授权用户的笔记，后者用于话题热门笔记展示。聚光的广告账户报表无法提供全站独立发帖人数 |
| 微博 [商业数据 API](https://openapi.sc.weibo.com/) | 文档可读，尚未取得主帖或历史序列 | 按关键词获取博文需要商业配额。需明确原创、转发与评论的边界。热词提及数与热搜名次不进入帖子分母 |
| 抖音 [权限调整公告](https://developer.open-douyin.com/forum/bulletin/post/672d828be9f6234d658c8dd2) · [热点视频说明](https://developer.open-douyin.com/capacity-center-page/capacity-detail/7180573594794065975) | 文档可读，尚未取得视频说明或历史序列 | 公告说明移动和网站应用自 2024-11-05 停止新增热点等权限申请，11-29 起分批回收。热点值综合多种行为。独立视频说明和有权使用的转写才可作为文本样本 |

V2EX 的 20 条为两个节点在一次截面中可见的全部主帖，含其他市场、工具介绍等内容。比如[讨论交易机制的主帖](https://www.v2ex.com/t/1264307)和[介绍看盘工具的主帖](https://www.v2ex.com/t/1255675)都提到 A 股，仅凭关键词无法判断作者有加仓意向。该来源单列为截断样本，不计入小红书、微博、抖音的多平台分数。不能用首轮抓到的旧帖数量解释当日发帖量，也不能据此推断平台总体、真实持仓或人数。

北京时间 2026-12-22 15:56 左右用独立临时库复核，20 条原始主帖中，规则排除 1 条营销内容、4 条市场不明确的股票讨论，剩下 15 条样本中有 4 条明确涉及 A 股，来自 4 个账号。其余样本含非股票或其他市场的内容。因为接口截断，未发布股票占比、热度分位或情绪分。固定批次重复写入新增 0 条，首次采集之前的查询也返回 0 条。以上是一次规则输出，未完成独立人工标注，不能据此估计分类准确率。

## 导入已授权的 CSV

使用 UTF-8，兼容 BOM。首行列名如下，列顺序可调整。正文有英文逗号、换行或双引号时按标准 CSV 引用。

```csv
platform,post_id,author_id,text,published_at,available_at,source,url,scope,sampling
```

| 字段 | 填写规则 |
| --- | --- |
| `platform`、`source` | 都填同一平台代码 `xhs`、`weibo`、`douyin` 或 `v2ex`。`source` 值可空，自动采用 `platform` |
| `post_id` | 同平台内稳定的主帖标识。请按文本保存，避免电子表格截断长整数 |
| `author_id` | 同平台内稳定的作者代号。避免录入姓名、联系方式、原始账户资料。一个代号只表示一个样本账号 |
| `text` | 获准用于本地研究的标题与正文或视频转写。仅在内存中做分类与去重处理。不要导入私密内容、评论、热榜或词频总数 |
| `published_at` | 原帖首次发布时间。必须包含时区，例如 `2026-01-10T16:30:00+08:00` 或 `2026-01-10T08:30:00Z` |
| `available_at` | 首次能获得该条内容的时间。仅在有当时留存记录或可核对的供数日志时填写。无法证明则留空，系统使用本次导入时间。程序校验发布时间 ≤ 可得时间 ≤ 本次导入时间，无法自行验证历史凭据 |
| `url` | 对应平台的 HTTPS 原帖链接。仅接受平台域名及部分常用官方短链接，去掉查询参数和片段。部分原帖可能因权限或时效无法重新打开 |
| `scope` | 给抽样方案命名并标版本。分别记录查询词、排序、节点、时段、页数、是否仅主帖。方案有变时改版本名 |
| `sampling` | `general` 仅用于覆盖稳定并有非股票内容作分母的采样。`keyword` 用于同一范围的固定关键词检索，只比较匹配量。`truncated` 用于仅有前几页、排序变化、全部样本不可见或口径不确定的情形 |

同平台、同主帖标识在单次 CSV 中完全相同的记录合并，冲突或无效行使整批导入失败。跨次刷新依靠数据库的主键保留首次出现的特征。数据库用本地密盐处理帖子和作者标识，保存衍生特征、时间、采样口径和原帖链接。链接仍可能指向公开账号，应限制数据库、备份和导出文件的访问。导入源文件由持有人按获准期限管理。

## 接入已经获得许可的数据服务

此处是项目约定的 HTTPS JSON 适配器。它不代办平台申请，不接入网页内部接口。只有在合同允许获取、统计、保存衍生标签及展示原帖链接，并且接口支持下列格式时才使用。需其他认证流程的来源可由获准的数据服务完成转换，或按 CSV 导入。

在启动服务的进程环境中按平台设置三项变量。小红书使用 `PRISM_XHS_API_URL`、`PRISM_XHS_API_TOKEN`、`PRISM_XHS_API_MAP`，微博和抖音将 `XHS` 换成 `WEIBO` 或 `DOUYIN`。不配置该平台时三项均留空。密钥通过运行环境安全注入，不写进项目、URL、映射、CSV 或日志。

- `URL` 填数据服务提供的 HTTPS 地址，不含凭据、片段或查询。仅请求一次 GET，不跟随重定向。
- `TOKEN` 填已授权的短期访问令牌。程序只在请求头中添加 `Authorization: Bearer …`。
- `MAP` 填 JSON 字符串。最简为 `{"scope":"授权样本-v1"}`，默认读取响应的 `rows` 数组，采用 `truncated`，每行包含 `post_id`、`author_id`、`text`、`published_at` 和 `url`。远端时间还可用 10 位整数秒或 13 位整数毫秒。下例演示嵌套数据结构的字段映射，具体字段以供数方文档为准。

```json
{
  "scope": "股票固定词·发布时间降序·版本1",
  "sampling": "keyword",
  "items": "data.posts",
  "has_more": "data.more",
  "params": {"q": "炒股", "limit": 100},
  "fields": {
    "post_id": "id",
    "author_id": "author.alias",
    "text": "body",
    "title": "title",
    "published_at": "created",
    "url": "canonical_url"
  }
}
```

适配器每次仅取一批，不追逐游标。若 `has_more` 指定的字段为真，或未指定时顶层 `has_more` 为真，本批改为 `truncated`。若服务无此字段且限制返回条数，请主动使用 `truncated`。单次响应上限 8 MiB，网络超时 12 秒。远端返回的旧帖首次可得时间一律取本次接收时刻。配置、权限、响应或网络异常时保留其他独立来源的结果，不记为零。授权适配器已通过离线协议测试，尚未使用真实商业令牌联调。

## 查过但未纳入的历史数据

- [微博股票数据集](https://huggingface.co/datasets/Matthewfung/weibo_stock_2024)的[字段和分片元数据](https://datasets-server.huggingface.co/info?dataset=Matthewfung/weibo_stock_2024)列出主集 223,938 行、扩展集 818,679 行。数据集标记 Apache-2.0，包含 IP 等非研究所需字段，缺少逐帖首次可得时间与采样授权说明。只检查元数据，未取内容。
- [小红书公开样本](https://huggingface.co/datasets/everyinfra/xiaohongshu-notes-comments-sample-2026)的[元数据](https://datasets-server.huggingface.co/info?dataset=everyinfra/xiaohongshu-notes-comments-sample-2026)列出 5,819 行，涉及笔记和评论，未证明是稳定的 A 股主帖采样。仅核对发布者的 CC BY 4.0 标记和结构。
- [StockB 金融情感基准](https://huggingface.co/datasets/TheFinAI/zh-stockb)需登记并同意引用条件，任务标签为积极、中性、消极，无法直接验证怕踏空、满仓等具体意向。[GubaSenti 论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC7909732/)可用于对比研究方法，股吧样本和目标三平台的采样范围不同。

这些候选数据没有进入看板、训练或回测。若没有逐条可证的历史留痕，从本地实际采集时刻开始积累样本。可用 `.venv\Scripts\python.exe -m pytest -q tests/test_social_sources.py` 离线复核导入、来源中断、时间校验、限流和授权适配。
