import {
  E, badge, boxTitle, btn, card, gap, link, methods, metric, num, pct, saveCSV, select, signed, table, tabs,
} from './ui.js';

const horizons = { 5: '5 日', 20: '20 日', 60: '60 日' };
const periods = { all: '全样本', train: '开发期', test: '样本外' };
const modes = { grid: '九组参数', strategies: '六种策略' };
const pairs = Object.fromEntries([10, 15, 20].flatMap((low) =>
  [20, 30, 40].map((cap) => [low + '-' + cap, low + ' 分 / ' + cap + '%']),
));
const names = {
  combo: '拐点 + 低估值', turn: '情绪拐点', value: '估值共振',
  ice: '冰点', panic: '双重恐慌', deep: '深跌共振',
};
const rules = {
  combo: '狂热指数低于 10 后首次严格高于 20，且当日 PE 历史分位低于 20%。',
  turn: '狂热指数低于 10 后首次严格高于 20。首次回升即结束等待，分数缺失则重置。',
  value: '狂热指数低于 20，且 PE 历史分位低于 20%。',
  ice: '狂热指数低于 10。',
  panic: '狂热指数低于 20，且恐惧与贪婪指数低于 20。',
  deep: '狂热指数低于 20，且收盘价较可用历史最高收盘价下跌超过 20%。',
};
const finite = Number.isFinite;
const date = (d) => E(d || '—');
const pp = (x) => signed(x, 2, ' 个百分点');
const sample = (r) => !finite(r?.n) ? badge('缺少数据') : !r.n ? badge('无完整样本')
  : r.n < 5 ? badge('不足 5 次', 'warn') : r.n < 20 ? badge('小样本', 'watch') : badge('历史观察');

function range(d, p) {
  if (p === 'train') return date(d.start) + ' 至 ' + date(d.split_date) + ' 前';
  if (p === 'test') return date(d.split_date) + ' 起至 ' + date(d.end);
  return date(d.start) + ' 至 ' + date(d.end);
}

function resultCard(title, r, h, note) {
  return card(
    title,
    `<div class="hero-number">${signed(r?.mean_return)}<small> / ${h} 日平均收益</small></div>
     <div class="stats">${metric('去重后', num(r?.n, 0, ' 次'))}${metric('胜率', pct(r?.win_rate))}${metric('最深回撤', signed(r?.worst_drawdown))}</div>
     <p class="caption">${note}</p>`,
    sample(r),
  );
}

function summary(d, rows, h) {
  const { combo, turn } = rows;
  const latest = d.latest || {};
  const hits = (latest.signals || []).filter((k) => Object.hasOwn(names, k)).map((k) => names[k]);
  const focus = resultCard(
    names.combo, combo, h,
    rules.combo + (combo?.n >= 5 ? '回测结果不保证未来表现。' : '样本不足，无法判断效果。'),
  );
  const diff = finite(combo?.mean_return) && finite(turn?.mean_return) && combo.n >= 5 && turn.n >= 5
    ? '加上估值条件后，均值相差 ' + pp(combo.mean_return - turn.mean_return) + '。两组入场日期可能不同。'
    : '两组各有至少 5 次才展示均值差。样本少时，单次涨跌就可能改变结果。';
  const comparison = resultCard('只看情绪拐点', turn, h, diff);
  const status = !finite(latest.frenzy) ? '狂热指数缺失'
    : hits.length ? hits.join(' · ') : '未记录触发信号';
  const current = card(
    '最新信号',
    `<p class="summary-text">${status}</p>
     <div class="stats">${metric('狂热指数', num(latest.frenzy, 1))}${metric('PE 分位', pct(latest.pe_rank))}${metric('恐贪指数', num(latest.fear, 1))}</div>
     <p class="caption">${latest.armed_since ? '最近冰点日为 ' + date(latest.armed_since) + '，等待首次突破 20。' : '距历史最高收盘价 ' + signed(latest.drawdown) + '。'}切换回测区间不改变最新信号。</p>`,
    badge(date(d.asof)),
  );
  return `<div class="grid thirds">${focus}${comparison}${current}</div>`;
}

