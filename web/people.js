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
const topics = {
  volume_change: '讨论量变化',
  author_change: '作者数变化',
  fomo: '怕踏空',
  chase: '追涨',
  full: '满仓',
  allin: '梭哈',
  leverage: '借钱 / 杠杆',
  add: '加仓',
  panic: '恐慌卖出',
};
const origins = { broad: '宝妈指数', xhs: '小红书', weibo: '微博', douyin: '抖音', v2ex: 'V2EX 样本' };
const check = (x, n) => (x?.count == null ? '—' : num(x[n], 0));
export function social(s, specs) {
  const d = s.d,
    cur = s.platform,
    m = d.social,
    current = m[cur],
    cfg = s.meta.config.social;
  const samples = s.social.items.filter((x) => x.platform === cur);
  const external = cur === 'v2ex',
    broad = cur === 'broad';
  const caption = external
    ? '截断采样，仅作独立研究'
    : broad
      ? '同日达标平台加权，不推断用户身份'
      : '同一采样范围内比较，发帖意向不代表实际持仓';
  const n = cur === 'xhs' ? '小红书指数' : origins[cur];
  const dates = samples.map((r) => r.date);
  specs.pulse = {
    dates,
    series: [
      { name: '新增作者', data: samples.map((r) => r.new_authors), type: 'bar', precision: 0 },
      {
        name: '讨论数日变化',
        data: samples.map((r) => r.day_change),
        unit: '%',
        secondary: true,
        dots: true,
      },
    ],
    dual: true,
  };
  specs.intent = {
    dates,
    bounds: [0, 100],
    series: [
      ['aggressive', '进取'],
      ['panic', '恐慌'],
      ['allin', '梭哈'],
      ['fomo', '怕踏空'],
    ].map(([key, name]) => ({ name, data: samples.map((r) => r[key]), unit: '%', dots: true })),
  };
  const x = s.social.summary[cur],
    links = (x?.evidence || []).map((a, i) => out(a, '原帖 ' + (i + 1)));
  specs.social = {
    dates: samples.map((r) => r.date),
    series: [
      { name: '情绪分数', data: samples.map((r) => r.score), dots: true },
      { name: '有效讨论数', data: samples.map((r) => r.count), type: 'bar', secondary: true, precision: 0 },
    ],
    dual: true,
    bounds: [0, 100],
    empty: '等待有效样本',
  };
  const top = boxTitle(
    '社交情绪',
    '小红书指数与多平台散户情绪　' + caption,
    methods('sentiment', '分类与算法') +
      saveCSV('social', '导出统计', 'code=' + s.code) +
      btn('导入样本', 'import:social', 'plus', 'bright'),
  );
  const intro = `<div class="grid thirds">
  ${card(n, `<div class="hero-number">${num(current?.score, 1)}<small>${external ? '截断观察' : ' / 100'}</small></div><p class="hint">${current?.date || '没有可用观测'}</p><p class="caption">${E(current?.reason || (!current ? '需提供获准数据才能计算。' : '按历史基线计算'))}</p>`, external ? '' : btn('历史检验', 'test:' + cur, 'graph', 'text'))}
  ${card(
    '样本覆盖',
    `<div class="stats">${metric('讨论数', check(x, 'count')) + metric('独立作者', check(x, 'authors')) + metric('新增作者', check(x, 'new_authors'))}</div>
    <p class="caption">${x?.raw_count == null ? '没有取得可比样本。作者数缺失不代表零参与。' : `原始 ${x.raw_count} 条，迟到 ${x.late_count ?? 0} 条。${external ? '本批按首次可见日列示，不能推算全平台。' : broad ? '跨平台作者按账号计，未尝试跨站识别个人。' : '股票占比 ' + pct(x.stock_share) + '，仅稳定全量分母可计。'}`}</p>`,
  )}
  ${card(
    '变化速度',
    `<div class="stats">${metric('分数日差', signed(x?.speed, 1, ' 点')) + metric('极端情绪', x?.extreme === true ? '是' : x?.extreme === false ? '否' : '—')}</div>
    <p class="caption">低于等于 10 或高于等于 90 分为极端区间。每平台至少 ${cfg.min_posts} 条有效讨论，过去 ${cfg.window} 日至少 ${cfg.min_days} 个有效日。</p>`,
  )}
  </div>`;
  const active = m.broad?.contributors || [];
  const platforms = card(
    '多平台贡献',
    table(
      ['平台', '最近样本', '讨论数', '作者', '历史日', '情绪分', '权重', '贡献点', '状态'],
      ['xhs', 'weibo', 'douyin', 'v2ex'].map((p) => {
        const r = m[p],
          a = active.find((v) => v.platform === p);
        return [
          `<button class="table-btn" data-set="platform" data-value="${p}">${names[p]}</button>`,
          r?.date || '—',
          check(r, 'count'),
          check(r, 'authors'),
          num(r?.history_days, 0),
          num(r?.score, 1),
          pct(a?.weight * 100, 0),
          num(a?.contribution),
          p === 'v2ex' ? '单列观察' : r?.score != null ? '可计算' : !r ? '待接入' : '积累中',
        ];
      }),
      `只有同日满足条件的 ${cfg.min_platforms} 个及以上主平台才发布宝妈指数。当前批次覆盖 ${m.broad?.coverage || 0} / 3。V2EX 永不计入。`,
    ),
    link('sources', '接入方式'),
  );
  const lastBatch = m.v2ex;
  const detail =
    x?.count != null
      ? `<div class="grid duo">
   ${card(
     '意向分布',
     `<div class="bars">${Object.entries(topics)
       .slice(2)
       .map(([k, t]) => `<div><span>${t}</span>${rail(x[k])}<b>${pct(x[k])}</b></div>`)
       .join(
         '',
       )}</div><p class="caption">标签可以重叠。广告、反讽、劝阻与引用等按规则处理，未经独立人工抽样校准。</p>`,
   )}
   ${card(
     '审查样本',
     `<div class="stats">${metric('讨论量变化', signed(x.volume_change, 1)) + metric('作者变化', signed(x.author_change, 1))}</div><p class="caption">${E(x.scope || '各平台按可比口径加权')}<br>可用时间　${brief(x.available_at)}</p>
   <p class="hint">${links.join('　') || '跨平台汇总请在平台详情查证。'}</p>`,
   )}
   </div>`
      : card(
          '数据接入',
          gap(
            '本项尚无可比的公开样本',
            '原始笔记、博文或视频描述需要授权。没有合格数据时，趋势、作者数和分数均留空。',
            btn('使用 CSV 模板', 'import:social', 'file'),
          ),
        );
  const v2 = external
    ? ''
    : card(
        '独立观察　V2EX',
        lastBatch
          ? `<p class="summary-text">${lastBatch.date} 首次发现 ${lastBatch.raw_count} 条主帖，其中 ${lastBatch.count} 条明确讨论 A 股，涉及 ${lastBatch.authors} 位作者。</p><p class="caption">节点最近一页存在截断与旧帖，不能用于推断当日全网情绪。</p>`
          : gap('尚未采集该节点'),
        btn('核对分类', 'v2ex', 'external', 'text'),
      );
  return (
    top +
    `<div class="filter-row">${tabs('platform', origins, cur, '样本平台')}<span>${E(n)} · ${E(x?.date || '待接入')}</span></div>` +
    intro +
    platforms +
    detail +
    (samples.length > 1 ? card('样本数与情绪历史', chart('social', '有效讨论数和得分', 'tall')) : '') +
    v2 +
    (samples.length > 1
      ? `<div class="grid ${broad ? '' : 'duo'}">${broad ? '' : card('新增作者与讨论量日变化', chart('pulse', '新增作者和讨论量日变化') + '<p class="caption">左轴为新增账号，右轴为讨论量较上一交易日的变化。相邻两日须满足同一采样条件。</p>')}${card('情绪表达占比', chart('intent', '进取意向、恐慌、梭哈与怕踏空占比'))}</div>`
      : '') +
    card(
      '检验民间说法',
      `<div class="questions">${btn('讨论量暴增后，一个月表现如何？', 'test:xhs_jump', 'graph') + btn('单纯讨论量高呢？', 'test:xhs_volume', 'graph') + btn('新增作者有用吗？', 'test:xhs_authors', 'graph') + btn('梭哈意愿高企时，回撤是否更深？', 'test:allin', 'graph')}</div>`,
    )
  );
}

