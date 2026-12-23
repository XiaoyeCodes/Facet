import {
  E,
  I,
  num,
  pct,
  signed,
  delta,
  brief,
  dateOnly,
  direction,
  dot,
  badge,
  link,
  methods,
  btn,
  card,
  metric,
  select,
  tabs,
  chart,
  table,
  gap,
  rail,
  boxTitle,
  saveCSV,
  out,
  names,
} from './ui.js';
export const horizons = { 5: '5 日', 20: '20 日', 60: '60 日' };
const periodNames = { test: '样本外', train: '开发期', all: '全样本' };
const groups = {
  market: '全部交易日',
  eligible: '同指标可用日',
  mom_up: '20 日动量为正',
  mom_down: '20 日动量非正',
  high: '高分组',
  low: '低分组',
};
const descriptions = {
  insufficient: '样本不足',
  constant: '缺少变化',
  collinear: '共线或不稳定',
  ok: '可比较',
};
function assessment(r, h, level) {
  if (!r?.n) return '还没有完成观察窗口的事件，暂时无法判断。';
  if (!r.sufficient) return `高分组只剩 ${r.n_nonoverlap} 个不重叠窗口。样本不足，暂不判断预测效果。`;
  const diff = r.excess_return;
  if (
    r.boot_low != null &&
    r.ci_low != null &&
    (r.boot_low <= 0 && r.boot_high >= 0) !== (r.ci_low <= 0 && r.ci_high >= 0)
  )
    return '两种区间对收益差是否跨零的判断不一致，结果对推断方法敏感。';
  return `分数达到 ${level} 时，未来 ${h} 个交易日平均收益较同指标可用日${diff >= 0 ? '高' : '低'} ${num(Math.abs(diff))} 个百分点。${r.ci_low == null ? '独立样本尚不足以给出稳健区间。' : r.ci_low <= 0 && r.ci_high >= 0 ? '收益差区间跨过零，尚不足以区分方向。' : '区间未跨零，但未校正多重检验。'}`;
}
const interval = (r) => (r.ci_low == null ? '—' : num(r.ci_low) + ' 至 ' + num(r.ci_high));
const blocks = (r) =>
  r.boot_low == null
    ? '—'
    : num(r.boot_low) +
      ' 至 ' +
      num(r.boot_high) +
      '<small class="under">' +
      r.boot_block +
      ' 日 / ' +
      r.boot_reps +
      ' 次</small>';
