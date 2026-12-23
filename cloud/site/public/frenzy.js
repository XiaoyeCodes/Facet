import {
  E, badge, boxTitle, btn, card, chart, gap, link, methods, num, out, pct, rail, saveCSV, signed, table, tabs,
} from './ui.js';

const ranges = { quarter: '3 个月', year: '1 年', three: '3 年', all: '全部' };
const lengths = { quarter: 63, year: 252, three: 756, all: 0 };
const horizons = { 5: '5 日', 20: '20 日', 60: '60 日' };
const targets = { returns: '收益', drawdown: '回撤', volatility: '波动率' };
const rankNames = { margin: '融资强度', share: '小盘成交占比', spread: '小盘相对涨幅' };
const finite = Number.isFinite;
const date = (v) => E(v || '—');
const pp = (v) => signed(v, 2, ' 个百分点');
const period = (a, b) => (a && b ? date(a) + ' 至 ' + date(b) : '—');
const windows = (r) => num(r?.n, 0) + ' / ' + num(r?.n_nonoverlap, 0);

function level(v) {
  if (!finite(v)) return '等待数据';
  if (v >= 80) return '高热';
  if (v >= 60) return '偏热';
  if (v <= 20) return '低迷';
  return v < 40 ? '偏冷' : '中性';
}

function scoreCard(detail, prev) {
  const value = detail.score;
  const change = finite(prev) ? '较前日 ' + signed(value - prev, 1, ' 分') : '';
  return card(
    '当日热度',
    finite(value)
      ? `<div class="hero-number">${num(value, 1)}<small> / 100</small></div>
         ${rail(value, 'graduated')}
         <div class="ends"><span>低迷</span><span>高热</span></div>
         <p class="hint">${date(detail.date)}　${change}</p>`
      : gap('暂不计分', detail.reason || '三项输入均达到历史要求后才计算总分。', link('sources', '查看采集状态')),
    badge(level(value), value >= 80 ? 'watch' : ''),
  );
}

function rankCard(parts) {
  const bars = parts.map((p) =>
    `<div><span>${E(rankNames[p.key] || p.name)}</span>${finite(p.rank) ? rail(p.rank) : '<span></span>'}<b>${pct(p.rank)}</b></div>`,
  ).join('');
  return card(
    '三项历史分位',
    `<div class="bars">${bars}</div><p class="caption">三个分位等权平均，任何一项缺失都不计总分。</p>`,
    badge('各占 1/3'),
  );
}

function readout(name, h, high, baseline) {
  if (!finite(high?.mean_return) || !finite(baseline?.mean_return)) {
    return card('高分之后', gap('暂无可比较的样本', '需要分数达到 80，且后续持有期已经结束。'));
  }
  const canInfer = finite(high.ci_low) && finite(high.ci_high);
  const note = !canInfer
    ? '不重叠样本不足，收益差的方向尚不能确认。'
    : high.ci_low <= 0 && high.ci_high >= 0
      ? '收益差的 95% 置信区间包含零，方向尚不明确。'
      : '收益差的单项 95% 置信区间未跨零，仍须考虑多次检验。';
  return card(
    '高分后 ' + h + ' 日',
    `<p class="summary-text">指数达到 80 分后，${E(name)} 平均收益 ${signed(high.mean_return)}，同期全部有效日为 ${signed(baseline.mean_return)}。</p>
     <p class="caption">${num(high.n, 0)} 个高分日，${num(high.n_nonoverlap, 0)} 个不重叠窗口。${note}</p>`,
    badge('样本外'),
  );
}