// Every row uses the same symmetric scale. A missing value has no bar.
function bar(value, max) {
  if (!finite(value)) return '';
  const size = max ? Math.abs(value) * 46 / max : 0;
  return `<svg aria-hidden="true" viewBox="0 0 96 14" width="86" height="14">
    <path d="M0 7H96M48 0V14" stroke="#505056"/>
    <rect x="${value < 0 ? 48 - size : 48}" y="4" height="6" width="${size}" rx="2" fill="${value < 0 ? '#96969d' : '#eeeef1'}"/>
  </svg>`;
}

function strategies(rows, active, h, p) {
  const items = Object.values(rows).filter((r) => finite(r?.mean_return));
  const max = Math.max(0, ...items.map((r) => Math.abs(r.mean_return)));
  const eligible = items.filter((r) => r.n >= 5).sort((a, b) => b.mean_return - a.mean_return);
  const best = eligible[0];
  const leaders = eligible.filter((r) => signed(r.mean_return) === signed(best.mean_return));
  const note = eligible.length < 2
    ? '可比较的策略不足两种，暂不排序。'
    : `去重后至少 5 次的 ${eligible.length} 种策略中，${leaders.map((r) => names[r.strategy]).join('、')}的平均收益${leaders.length > 1 ? '并列' : ''}最高（${signed(best.mean_return)}）。${best.mean_return < 0 ? '可比策略的平均收益均为负。' : ''}${leaders.some((r) => r.n < 20) ? '样本较少，结果可能不稳定。' : ''}`;
  const data = Object.entries(names).map(([k, label]) => {
    const r = rows[k];
    const pick = `<button type="button" class="table-btn ${active === k ? 'selected' : ''}" data-set="bottomStrategy" data-value="${k}" aria-pressed="${active === k}">${label}</button>`;
    return [
      pick, num(r?.n, 0) + ' / ' + num(r?.raw_n, 0), signed(r?.mean_return), bar(r?.mean_return, max),
      pct(r?.win_rate), signed(r?.median_return), signed(r?.mean_drawdown), signed(r?.worst_drawdown),
      signed(r?.worst_return), signed(r?.baseline), signed(r?.excess_return, 2, ''), signed(r?.base_thin),
    ];
  });
  return card(
    '六种策略对比',
    `<p class="summary-text">${note}</p>` +
    table(
      ['策略', '去重 / 原始', '平均收益', '均值对比', '胜率', '中位收益', '平均回撤', '最深回撤', '最差收益', '基准均值', '超额（百分点）', '等距基准'],
      data,
      `点击策略名查看逐笔记录。每种策略按持有期单独去重，相邻信号至少间隔 ${h} 个交易日。原始数仅含观察期已满的信号。基准取全部合格日，等距基准每隔 ${h} 个交易日取样。超额为策略均值减去基准均值，单位为百分点。`,
    ),
    badge(periods[p] + ' · ' + h + ' 日'),
  );
}

function trades(r, h, originalDates) {
  const events = [...(r?.events || [])].sort((a, b) => String(b.date).localeCompare(String(a.date)));
  const data = events.map((e) => [
    e.date ? btn(date(e.date), 'trace:' + e.date, '', 'text') +
      (originalDates && !originalDates.has(e.date) ? ' ' + badge('新增') : '') : '—',
    date(e.entry_date), date(e.exit_date), signed(e.return_pct), signed(e.drawdown_pct),
    num(e.frenzy, 2), pct(e.pe_rank, 2), num(e.fear, 2), signed(e.drawdown), date(e.ice_date),
  ]);
  return `<p class="caption">信号出现后的下一个交易日收盘入场，持有 ${h} 个交易日。${events.length ? '点击信号日追溯当日指标。' : ''}</p>` +
    (data.length ? table(
      ['信号日', '入场日', '退出日', '持有收益', '持有期回撤', '狂热指数', 'PE 分位', '恐贪指数', '信号日回撤', '最近低分日'],
      data,
      `共 ${num(events.length, 0)} 笔，按信号日倒序排列。持有期回撤取入场至退出期间从前高到后续低点的最大跌幅。信号日回撤按当时可用历史最高收盘价计算。`,
    ) : gap('暂无可展示的交易', '所选区间缺少完整交易记录，可查看全样本或切换其他条件。'));
}