export function views(s, specs) {
  const { summary: m, items } = s.opinions;
  const list = items.filter(
    (r) =>
      s.viewFilter === 'all' ||
      (s.viewFilter === 'eligible'
        ? r.eligible
        : s.viewFilter === 'pending'
          ? !r.verified
          : r.verified && !r.eligible),
  );
  const marks = items.filter((r) => r.eligible).reverse();
  specs.views = {
    dates: marks.map((r) => r.published_at.slice(0, 10)),
    series: [{ name: '公开观点强度', type: 'bar', data: marks.map((r) => r.direction), precision: 0 }],
    bounds: [-2, 2],
  };
  const latest = items.find((r) => r.eligible);
  const cards = `<div class="grid thirds">${card('最新可评发言', `<div class="hero-number">${direction(latest?.direction)}<small> ${dateOnly(latest?.published_at)}</small></div><p class="caption">${E(latest?.summary || '尚无可用观点')} </p>`, latest ? out(latest.url, '原文') : '')}
   ${card('A 股观点指数', `<div class="hero-number">${num(m.direction, 1)}<small> / 100</small></div><p class="caption">${m.direction == null ? '今日没有符合实时留痕口径的新增观点，前次读数不顺延。' : '同日有效记录取算术均值。'}仅统计明确指向 A 股的观点。</p>`, badge('严格时点'))}
   ${card(
     '观点变化',
     `<div class="stats">${metric('可评', num(m.eligible, 0, ' 条')) + metric('变向率', pct(m.frequency)) + metric('平均强度', num(m.intensity))}</div>
     <p class="caption">以相邻方向符号是否变化为准，强度为方向绝对值的平均数。样本不代表全部历史发言。</p>`,
   )}
   </div>`;
  return (
    boxTitle(
      '李大霄观点',
      '按公开时间排序，分开核验本人表述、节目预告和转载。',
      methods('opinion-sources', '核验口径') +
        saveCSV('opinions', '导出清单', 'code=' + s.code) +
        btn('补录观点', 'import:opinions', 'plus'),
    ) +
    cards +
    card(
      '公开观点方向',
      chart('views', '历次观点方向，从强烈偏空到强烈偏多') +
        `<p class="caption">按发言次序排列。−2 为强烈偏空，0 为中性，+2 为强烈偏多。回顾按可证公开日期复盘，严格检验还要求当时已完成核验。未预设反向关系。</p>`,
      `<div class="toolbar">${btn('回顾检验', 'test:review', 'graph') + btn('严格检验', 'test:view', 'clock')}</div>`,
    ) +
    card(
      '公开时间线',
      `<div class="timeline">${
        list
          .slice(0, s.viewLimit)
          .map(
            (
              r,
            ) => `<article><div class="when"><time>${brief(r.published_at)}</time><small>${E(r.kind)}</small></div>
        <div><div class="inline">${r.verified ? badge(direction(r.direction) + (r.direction == null ? '' : ' ' + signed(r.direction, 0, ''))) : badge('待核实', 'watch')}<span>${E(r.scope)}</span><span>${E(r.horizon)}</span>${r.eligible ? dot('可评') : ''}</div>
        <p>${E(r.summary)}</p><details><summary>核验依据与时点</summary>
        <p>${E(r.reason)}${r.condition ? '　条件　' + E(r.condition) : ''}</p>
        <p>公开可证　${brief(r.source_available_at)}　可用于留痕检验　${brief(r.available_at)}${r.timestamp ? '　视频片段 ' + E(r.timestamp) : ''}</p>
        ${(r.related_urls || '')
          .split('|')
          .map((u, j) => out(u, '相关出处 ' + (j + 1)))
          .join('　')}</details></div>
        <div>${out(r.url, '原始出处')}</div></article>`,
          )
          .join('') || gap('此类记录为空')
      }</div>
        ${list.length > s.viewLimit ? btn('再显示 15 条', 'more', 'down') : ''}`,
      tabs(
        'viewFilter',
        { all: '全部 ' + m.records, eligible: '可评 ' + m.eligible, other: '其他范围', pending: '待核实' },
        s.viewFilter,
      ),
    )
  );
}