function trend(s, specs) {
  const f = s.frenzyTrend;
  if (!Array.isArray(f?.date) || !Array.isArray(f.frenzy)) {
    return card('历史走势', gap('历史数据暂不可用', '请重新读取当前批次。', btn('重试', 'retry', 'refresh')));
  }
  const selected = s.frenzyRange || 'year';
  const showParts = s.frenzyPlot === 'parts';
  const keys = showParts ? Object.keys(rankNames).map((k) => 'frenzy_' + k + '_rank') : ['frenzy'];
  const first = f.date.findIndex((_, i) => keys.some((k) => finite(f[k]?.[i])));
  const left = Math.max(first, lengths[selected] ? f.date.length - lengths[selected] : 0);
  const dates = f.date.slice(left);
  const data = (key) => dates.map((_, i) => f[key]?.[left + i] ?? null);
  specs.frenzy = {
    dates,
    zoom: true,
    bounds: [0, 100],
    empty: '所选时段暂无有效数据',
    series: showParts
      ? Object.entries(rankNames).map(([key, name]) => ({ name, data: data('frenzy_' + key + '_rank'), unit: '%' }))
      : [{ name: '散户狂热指数', data: data('frenzy'), fill: true, guides: [20, 80], unit: ' 分' }],
  };
  const title = showParts ? '三项分位走势' : '指数走势';
  return card(
    title,
    chart('frenzy', title, 'tall') +
      `<p class="caption">${period(dates[0], dates.at(-1))}　${showParts
        ? '每个交易日与此前的历史窗口比较。'
        : '虚线标出 20 分和 80 分。分数越高，融资和小盘交易偏好整体越强。'}缺失日留空。</p>`,
    `<div class="toolbar">${tabs('frenzyPlot', { score: '指数', parts: '分项' }, s.frenzyPlot, '趋势内容')}
      ${tabs('frenzyRange', ranges, selected, '趋势范围')}</div>`,
  );
}

function components(detail) {
  const parts = detail.components || [];
  const rows = parts.map((p) => [
    E(p.name),
    p.key === 'spread' ? pp(p.value) : pct(p.value, 2),
    pct(p.rank, 2),
    num(p.contribution, 2, ' 分'),
    period(p.raw_from, p.raw_to),
    num(p.n, 0),
    out(p.url, p.key === 'margin' ? '上交所' : '中证指数') || E(p.source),
  ]);
  const notes = parts.map((p) => {
    const count = finite(p.less) && finite(p.equal) && finite(p.rank)
      ? `此前 ${period(p.from_date, p.to_date)} 有 ${num(p.less, 0)} 个值较低、${num(p.equal, 0)} 个值相同。`
      : '';
    return `<p><b>${E(p.name)}</b>　${E(p.formula)} ${count} ${E(p.reason)}</p>`;
  }).join('');
  return card(
    '分数从哪里来',
    table(
      ['分项', '观测值', '历史分位', '贡献', '观测区间', '基线天数', '核对'],
      rows,
      `每项与此前 ${num(detail.window, 0)} 个交易日比较，至少需要 ${num(detail.minimum, 0)} 个有效值。融资买入额含 ETF 等标的，取截至前一交易日的数据。小盘成交占比仅比较中证 1000 和沪深 300。`,
    ) +
    `<details><summary>公式、可用日期与分位计算</summary>${notes}
      <p>分位等于此前低于当日的个数加上相同个数的一半，再除以有效个数。每项贡献为分位分数的三分之一。历史输入从中证 1000 正式发布日 ${date(detail.launch)} 开始，待窗口满足要求后出分。</p>
      <p>融资交易和小盘风格也会受到机构行为影响。该分数不识别交易者身份，不计入综合市场温度，不能直接作为买卖依据。</p>
    </details>`,
    link('sources', '数据源'),
  );
}

function holdout(s, summary, h, groups) {
  const hi = groups.high;
  const interval = (label, a, b) => finite(a) && finite(b)
    ? label + '为 ' + num(a) + ' 至 ' + num(b) + ' 个百分点。'
    : label + '因样本不足暂缺。';
  const rows = [['high', '高分 ≥ 80'], ['eligible', '全部有效日'], ['low', '低分 ≤ 20']].map(([key, name]) => {
    const r = groups[key];
    return [
      name, windows(r), signed(r?.mean_return), signed(r?.median_return),
      signed(r?.mean_drawdown), pct(r?.mean_volatility, 2), pct(r?.win_rate),
      signed(r?.nonoverlap_return),
    ];
  });
  return card(
    E(s.d.name) + ' · 样本外表现',
    `<p class="hint">有效得分 ${num(summary.n_scores, 0)} 日，${period(summary.start, summary.end)}。从首次得分起，前 70% 用于开发，后 30% 自 ${date(summary.split_date)} 起留作检验。</p>
    <p class="summary-text">${finite(hi?.excess_return) ? '高分组与全部有效日的 ' + h + ' 日平均收益相差 ' + pp(hi.excess_return) + '。' : '尚无完整高分窗口。'}</p>` +
    table(
      ['分组', '日数 / 不重叠', '平均收益', '收益中位数', '平均最大回撤', '年化波动率均值', '上涨比例', '不重叠收益均值'],
      rows,
      '信号出现后的下一个交易日收盘进入，持有 ' + h + ' 个交易日。基线包含高分日。连续高分的持有期可能重叠，不重叠统计从最早信号开始依次筛选。',
    ) +
    `<details><summary>收益差的 95% 置信区间与样本限制</summary>
       <p>${interval('考虑持有期重叠与自相关的稳健区间', hi?.ci_low, hi?.ci_high)}${interval('分块重采样区间', hi?.boot_low, hi?.boot_high)}</p>
       <p>高分组与其他交易日各需至少 20 个不重叠窗口才估计置信区间。区间只针对单次比较。</p>
       ${(summary.warnings || []).map((w) => '<p>' + E(w) + '</p>').join('')}
     </details>`,
    tabs('frenzyHorizon', horizons, String(h), '样本外持有期'),
  );
}