export function study(s, specs) {
  const t = s.backtest,
    name = s.meta.signals[s.signal],
    h = +s.horizon;
  const data = t.rows.filter((r) => r.period === s.period && r.horizon === h);
  const high = data.find((r) => r.group === 'high'),
    low = data.find((r) => r.group === 'low'),
    base = data.find((r) => r.group === 'eligible');
  const download = `code=${s.code}&signal=${s.signal}&threshold=${s.threshold}&split=${s.split}&vintage=${s.vintage}`;
  const sens = t.sensitivity.filter((r) => r.horizon === h);
  const events = t.events.filter((r) => r.horizon === h && (r.period === s.period || s.period === 'all'));
  const rank = s.independent;
  const controls = `<div class="filter-row filters">
    ${select('signal', s.meta.signals, s.signal, '研究信号')}
    ${select('threshold', { 70: '70 / 30', 75: '75 / 25', 80: '80 / 20', 85: '85 / 15', 90: '90 / 10', [s.meta.config.alert_level]: s.meta.config.alert_level + ' / ' + (100 - s.meta.config.alert_level) }, s.threshold, '高 / 低')}
    ${select('split', { 0.6: '60 / 40', 0.7: '70 / 30', 0.8: '80 / 20', [s.meta.config.split]: Number((100 * s.meta.config.split).toFixed(2)) + ' / ' + Number((100 - 100 * s.meta.config.split).toFixed(2)) }, s.split, '时间切分')}
    ${tabs('horizon', horizons, s.horizon, '后续窗口')}</div>`;
  const context = t.n_days
    ? `${s.d.name}　${t.start} 至 ${s.d.asof}　共 ${num(t.n_days, 0)} 个交易日`
    : s.d.name + '　待积累交易日当晚的快照';
  const hero = `<div class="grid thirds">
  ${card('高分组 · ≥ ' + s.threshold, `<div class="hero-number">${signed(high.mean_return)}</div><p class="hint">${num(high.n, 0)} 次信号 · ${high.n_nonoverlap} 个不重叠窗口</p><p class="caption">平均最大回撤 ${pct(high.mean_drawdown, 2)}</p>`, badge(periodNames[s.period]))}
  ${card('低分组 · ≤ ' + (100 - s.threshold), `<div class="hero-number">${signed(low.mean_return)}</div><p class="hint">${num(low.n, 0)} 次信号 · ${low.n_nonoverlap} 个不重叠窗口</p><p class="caption">平均最大回撤 ${pct(low.mean_drawdown, 2)}</p>`, badge('未来 ' + h + ' 日'))}
  ${card('研究结论', `<p class="summary-text">${assessment(high, h, s.threshold)}</p><p class="caption">基准收益 ${signed(base.mean_return)} · ${name}</p>`)}
  </div>`;
  const comparisons = table(
    [
      '组别',
      '窗口数',
      '无重叠',
      '重叠率',
      '平均收益',
      '中位收益',
      '平均回撤',
      '年化波动',
      '上涨占比',
      '收益差 / pp',
      'HAC 95%',
      '分块重抽 95%',
    ],
    data.map((r) => [
      groups[r.group] + (r.sufficient ? '' : '<small class="under">样本不足</small>'),
      num(r.n, 0),
      r.n_nonoverlap,
      pct(r.overlap_pct),
      delta(r.mean_return),
      signed(r.median_return),
      pct(r.mean_drawdown, 2),
      pct(r.mean_volatility),
      pct(r.win_rate),
      signed(r.excess_return, 2, ''),
      interval(r),
      blocks(r),
    ]),
    `从下一个交易日收盘起持有 ${h} 日。两期之间剔除跨界窗口。收益差相对同指标可用日，两列区间单位为百分点。分块重抽只对合格的样本外高低组计算，列出块长和有效次数，空白表示不适用或证据不足。`,
  );
  const independent = card(
    '独立预测能力',
    table(
      [
        '候选指标',
        '开发 / 样本外',
        '无重叠',
        '基准 RMSE',
        '加入指标后',
        '增量 / pp',
        '相关最高的指标',
        '相关系数',
        '再控制后 / pp',
        '状态',
      ],
      rank.map((r) => [
        `<button class="table-btn" data-action="test:${r.signal}">${s.meta.signals[r.signal]}</button>`,
        r.n_train + ' / ' + r.n_test,
        r.n_nonoverlap,
        num(r.baseline_rmse, 3),
        num(r.model_rmse, 3),
        signed(r.delta_r2, 3, ''),
        s.meta.signals[r.peer] || '—',
        num(r.max_corr, 3),
        signed(r.peer_test?.delta_r2, 3, ''),
        descriptions[r.status] || '—',
      ]),
      `未来 ${h} 个交易日，按时间扩展训练。基准控制 1 日及 20 日收益、20 日波动率。增量为相对预测误差改善，正值代表样本外均方误差较低。再控制列加入训练期相关性最高的同伴。散户狂热从首个有效得分日起切分，其他指标按基准历史切分。按所选 ${Math.round(s.split * 100)}% 时间切分。`,
    ),
    saveCSV('independent', '导出', download + '&horizon=' + h),
  );
  const robustness = card(
    '阈值敏感性',
    table(
      ['样本外门槛', '窗口数', '无重叠', '平均收益', '收益差 / pp', '平均最大回撤', '年化波动率', '判读'],
      sens.map((r) => [
        (r.group === 'high' ? '≥ ' + r.threshold : '≤ ' + (100 - r.threshold)) + ' 分',
        r.n,
        r.n_nonoverlap,
        delta(r.mean_return),
        signed(r.excess_return, 2, ''),
        pct(r.mean_drawdown, 2),
        pct(r.mean_volatility),
        r.sufficient ? '供比较' : '样本不足',
      ]),
      '保持信号、时间切分和持有周期不变，仅改变高低分阈值。结果用于稳定性检查，未据此选择参数。',
    ),
    saveCSV('sensitivity', '导出', download),
  );
  const list = card(
    '信号记录',
    events.length
      ? table(
          [
            '信号日',
            '分组',
            '分数',
            '入场收盘日',
            '期末收盘日',
            '区间收益',
            '最大回撤',
            '波动率',
            '无重叠样本',
          ],
          events
            .slice(0, 15)
            .map((r) => [
              btn(r.date, 'trace:' + r.date, '', 'text'),
              groups[r.group],
              num(r.score, 1),
              r.entry_date,
              r.exit_date,
              delta(r.return_pct),
              pct(r.drawdown_pct, 2),
              pct(r.volatility_pct, 2),
              (s.period === 'all' ? r.nonoverlap_all : r.nonoverlap) ? '是' : '—',
            ]),
          '列表展示近期事件。导出包含全部周期，purged 表示跨越切分边界。',
        )
      : gap('本时段没有已完成的事件'),
    saveCSV('events', '全部事件', download),
  );
  return (
    boxTitle(
      '历史回测',
      context,
      tabs('vintage', { history: '历史重建', recorded: '本机留痕' }, s.vintage, '数据时点') +
        methods('backtesting', '验证方法') +
        saveCSV('rows', '导出结果', download),
    ) +
    controls +
    `<div class="section-title"><h2>${E(name)} · ${h} 日表现</h2>${tabs('period', periodNames, s.period, '检验时段')}</div>
   <p class="caption note">${s.signal === 'review' ? '历史发言由事后选取，只供回顾。 ' : ''}${s.signal === 'hot_and_rich' ? '高分要求估值与情绪同时高，低分只需一项低。 ' : ''}${s.vintage === 'recorded' ? '只使用交易日当天最后保存的同版本、同参数快照。跨日补采不能回填。' : '按历史可得时间重建，并非实盘留痕。'}${t.split_date ? '样本外始于 ' + t.split_date + '。' : ''}共 ${num(t.n_scores, 0)} 个有效信号日。每组至少 ${t.min_events} 个非重叠窗口才能解读。</p>` +
    (t.n_scores
      ? hero
      : card(
          '',
          gap(
            '该指标还没有满足条件的信号日',
            name + ' 暂时无法回答历史表现。仍可查看完整市场基准、其他指标与独立检验。',
            link('sources', '核对数据覆盖'),
          ),
        )) +
    card(
      '事件与对照',
      comparisons +
        `<details><summary>限制与统计说明</summary>${t.warnings.map((w) => `<p>${E(w)}</p>`).join('')}</details>`,
    ) +
    (t.n_scores ? robustness + list : '') +
    independent
  );
}

