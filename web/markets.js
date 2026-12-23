import {
  E,
  I,
  num,
  pct,
  signed,
  delta,
  labelScore,
  brief,
  dot,
  badge,
  link,
  methods,
  btn,
  card,
  metric,
  tabs,
  chart,
  table,
  gap,
  rail,
  boxTitle,
  fullRange,
  saveCSV,
} from './ui.js';

export const describeRank = (m) =>
  !m?.n
    ? '尚未积累足够历史。'
    : m.rank === null
      ? `前序可比观测 ${m.n} 条，至少需要 ${m.minimum} 条。`
      : `${m.from_date} 至 ${m.to_date}，${num(m.n, 0)} 条可比估值中 ${num(m.less, 0)} 条更低、${m.equal} 条相等，按中秩计算为 ${pct(m.rank, 2)}。`;
const moodText = (d) => {
  const ranked = d.components.filter((p) => Number.isFinite(p.score)).sort((a, b) => b.score - a.score);
  if (!ranked.length) return '历史观测还不足以计算分位数。';
  const strong = ranked[0],
    weak = ranked.at(-1);
  return `${strong.name}得分最高（${num(strong.score, 1)}），${weak.name}最低（${num(weak.score, 1)}）。${d.latest.fear_coverage < 0.999 ? '部分因子缺少有效历史，按可用权重计算。' : ''}`;
};
export function compareTable(state) {
  const rows = state.compare.map((c) => [
    `<button data-action="benchmark:${c.code}" class="table-btn ${state.code === c.code ? 'selected' : ''}">${c.name} <small>${c.code}</small></button>`,
    num(c.latest.close),
    delta(c.latest.change),
    num(c.metrics.pe.value),
    pct(c.metrics.pe.rank, 2),
    num(c.metrics.pb.value),
    c.metrics.pb.day || '—',
    num(c.latest.fear, 1),
    c.asof || '—',
  ]);
  return card(
    '指数横向对比',
    table(
      ['指数', '收盘点位', '日涨跌', '滚动 PE', 'PE 分位', 'PB', 'PB 日期', '恐贪', '行情日期'],
      rows,
      '点击指数名称切换基准。估值采用各自最新公开值，历史窗口、估值口径及已实现的因子覆盖可能不同。',
    ),
    link('valuation', '估值对照'),
  );
}
function columns(state) {
  const key = state.column || 'pe';
  return `<div class="columns">${state.compare
    .map((c, i) => {
      const v = key === 'pe' ? c.metrics.pe.rank : c.latest.fear;
      return `<button data-action="benchmark:${c.code}" title="切换至${c.name}" class="col col-${i} ${c.code === state.code ? 'active' : ''}">
      <span class="col-well"><span class="col-body" style="height:${v ?? 0}%"><b>${key === 'pe' ? pct(v) : num(v, 1)}</b></span></span>
      <span>${c.name.replace(' ', '')}</span></button>`;
    })
    .join('')}</div>`;
}
export function overview(s, specs) {
  const d = s.d,
    l = d.latest,
    previous = d.previous,
    m = d.metrics,
    pe = m.pe,
    broad = d.social.broad,
    sm = s.compactRange;
  const h = s.history;
  const temperature = l.temperature;
  const w = s.meta.config.temperature_weights;
  const sum = w.fear + w.broad;
  const w1 = w.fear / sum;
  const signal = d.opinion_summary;
  const lead = d.components
    .filter((p) => Number.isFinite(p.delta))
    .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))[0];
  const rescaled = previous.fear_coverage !== l.fear_coverage;
  specs.price = { compact: true, dates: h.date, series: [{ name: d.name, data: h.close, unit: ' 点' }] };
  specs.radar = { type: 'radar', parts: d.components };
  const trends = s.trends,
    joint = s.plot === 'pulse';
  specs.history = joint
    ? {
        dates: trends.date,
        bounds: [0, 100],
        zoom: true,
        inspect: true,
        dual: true,
        series: [
          {
            name: '交易恐贪',
            data: trends.fear,
            fill: true,
            guides: [100 - s.meta.config.alert_level, s.meta.config.alert_level],
          },
          { name: '综合温度', data: trends.temperature, color: '#eac8a4', dots: true },
          { name: '宝妈指数', data: trends.broad, dots: true },
          ...(trends.frenzy ? [{ name: '散户狂热', data: trends.frenzy, color: '#80c9bc' }] : []),
          { name: d.name, data: trends.close, secondary: true, color: '#a3a5d1' },
        ],
      }
    : {
        dates: trends.date,
        zoom: true,
        inspect: true,
        percent: true,
        series: Object.entries(trends.relative).map(([code, values]) => ({
          name: s.meta.config.indices[code],
          unit: '%',
          data: values,
        })),
      };
  const trendCard = card(
    '历史走势',
    chart('history', joint ? '市场温度与交易情绪' : '四指数区间涨跌幅', 'tall') +
      `<p class="caption">${joint ? '左轴为分数，右轴为收盘。缺少足够社交样本的日期不绘制宝妈指数与综合温度。' : trends.base ? '从四个指数都有收盘价的 ' + trends.base + ' 起比较价格涨跌幅，不含红利。' : '当前区间没有四者共同的基准日。'} 点击图表查看当前基准的每日输入。</p>`,
    `<div class="toolbar">${tabs('plot', { pulse: '温度与行情', compare: '四指数对比' }, s.plot, '历史曲线')}${tabs('trendRange', fullRange, s.trendRange)}</div>`,
  );
  const overview = `<div class="board">
  ${card(
    dot('综合市场温度'),
    `
    <div class="split-score"><div><strong>${num(l.fear, 1)}</strong><span>交易情绪</span></div>
    <em></em><div><strong>${num(l.broad, 1)}</strong><span>宝妈指数</span></div></div>
    <div class="status-line">${badge(temperature == null ? '样本不足' : labelScore(temperature))} <span>${temperature == null ? '综合分暂缺' : num(temperature, 1) + ' / 100'}</span></div>
    ${temperature == null ? `<p class="coverage-tip">${l.fear == null ? '等待有效的交易情绪样本。' : '社交情绪需至少 ' + s.meta.config.social.min_platforms + ' 个平台达标。'}</p>` : ''}
    <div class="point-list">${dot('交易情绪 ' + pct(w1 * 100, 0) + ' 权重')}${dot('社交情绪 ' + pct(100 - w1 * 100, 0) + ' 权重', l.broad == null)}</div>`,
    methods('indicators', '口径'),
    'temperature',
  )}
  ${card(
    '估值位置',
    `<div class="valuation-stats">
      ${metric('滚动 PE', num(pe.value))}${metric('市净率', num(m.pb.value))}${metric('PE 分位', pct(pe.rank))}</div>
      <div class="split-track" title="滚动 PE · 历史分位"><i style="width:${pe.rank || 0}%"></i><b></b><b></b></div>
      <div class="ends"><span>0%</span><span>${num(pe.n, 0)} 个历史观测</span><span>100%</span></div>
      <div class="footline">${pe.day && pe.day === m.pb.day ? '估值日期　' + pe.day : 'PE ' + (pe.day || '—') + '　PB ' + (m.pb.day || '—')}</div>`,
    link('valuation', '详情'),
    'valuation',
  )}
  ${card(
    '每日观察',
    `<div class="daily">
    <p class="status-line">${badge(d.lag ? '行情延迟' : labelScore(l.fear))}<span>${d.asof}</span></p>
    <h3>${d.name} · ${labelScore(l.fear)}区间</h3>
    <p>${Number.isFinite(previous.fear) && Number.isFinite(l.fear) ? '恐贪较前日' + (l.fear >= previous.fear ? '上升 ' : '下降 ') + num(Math.abs(l.fear - previous.fear), 1) + ' 点。' : ''}${rescaled ? '参与评分的因子有变化，部分分差来自权重调整。' : lead ? lead.name + '贡献变化最大。' : ''}${l.broad == null && !rescaled ? '社交样本尚未达标。' : ''}</p></div>`,
    link('frenzy', '散户狂热 ' + num(l.frenzy, 1)),
    'digest',
  )}
  ${card(
    d.name + ' · 收盘',
    `<div class="quote"><strong>${num(l.close)}</strong>${delta(l.change)}</div>
    ${chart('price', d.name + '近期价格走势', 'spark-chart')}`,
    tabs('compactRange', { 21: '月', 63: '季', 252: '年' }, sm),
    'quote-card',
  )}
  ${card(
    '交易情绪构成',
    `<div class="radar-group"><div class="mini-values">
    ${metric('波动率', pct(l.volatility))}${metric('相对量', num(l.relative_volume, 2, '×'))}
    ${metric('计分项', d.components.filter((p) => p.score !== null).length + ' / 5')}</div>
    ${chart('radar', '恐惧与贪婪各维度分位', 'radar')}</div>`,
    link('fear', '查看分项'),
    'factors',
  )}
  ${card('指数对比', columns(s), tabs('column', { pe: 'PE 分位', fear: '恐贪' }, s.column), 'compare')}
  </div>`;
  return `<h1 class="sr">市场总览</h1>${overview}<div class="data-strip"><span>${I('clock', 14)} 行情 ${d.asof} · 沪深交易日</span><span>${d.lag ? '延迟 ' + d.lag + ' 个交易日' : d.alerts.length + ' 条观察提醒'} · 北京时间</span>${btn('溯源当日', 'trace:' + d.asof, 'file', 'text')}</div>
  <div class="grid duo">${card('社交覆盖', `<div class="stats">${metric('可评分平台', String(broad?.coverage || 0) + ' / 3') + metric('小红书', num(l.xhs, 1)) + metric('宝妈指数', num(l.broad, 1))}</div><p class="caption">以同日已授权样本为准。V2EX 公开样本只用于独立观察。</p>`, link('social', '平台明细'))}
  ${card('观点观察', `<div class="stats">${metric('已核实', signal.verified + ' 条') + metric('可评 A 股', signal.eligible + ' 条') + metric('最近可评', signal.last?.slice(5, 10) || '—')}</div><p class="caption">按公开来源逐条归类，同一发言合并转载，不预设方向与市场的关系。</p>`, link('views', '李大霄'))}</div>
  ${trendCard}${compareTable(s)}`;
}