function sensitivity(summary, h) {
  const rows = [70, 80, 90].map((level) => {
    const r = summary.sensitivity?.find((x) => x.group === 'high' && x.horizon === h && x.threshold === level);
    return ['≥ ' + level, windows(r), signed(r?.mean_return), signed(r?.excess_return, 2, ''), signed(r?.mean_drawdown)];
  });
  return card(
    '换个门槛，还有效吗？',
    table(
      ['门槛', '日数 / 不重叠', '收益均值', '差值（百分点）', '回撤均值'],
      rows,
      '收益差相对同期全部有效日计算。主检验固定使用 80 分，另列 70 和 90 分检验稳定性。门槛越高，样本往往越少。',
    ),
    badge('样本外 · ' + h + ' 日'),
  );
}

function increment(summary, target) {
  const scores = [5, 20, 60].map((h) => {
    const row = summary.increment?.find((item) => item.horizon === h);
    const v = target === 'returns' ? row : row?.[target];
    return [h + ' 日', signed(v?.price?.delta_r2, 3), signed(v?.with_fear?.delta_r2, 3), num(v?.with_fear?.n_nonoverlap, 0)];
  });
  return card(
    '能否改善预测？',
    table(
      ['期限', '价格基线', '再加恐惧与贪婪', '后者不重叠窗口'],
      scores,
      '表中为加入散户狂热指数后，样本外均方误差相对各自基线的降幅。价格基线使用 1 日和 20 日收益、20 日波动率。正值表示预测改善，负值表示误差增大。少于 20 个不重叠窗口时结果易受个别行情影响。',
    ),
    tabs('frenzyTarget', targets, target, '预测目标'),
  );
}

export function frenzy(s, specs) {
  const { detail, summary } = s.d.frenzy || {};
  if (!detail) {
    return boxTitle('散户狂热指数', date(s.d.asof)) +
      card('', gap('本批次暂未提供指数', '请检查采集状态，或在下一批发布后重新加载。', link('sources', '数据源')));
  }
  const h = Number(s.frenzyHorizon) || 20;
  const rows = (summary?.rows || []).filter((r) => r.period === 'test' && r.horizon === h);
  const groups = Object.fromEntries(rows.map((r) => [r.group, r]));
  const ready = !!summary?.split_date && summary.n_scores > 0 && rows.length;
  const title = boxTitle(
    '散户狂热指数',
    '用融资强度和小盘交易偏好估计市场热度，不识别投资者身份。切换基准仅改变回测结果。',
    link('bottom', '抄底策略') + methods('frenzy', '计算与检验') + saveCSV('history', '导出历史', 'code=' + s.code) + (ready ? btn('完整回测', 'test:frenzy', 'graph') : ''),
  );
  const intro = scoreCard(detail, s.d.previous?.frenzy) + rankCard(detail.components || []) +
    readout(s.d.name, h, groups.high, groups.eligible);
  const report = ready
    ? holdout(s, summary, h, groups) +
      `<div class="grid duo">${sensitivity(summary, h)}${increment(summary, s.frenzyTarget || 'returns')}</div>`
    : card('样本外表现', gap('可检验的历史不足', summary?.warnings?.[0] || '等待完整的历史分数和后续收益。'));
  return title + `<div class="grid thirds">${intro}</div>` + trend(s, specs) + components(detail) + report;
}