function details(r, active, h) {
  return card(
    '信号与交易明细',
    `<p class="summary-text">${rules[active]}</p>` + trades(r, h),
    select('bottomStrategy', names, active, '策略'),
  );
}

function parameterTable(d, rows, pair, h, p) {
  const match = (v) => v.pair === pair && Number(v.horizon) === h;
  const periodsForPair = d.grid.rows.filter(match);
  const summaryLine = (p) => {
    const item = periodsForPair.find((v) => v.period === p);
    return metric(periods[p] + '平均收益', signed(item?.mean_return), num(item?.n, 0, ' 笔') + ' · 胜率 ' + pct(item?.win_rate));
  };
  const selected = rows[pair];
  const signature = (r) => (r?.events || []).map((e) => e.date).join('|');
  const twins = selected?.n ? Object.values(rows).filter((r) => r.pair !== pair && signature(r) === signature(selected)) : [];
  const same = twins.length ? '本区间与 ' + twins.map((r) => pairs[r.pair]).join('、') + ' 的入场日期完全相同。' : '';

  const values = Object.values(rows);
  const days = new Set(values.flatMap((r) => (r.events || []).map((e) => e.date)));
  const largest = Math.max(0, ...values.map((r) => r.n || 0));
  const warning = !largest ? '暂无完整交易。' : largest < 5
    ? `每组最多 ${largest} 笔，样本不足。` : '相同日期的交易不能重复计作独立证据。';
  const max = Math.max(0, ...values.map((r) => Math.abs(r.mean_return || 0)));
  const highs = Object.fromEntries(['n', 'win_rate', 'mean_return'].map((field) =>
    [field, Math.max(...values.filter((r) => r.n && finite(r[field])).map((r) => r[field]))],
  ));
  const mark = (r, field, value) => r?.[field] === highs[field] ? `<strong>${value}</strong>` : value;
  const data = Object.entries(pairs).map(([key, label]) => {
    const r = rows[key];
    const pick = `<button type="button" class="table-btn ${pair === key ? 'selected' : ''}" data-set="bottomPair" data-value="${key}" aria-pressed="${pair === key}">${label}</button>`;
    return [
      pick, mark(r, 'n', num(r?.n, 0)) + ' / ' + num(r?.raw_n, 0),
      mark(r, 'win_rate', pct(r?.win_rate)), mark(r, 'mean_return', signed(r?.mean_return)),
      bar(r?.mean_return, max), signed(r?.median_return), signed(r?.worst_drawdown),
      signed(r?.excess_return, 2, ''), num(r?.added_n, 0) + ' / ' + num(r?.dropped_n, 0),
      signed(r?.added_mean), signed(r?.ex_best),
    ];
  });
  const original = rows['10-20'];
  return card(
    '拐点与估值 · ' + pairs[pair],
    `<p class="summary-text">狂热指数跌到低分线以下后，首次高于 20 分，且当天 PE 历史分位低于上限。</p>
     <div class="stats" aria-live="polite">${summaryLine('all')}${summaryLine('train')}${summaryLine('test')}${metric('本区间去掉最佳一笔', signed(selected?.ex_best), selected?.n >= 2 ? '其余交易平均收益' : '至少需要 2 笔')}</div>
     <p class="caption">九组共 ${days.size} 个不同信号日。${warning}${same}粗体为各列最高值。点击参数可切换明细。</p>` +
    table(
      ['低分线 / PE 上限', '去重 / 原始', '胜率', '平均收益', '均值对比', '中位收益', '最深回撤', '超额（百分点）', '新增 / 移出', '新增均值', '去掉最佳一笔'],
      data,
      `每组单独去重，相邻信号至少相隔 ${h} 个交易日。原始数仅含持有期已满的信号。超额为平均收益减去同期全部合格日均值（${signed(original?.baseline)}）。新增和移出均对比原版 10 分 / 20% 去重后的信号日。较早触发的信号可能替换原有日期。`,
    ),
    badge(periods[p] + ' · ' + h + ' 日'),
  );
}