export function fear(s, specs) {
  const d = s.d,
    l = d.latest,
    m = d.metrics,
    f = s.history,
    c = s.meta.config;
  const v = d.aligned.inputs || {};
  const comp = d.components;
  const raw = {
    momentum: signed(l.momentum),
    volatility: pct(l.volatility, 2),
    activity: num(l.relative_volume, 2, '×') + ' / ' + pct(l.turnover, 2),
    breadth: pct(l.breadth),
    margin: num(l.margin, 2, '×'),
  };
  const labels = {
    momentum: `距 ${c.trend_days} 日均线`,
    volatility: `${c.vol_days} 日年化波动率，反向`,
    activity: '相对量 / 换手率，组内均值',
    breadth: '指数成分上涨占比',
    margin: '沪市融资买入额相对量',
  };
  const desc = {
    momentum: v.close?.day,
    volatility: v.close?.day,
    activity: (v.volume?.day || '—') + ' / ' + (v.turnover?.day || '—'),
    breadth: v.breadth?.day,
    margin: v.margin_buy?.day,
  };
  specs.fearLine = {
    dates: f.date,
    bounds: [0, 100],
    zoom: true,
    inspect: true,
    dual: true,
    series: [
      { name: '恐惧与贪婪', data: f.fear, fill: true, guides: [100 - c.alert_level, c.alert_level] },
      { name: '三项对照', data: f.price_core, dash: true },
      { name: d.name, data: f.close, secondary: true, color: '#76998c' },
    ],
  };
  specs.radar = { type: 'radar', parts: comp };
  specs.vix = {
    dates: f.date,
    series: [{ name: 'VIX · 已可见收盘', data: f.vix, fill: true }],
    inspect: true,
  };
  specs.breadth = {
    dates: f.date,
    series: [
      { name: '上涨占比', data: f.breadth, unit: '%', dots: true },
      { name: '换手率', data: f.turnover, unit: '%', secondary: true, dots: true },
    ],
    dual: true,
    inspect: true,
  };
  const trendTools = tabs('range', fullRange, s.range);
  return `${boxTitle('恐惧与贪婪', d.name + ' 交易情绪　' + d.asof, methods() + btn('检验信号', 'test:fear', 'graph'))}
  <div class="grid thirds">
  ${card(
    '交易情绪',
    `<div class="hero-number">${num(l.fear, 1)}<small> / 100</small></div>
    ${rail(l.fear, 'graduated')}<div class="ends"><span>恐惧</span><span>贪婪</span></div><p class="hint">${labelScore(l.fear)} · 计分覆盖 ${pct(l.fear_coverage * 100, 0)}</p>`,
    btn('溯源', 'trace:' + d.asof, 'info', 'text'),
  )}
  ${card('五项分位', chart('radar', '各分项的分位数', 'medium-radar'), badge('缺项不绘制'))}
  ${card('读数与变化', `<p class="summary-text">${moodText(d)}</p><p class="caption">基线为此前 ${c.rank_days} 个交易日，至少 ${c.rank_min} 个有效值。高分代表风险偏好较强，不代表未来上涨概率。</p>`)}
  </div>
  ${card('交易情绪与价格', chart('fearLine', '历史分数和收盘点位', 'tall') + '<p class="caption">左轴为分数，右轴为收盘点位。三项对照只保留动量、低波动偏好和相对成交量。点击图中日期可查原始输入。</p>', trendTools)}
  ${card(
    '因子贡献',
    table(
      ['评分项', '观测日', '信号日输入', '得分', '有效权重', '贡献点', '贡献变化'],
      comp.map((p) => [
        `<b>${p.name}</b><small class="under">${labels[p.id]}</small>`,
        desc[p.id] || '—',
        raw[p.id],
        num(p.score, 1),
        pct(p.weight * 100, 1),
        num(p.points),
        signed(p.delta, 2, ''),
      ]),
      '贡献变化包含覆盖变化带来的重新分配。沪市融资买入含 ETF 等标的。非沪深 300 的成分宽度缺失时不代填。',
    ),
    methods('market-sources', '数据口径'),
  )}
  <div class="grid duo">
  ${card('海外风险 · VIX', `<div class="quote"><strong>${num(m.vix.value)}</strong>${badge('美国 · ' + (m.vix.day || '—'))}</div>${chart('vix', '美股隐含波动率')}<p class="caption">Cboe 的标普 500 未来约 30 天隐含波动率。图按国内交易日可见时点对齐，标题显示最新公开值。独立观察，不参与合成。</p>`, btn('检验', 'test:vix_rank', 'graph', 'text'))}
  ${card('市场宽度与换手率', chart('breadth', '宽度和换手率', 'large') + `<p class="caption">已取得 ${m.breadth.count} 份宽度、${m.turnover.count} 份换手率。左轴为上涨占比，右轴为日换手率。未覆盖日保留空白。</p>`)}
  </div>`;
}

