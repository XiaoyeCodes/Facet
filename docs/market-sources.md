# A 股交易情绪与海外波动率数据

本文记录 `prism/sources/market.py` 第 1 版数据口径。2026 年 12 月 22 日从本机实测，时间均为北京时间，注明美东时间的除外。下表的截止日期是观测日。数据何时能参与计算由每条记录的 `available_at` 决定。

## 已取得的数据

| 来源及记录键 | 单位与采样 | 实测历史区间 | 本次取得 | 最近核验 |
| --- | --- | --- | ---: | --- |
| [中证指数日报样例](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/researches/files/zh_CN/csiindexdailyreport20261221.pdf) · `000300 / breadth` | 成分股上涨家数占比，日度，% | 2026-09-15 至 2026-12-21 | 63 天 | 15:58 |
| 同一日报 · `000300`、`000905`、`000852` 各自的 `turnover` | 日换手率，% | 2026-09-15 至 2026-12-21 | 各 63 天 | 15:58 |
| [上交所融资融券汇总](https://www.sse.com.cn/market/othersdata/margin/sum/) · `ALL / margin_buy` | 沪市融资买入额，日度，人民币元 | 2010-03-31 至 2026-12-21 | 4,063 天 | 16:00 |
| [Cboe 历史文件](https://www.cboe.com/tradable_products/vix/vix_historical_data) · `ALL / vix` | VIX 收盘点位，日度，年化百分数 | 2004-01-02 至 2026-12-21 | 5,814 天 | 16:00 |
| [深交所交易日历样例](https://www.szse.cn/api/report/exchange/onepersistenthour/monthList?month=2026-12) · `szse_calendar` | 日历日期与交易标志，按月查询 | 实测 2026 年 9 至 12 月 | 4 个月 | 16:00 |

所有价格指数的收盘价、成交量和成交金额由行情模块提供。这里的 `ALL` 表示跨基准共用，沪市融资只覆盖上海交易所，VIX 对应美国市场。日历只用于选取日报和核对下一交易日，没有独立分数或观测记录。测试结果反映本机本次可达性，来源均未承诺接口稳定性。

## 中证日报

中证官网与单份 PDF 均能打开。每个报告日下载一份文件，按报告内的指数名、日期和代码定位。只读取前三页，三个指数共享同一份解析结果。首批限最近 64 个符合条件的交易日，日常按更新器给出的时间范围补取。首批实测取得其中 63 天，[2026-12-17 日报](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/researches/files/zh_CN/csiindexdailyreport20261217.pdf) 两次核验均返回 HTTP 404。未以相邻日期代替。2025-12-31 单份文件也能读取，但更早的 2021-12-31、2015-12-31 同路径返回 404，不能据此推定整段连续历史。

- **上涨占比**采用当期报告的沪深 300 指数样本。公式为上涨家数 ÷ 公司家数 × 100，平盘保留在分母。公司家数应为 300，且涨、跌、平盘家数之和应等于公司家数。三项都来自同日原表，避免使用最新成分回填历史。只保存占比与原表链接。上涨范围越大，市场参与越广。大盘股样本不能代表全部 A 股。
- **日换手率**直接读取报告在各指数行披露的换手率百分数。核验日期、代码、简称、百分数字段个数及最后一列。沪深 300 还需与第 1 页的数值一致。报告没有列明该字段的精确分母和逐项计算方式，故不自行从成交量或流通市值反推。换手升高可能同时出现在追涨和恐慌抛售中，单项只描述活跃度。
- **发布时间**按观测日的下一自然日 09:30 与服务器 `Last-Modified` 中较晚时间处理。文件时间缺失时采用本机核实时间。PDF 创建时间不能证明文件已可下载。非交易日由对齐模块映射到后续首个可用的 A 股交易日。

手算样例可查[2026-12-21 日报第 1 至 3 页](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/researches/files/zh_CN/csiindexdailyreport20261221.pdf)。涨 158 家、跌 138 家、平 4 家，合计 300 家。上涨占比为 158 ÷ 300 × 100 ≈ 52.67%。当日沪深 300、中证 500、中证 1000 换手率分别为 0.41%、1.14%、2.02%。服务器文件时间为 12 月 22 日 08:30，研究端采用 12 月 22 日 09:30。程序存储的 0.41 已是百分数，不再乘 100。

中证 500、中证 1000 的成分股涨跌家数，以及上证综指的成分股涨跌家数、日换手率在所核验的日报中没有对应字段。[上交所股票成交概况](https://www.sse.com.cn/market/stockdata/overview/day/)可读取市场股票汇总及流通换手率，其样本和分母与[上证综合指数编制方案](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000001_Index_Methodology_cn.pdf)下的指数成分口径不能直接等同。这些缺口保留为空。

## 沪市融资

[上交所公开汇总表](https://www.sse.com.cn/market/othersdata/margin/sum/)可浏览，按日期查询能得到多年的日度汇总。信用交易日期取 `opDate`，融资买入额取 `rzmre`，保持元单位。核对汇总记录不含个券代码，检查分页总数、日期边界、重复值和非负金额。实测单次至多 2,000 行，因此按六个自然年分段查询。融资买入额包含符合条件的 ETF 等证券，受标的范围、制度和成交规模影响。买入额增加可能反映杠杆需求升温，不能解释为净增仓。

据[上交所第 9 号业务指南第七章](https://www.sse.com.cn/lawandrules/guide2025/stock/jyglywznylc/zn/c/c_20230404_10797853.shtml)，前一交易日汇总在下一交易日开市前披露。研究端统一按下一交易日 09:30 可用，历史实际分钟级发布记录未逐日验证。下一交易日优先用后续汇总记录日期核对，查询区间末尾可多取 20 个自然日用于识别日期，不输出额外日期的金额。最后一条若没有后续日期，则用深交所公开交易日历核对，无法核实时取本次读取时间。例子为 2026-12-21 沪市融资买入 76,164,878,106 元，折合约 761.65 亿元，12 月 22 日 09:30 起可用。

[深交所融资融券交易信息](https://www.szse.cn/disclosure/margin/margin/index.html)的单日报表也可读，2026-12-21 的 `jrrzmr` 为 633.45 亿元，原表只显示至小数点后两位。该接口一次查一天，未批量取得同长度日序列。为保持一条连续可比的历史，未把深市抽样加入沪市序列。深交所[公示时间说明](https://investor.szse.cn/knowledge/stock/margin/t20190724_568897.html)与沪市的下一交易日口径相符。

## 海外参照

[Cboe 历史页](https://www.cboe.com/tradable_products/vix/vix_historical_data)和页面所列[官方 CSV](https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv)均可读。文件包含 1990-01-02 至 2026-12-21 共 9,342 条日记录。按[官方方法文件第 4、5 节](https://cdn.cboe.com/resources/indices/governance/Volatility_Index_Methodology_Cboe_Volatility_Index.pdf#page=8)，现行指数发布于 2003-09-22，研究端排除更早的回算历史。默认请求从 2004 年起。

取美东交易日 `DATE` 及 `CLOSE`。该指标由标普 500 指数期权报价推算未来 30 天波动，按年化百分数表达，常规现货指数播报约至纽约时间 16:15。[Cboe 对期限和年化的解释](https://www.cboe.com/insights/posts/inside-volatility-trading-breaking-down-the-vix-index-and-its-correlation-to-the-s-p-500-index/)说明了波动率与方向预测的区别。2026-12-21 收 17.00 点，对应约 17% 的年化隐含波动率。VIX 只作境外风险参照，不纳入 A 股评分。

CSV 更新时间可能晚于指数收盘。2026-12-22 实测文件修改时间为北京 10:11:04。历史逐日文件发布时间不可追溯，采用观测日纽约时间 23:00 作为保守估计，由 `America/New_York` 时区换算成北京时间次日 11:00 或 12:00，最新一条另取与文件修改时间中较晚者。上述 12 月 21 日记录按 12 月 22 日 12:00 到达。在该时点前不可用于回测或展示为已知信号。

节假日另作处理。Cboe [部分节假日仍开设全球交易时段](https://www.cboe.com/about/hours/us-options)，但当日可能不发布指数数据文件，例如 [2024-06-19 的服务公告](https://cdn.cboe.com/resources/schedule_update/2024/Cboe-U-S-Indices-and-Theoretical-Options-Pricing-Service-Juneteenth-Holiday-Reminder.pdf)。本次 CSV 覆盖同期纽交所 5,779 个常规交易日，另有 35 个常规休市日的记录。保留其观测日期，按下一纽交所常规交易日纽约时间 23:00 估计可用时间。例如 2024-06-19 观测在北京 6 月 21 日 11:00 后才可使用。此项仅用于控制发布时间不明的风险，不能证明这 35 天均延迟发布。

## 访问与使用边界

使用公开页面、下载链接及其公开报表，未使用登录、付费接口或代填凭据。只面向本机个人非商业研究。交易所和指数公司保留内容权利，未经许可不转载、转售或对外发布。参见[上交所法律声明](https://www.sse.com.cn/home/legal/)、[深交所法律声明](https://www.szse.cn/application/laws/index.html)及[中证指数法律声明](https://www.csindex.com.cn/#/disclaimer)。[Cboe 网站条款第 2 条](https://www.cboe.com/terms/)限定个人非商业用途下的浏览、打印和单份下载。请勿对外分发文件、原始序列或基于其开发金融产品。另测的东方财富公开页和腾讯行情未纳入正式源，下载可达性不足以确定许可，参见[东方财富法律声明](https://about.eastmoney.com/home/legal)。

每个来源独立报告错误。中证日报连接超时、缺页、日期不符或字段校验失败时保留其他已核验项。连续失败 3 次或单批日报达到 270 秒预算后不再发起下一份请求。已明确拒绝访问或限流时终止该批次。2026 年 9 月部分日期首次下载未完成，后续按缺失日期补查成功。所有样本只取实际取得的记录。自动测试使用内存构造响应，执行 `.venv\Scripts\python.exe -m pytest tests/test_market_sources.py -q` 即可复核。

实测从 2026-12-16 到 12-22 增量重取四组代码，返回 20 条记录，日期、来源、可用时间和数值全部与首批一致。三个基准共用四次日报请求，含一份缺失文件。用 `exchange-calendars 4.13.2` 独立核对，4,063 条沪市融资观测的日期和可用日期分别与 `XSHG` 的交易日和下一交易日一一吻合。美股常规交易日按 `XNYS` 检查。