function parameterDetails(d, rows, pair, h) {
  const r = rows[pair];
  const picker = select('bottomPair', pairs, pair, '低分线 / PE 上限');
  if (!r) return card('所选参数 · 信号明细', gap('暂无本组数据', '请切换参数或等待更新。'), picker);
  const original = rows['10-20'];
  const dates = original && new Set((original.events || []).map((e) => e.date));
  const current = d.grid.latest?.find((v) => v.pair === pair);
  const status = !current || !finite(d.latest?.frenzy) ? '暂无信号数据'
    : current.hit ? '满足所选条件'
    : current.armed_since ? date(current.armed_since) + ' 进入低分区，等待首次突破 20 分'
    : '未触发所选条件';
  return card(
    '信号明细 · ' + periods[r.period] + ' · ' + h + ' 日',
    `<div class="inline">${sample(r)}<span>${periods[r.period]}共 ${num(r.n, 0)} 笔，盈利 ${num(r.wins, 0)} 笔，信号分布在 ${num(r.years, 0)} 个自然年。</span></div>
     <div class="stats">${metric('持有期平均最大回撤', signed(r.mean_drawdown))}${metric('最差收益', signed(r.worst_return))}${metric('新增交易平均收益', signed(r.added_mean), num(r.added_n, 0, ' 笔') + ' · 对比原版')}${metric('同期等距基准', signed(r.base_thin), '按持有期去重')}</div>
     <p class="caption">${date(d.asof)} · ${status}。开发期剔除跨越 ${date(d.split_date)} 的持仓，样本外从该日起算。反复查看样本外结果再调参仍可能过拟合。</p>` +
    trades(r, h, dates),
    picker,
  );
}

export function bottom(s, specs) {
  const d = s.bottom;
  const h = Object.hasOwn(horizons, s.bottomHorizon) ? Number(s.bottomHorizon) : 20;
  const p = Object.hasOwn(periods, s.bottomPeriod) ? s.bottomPeriod : 'test';
  const active = Object.hasOwn(names, s.bottomStrategy) ? s.bottomStrategy : 'combo';
  const pair = Object.hasOwn(pairs, s.bottomPair) ? s.bottomPair : '15-30';
  const hasGrid = Boolean(d?.grid?.rows?.length);
  const mode = hasGrid && s.bottomMode !== 'strategies' ? 'grid' : 'strategies';
  const query = 'code=' + encodeURIComponent(s.code) + '&horizon=' + h + '&period=' + p;
  const heading = boxTitle(
    '抄底策略回测',
    d?.start ? range(d, p) + ' · 按交易日去重' : '散户狂热指数与估值、恐慌和回撤信号',
    methods('bottom', '计算口径') + (mode === 'grid' ? saveCSV('grid', '导出九组明细', query)
      : d?.rows?.length ? saveCSV('bottom', '导出六种策略明细', query) : ''),
  );
  if (!d?.rows?.length) return heading + card('', gap('暂无回测数据', '请检查散户狂热指数与历史行情覆盖范围。', link('frenzy', '查看散户狂热指数')));
  const controls = `<div class="filter-row">${hasGrid ? tabs('bottomMode', modes, mode, '回测内容') : ''}${tabs('bottomPeriod', periods, p, '样本区间')}${tabs('bottomHorizon', horizons, h, '持有周期')}</div>`;
  if (mode === 'grid') {
    const rows = Object.fromEntries(d.grid.rows
      .filter((r) => r.period === p && Number(r.horizon) === h && Object.hasOwn(pairs, r.pair))
      .map((r) => [r.pair, r]));
    return heading + controls + parameterTable(d, rows, pair, h, p) + parameterDetails(d, rows, pair, h);
  }
  const rows = Object.fromEntries(d.rows.filter((r) => r.period === p && Number(r.horizon) === h && Object.hasOwn(names, r.strategy)).map((r) => [r.strategy, r]));
  return heading + controls + summary(d, rows, h) + strategies(rows, active, h, p) + details(rows[active], active, h);
}