const stepNames = {
  pre: '高点前 20 日',
  peak: '前期高点',
  trigger: '首次触发',
  low: '谷底 / 暂低',
  recovery: '结束确认',
};
export function valuations(s, specs) {
  const d = s.d,
    m = d.metrics,
    f = s.history,
    pe = m.pe,
    pb = m.pb,
    c = s.meta.config,
    draw = pct(c.drawdown * 100, 0),
    sel = s.valuationField;
  const mode = sel === 'pb' ? 'PB' : 'PE';
  specs.val = {
    dates: f.date,
    zoom: true,
    dual: true,
    inspect: true,
    rankAxis: true,
    series: [
      { name: '当日可见 ' + mode, data: f[sel], unit: '×', dots: sel === 'pb', fill: sel !== 'pb' },
      { name: mode + ' 分位', data: f[sel + '_rank'], unit: '%', secondary: true },
    ],
    highlights: d.crashes.filter((e) => e.peak.date >= f.date[0]).map((e) => [e.peak.date, e.low.date]),
  };
  specs.collapse = {
    dates: f.date,
    series: [{ name: d.name, data: f.close, fill: true }],
    zoom: true,
    inspect: true,
    highlights: d.crashes
      .filter((e) => e.low.date >= f.date[0])
      .map((e) => [e.peak.date < f.date[0] ? f.date[0] : e.peak.date, e.low.date]),
  };
  const present = !!d.archive.count,
    spread = m.yield_gap;
  specs.yield = {
    dates: f.date,
    zoom: true,
    dual: true,
    inspect: true,
    rankAxis: true,
    series: [
      { name: '股债收益率差', data: f.yield_gap, unit: ' 个百分点', fill: true },
      { name: '差值分位', data: f.yield_gap_rank, unit: '%', secondary: true },
    ],
  };
  const pair = `<div class="stats">
   ${metric('同日收益率差', num(spread.value, 3, ' pp'), spread.day || '尚无配对')}
   ${metric('10 年国债', pct(spread.bond10, 4), '中债 · 到期收益率')}
   ${metric('滚动盈利收益率', spread.pe ? pct(100 / spread.pe, 3) : '—', '100 ÷ PE（TTM）')}
   ${metric('差值分位', pct(spread.rank, 2), num(spread.n, 0) + ' 个可比值')}</div>`;
  const gapChart = card(
    '股债收益率差',
    pair +
      chart('yield', '股债收益率差与可见分位') +
      `<p class="caption">只匹配同一估值日，按两者较晚的可得时间入图。左轴为百分点（pp），右轴为历史分位。盈利收益率含经营风险，与国债收益率之差不等于未来超额收益。该项单独检验。</p>`,
    `<div class="toolbar">${methods('bond', '利率来源')}${btn('检验差值', 'test:yield_gap_rank', 'graph')}</div>`,
  );
  const monthly = d.archive.items || [];
  if (present)
    specs.archive = {
      dates: monthly.map((x) => x.day),
      monthly: true,
      series: [
        {
          name: '月报正文 PB',
          data: monthly.map((x) => x.value),
          unit: ' 倍',
          dots: true,
          type: 'scatter',
        },
      ],
    };
  const monthlyCard = present
    ? card(
        '中证月报 · 市净率档案',
        chart('archive', '沪深300月末市净率，事后档案') +
          `<p class="caption">${d.archive.start} 至 ${d.archive.end}，共 ${d.archive.count} 期月末观测。已核验月末点位。2018 年 11 月前后可比性存疑，服务器文件时间晚于估值日，只供事后参照，不接入日频分位与预测。</p>`,
        `<div class="toolbar">${methods('pb-archive', '核对差异')}${saveCSV('archive', '月报明细', 'code=' + s.code)}</div>`,
      )
    : '';
  const rows = d.crashes.map((e, i) => [
    `<button data-action="event:${i}" class="table-btn">${e.peak.date} ${I('external', 13)}</button>`,
    e.trigger.date,
    e.low.date,
    signed(e.loss),
    num(e.sessions, 0),
    num(e.pre?.pe),
    num(e.peak.pe),
    num(e.trigger.pe),
    num(e.low.pe),
    e.open ? badge('未结束', 'watch') : e.recovery.date,
  ]);
  const selected = d.crashes[Number(s.event)] || d.crashes[0];
  const chosen = selected
    ? `<div class="grid duo">${card(
        '一次下跌的五个阶段',
        table(
          ['阶段', '日期', '收盘', 'PE', 'PB', ...(present ? ['档案 PB'] : [])],
          Object.keys(stepNames).map((k) => [
            stepNames[k],
            selected[k]?.date || '—',
            num(selected[k]?.close),
            num(selected[k]?.pe),
            num(selected[k]?.pb),
            ...(present
              ? [
                  selected[k]?.archive_date
                    ? num(selected[k].pb_archive) +
                      '<small class="under">' +
                      selected[k].archive_date +
                      '</small>'
                    : '—',
                ]
              : []),
          ]),
          '倍数按估值所属日回看，谷底和结束日期只作描述。' +
            (present ? '档案列取不晚于当日、相距不超过 35 天的月末值，下方注明月末日期。' : ''),
        ),
        selectEvent(d.crashes, s.event),
      )}
  ${card(
    '相似阶段',
    d.analogs.length
      ? table(
          ['日期', '距离', '5 日', '20 日', '60 日'],
          d.analogs.map((a) => [
            a.date,
            num(a.distance, 1),
            delta(a.returns['5']),
            delta(a.returns['20']),
            delta(a.returns['60']),
          ]),
          '按可见 PE 分位、动量和低波动分位的均方根距离排序。样本至少相隔 61 日。收益从下一个收盘开始。',
        )
      : gap('可比较的历史阶段不足', '需有完整的估值、动量与波动率历史。'),
  )}</div>`
    : '';
  return `${boxTitle('估值与历史回撤', d.name + '　最新公开快照与按可得日期对齐的历史', methods('valuation-sources', '估值口径') + btn('检验估值', 'test:' + sel + '_rank', 'graph'))}
   <div class="grid thirds">${card('滚动市盈率', `<div class="hero-number">${num(pe.value)}<small> 倍</small></div><p class="hint">${pe.day || '—'} · PE（TTM）</p><p class="caption">信号日 ${d.asof} 当时可用 ${num(d.latest.pe)} 倍<br>来源 ${E(pe.source || '—')}</p>`)}
   ${card('PE 历史分位', `<div class="hero-number">${pct(pe.rank, 2)}</div>${rail(pe.rank)}<p class="caption">${describeRank(pe)}</p>`)}
   ${card('市净率', `<div class="hero-number">${num(pb.value)}<small> 倍</small></div><p class="hint">${pb.day || '—'} · ${pb.rank == null ? '分位样本不足' : pct(pb.rank, 2)}</p><p class="caption">已有 ${pb.count} 条同口径快照。${pb.rank == null ? '未用其他供应商的序列补齐。' : describeRank(pb)}</p>`)}</div>
   ${card(
     '估值历史',
     chart('val', '已可见的 PE 或 PB 与分位', 'tall') +
       `<p class="caption">左轴为倍数，右轴为百分位。估值按可得日进入信号，可能晚于数值所属日。浅色区间为历史高点至谷底。</p>`,
     `<div class="toolbar">${tabs('valuationField', { pe: 'PE', pb: 'PB' }, sel)}${tabs('range', fullRange, s.range)}</div>`,
   )}
   ${card(
     '回撤达到 ' + draw + ' 的历史阶段',
     chart('collapse', '高点至谷底区间') +
       table(
         [
           '高点 / 详情',
           '触发日',
           '谷底',
           '最大回撤',
           '历时 / 日',
           '前 20 日 PE',
           '高点 PE',
           '触发 PE',
           '谷底 PE',
           '确认结束',
         ],
         rows,
         `全部 ${rows.length} 段。前高回落 ${draw} 触发，恢复前高或从谷底反弹 ${pct((c.drawdown / (1 - c.drawdown)) * 100, 1)} 后重置。未结束事件仅报告截至当前的暂低。`,
       ),
     badge('事后描述'),
   )}
   ${chosen}${monthlyCard}${gapChart}${compareTable(s)}`;
}
function selectEvent(events, key) {
  return `<label class="selectbox"><select data-set="event" aria-label="历史事件">${events.map((e, i) => `<option value="${i}" ${String(i) === String(key) ? 'selected' : ''}>${e.peak.date}</option>`).join('')}</select>${I('down', 14)}</label>`;
}