const prompts = [
  '小红书炒股讨论量暴增后，未来一个月市场表现如何？',
  '大量用户表达梭哈意愿时，市场回撤风险是否上升？',
  '李大霄的观点是否具有反向参考价值？',
  '高估值叠加散户情绪亢奋时，历史表现如何？',
  '哪些指标具有独立预测能力，哪些只是重复反映市场涨跌？',
];
export function researchAI(s) {
  const a = s.meta.ai;
  const t = s.answer;
  const result = t
    ? `<div class="response"><h2>${E(s.question)}</h2>
     ${t.error ? `<p class="warning-text">${E(t.error)}</p>` : ''}
     ${t.answer ? `<h3>${E(t.provider.provider)} · ${E(t.provider.model)}</h3><p class="answer-body">${E(t.answer)}</p>` : ''}
     <h3>本地统计解读</h3><p class="answer-body">${E(t.local)}</p>
     <div class="toolbar">${btn('核对 ' + t.horizon + ' 日回测', 'test:' + t.signal, 'graph') + btn('数据来源', 'sources', 'file')}</div>
     <details><summary>展开本次使用的证据</summary><pre>${E(JSON.stringify(t.evidence, null, 2))}</pre></details></div>`
    : `<p class="empty-ask">从你想验证的市场现象开始</p><div class="prompt-list">${prompts.map((q, i) => `<button data-action="prompt:${i}"><span>${q}</span>${I('arrow', 16)}</button>`).join('')}</div>`;
  return (
    boxTitle(
      '研究问答',
      s.d.name + '　数据截至 ' + s.d.asof,
      methods('ai', '问答口径') + methods('backtesting', '统计依据'),
    ) +
    `<div class="grid ask-grid">${card(
      '',
      `<div id="answer">${s.asking ? gap('正在核对数据…', '本次请求将使用所选窗口的本地回测。') : result}</div>
    <form id="ask-form"><textarea name="question" rows="3" placeholder="例如，沪深 300 高估值时，未来 20 日的平均回撤是多少？" required minlength="2" maxlength="650" aria-label="研究问题">${E(s.draft)}</textarea>
    <div class="inline spread">${tabs('horizon', horizons, s.horizon, '检验周期')}
    <button type="submit" class="btn bright" ${s.asking ? 'disabled' : ''}>${s.remote ? '发送并解读' : '本地分析'}${I('send', 16)}</button></div></form>`,
    )}
   ${card(
     '分析方式',
     `<div class="radio-cards">
     <label><input type="radio" name="aiMode" value="local" ${s.remote ? '' : 'checked'}><div><b>仅本地计算</b><p>用预设命题和真实样本生成可核对的统计摘要。</p></div></label>
     <label><input type="radio" name="aiMode" value="remote" ${s.remote ? 'checked' : ''} ${a.configured ? '' : 'disabled'}><div><b>${E(a.provider)} 解读</b><p>${a.configured ? E(a.model) + ' · 发送时验证' : '尚未配置'}</p></div></label></div>
     <p class="caption">外部模型只会收到本次问题与汇总结果，不发送帖子正文、账号、文件或密钥。请求可能产生服务商费用。请勿在问题里输入敏感信息。</p>
     <div class="sep"></div>${select('signal', s.meta.signals, s.signal, '默认信号')}<p class="caption">若问题点名了某一指标，则优先使用该指标。回答仅供研究。</p>`,
   )}
   </div>`
  );
}
export const promptAt = (i) => prompts[i];
