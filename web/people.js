import {
  E,
  num,
  pct,
  signed,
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
    ? '公开节点仅取最近一页，单独观察'
    : broad
      ? '仅对同日达标的平台加权'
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
    '查看统计无需登录。' + caption + '。',
    methods('sentiment', '分类与算法') +
      saveCSV('social', '导出统计', 'code=' + s.code) +
      btn('导入样本', 'import:social', 'plus', 'bright'),
  );
  const main = ['xhs', 'weibo', 'douyin'];
  const latest = s.status?.jobs?.find((job) => job.finished && !job.name?.startsWith('CSV'));
  const warnings = (latest?.warnings || []).filter((w) => w.startsWith('社交公开样本 · '));
  const failed = (p) => warnings.some((w) => w.startsWith('社交公开样本 · ' + names[p] + ' '));
  const status = (p) => {
    const r = m[p];
    if (failed(p)) return '采集异常';
    if (!r) return '未接入样本';
    if (r.truncated) return '截断样本';
    if (r.score != null) return r.date === m.broad?.date ? '可评分' : '往期评分';
    if (r.count == null) return '无可用样本';
    if (r.reason && !/^(有效股票讨论不足|同口径有效历史不足)/.test(r.reason)) return '口径待核对';
    return r.count < cfg.min_posts ? '当日讨论不足' : '历史基线不足';
  };
  const coverage = m.broad?.coverage ?? 0;
  const rules = `各平台当日至少 ${cfg.min_posts} 条有效讨论，且此前 ${cfg.window} 个交易日内至少有 ${cfg.min_days} 个同口径有效日。宝妈指数需至少 ${cfg.min_platforms} 个主平台同日达标。`;
  const v = m.v2ex;
  const v2 = card(
    'V2EX · 免登录公开样本',
    (v
      ? `<div class="stats">${metric('首次收录主帖', num(v.raw_count, 0)) + metric('A 股有效讨论', check(v, 'count')) + metric('独立作者', check(v, 'authors'))}</div>
        <p class="hint">${E(v.date)} 批次 · 股票与投资节点</p>`
      : '<p class="summary-text">暂未取得公开主帖</p>') +
      '<p class="caption">仅采集各节点最近一页，可能包含旧帖。按首次可见日统计，不参与三平台评分，也不代表全网情绪。</p>' +
      btn('查沪市个人开户月报', 'retail', 'arrow', 'text'),
    failed('v2ex') ? badge('采集异常', 'watch') : external || !v ? badge('独立观察') : btn('查看样本', 'v2ex', 'arrow', 'text'),
  );
  const published = current?.score != null;
  const noMain = !main.some((p) => m[p]);
  const broadStatus = main.some(failed) ? '采集异常' : noMain ? '未接入样本' : '同日达标平台不足';
  const label = broad ? broadStatus : status(cur);
  const source = { xhs: '小红书笔记', weibo: '微博原帖', douyin: '抖音视频说明或转写' };
  const reason = broad
    ? noMain && !main.some(failed)
      ? '小红书、微博和抖音均缺少获准使用的样本。登录个人账号不会补齐数据。'
      : '宝妈指数汇总小红书、微博和抖音的合格样本，不推断作者身份。'
    : current
      ? current.reason || label
      : failed(cur)
        ? '最近一次采集未取得可用样本，详见下方采集提示。'
        : `本站尚未取得获准使用的${source[cur]}样本。登录个人账号不会补齐数据。`;
  const summary = external ? v2 : card(
    n,
    (published
      ? `<div class="hero-number">${num(current.score, 1)}<small> / 100</small></div>
         <p class="hint">${E(current.date)} · 分数日差 ${signed(x?.speed, 1, ' 点')}${x?.extreme ? ' · 极端区间' : ''}</p>
         <p class="caption">分数 ≤ 10 或 ≥ 90 时进入极端区间。</p>`
      : `<p class="summary-text">${E(reason)}</p>` +
        (broad
          ? `<p class="hint">同日可评分 ${coverage} / 3 个平台，至少需要 ${cfg.min_platforms} 个。</p>`
          : current
            ? `<p class="hint">有效讨论 ${check(current, 'count')} / ${cfg.min_posts} 条 · 有效历史 ${num(current.history_days, 0)} / ${cfg.min_days} 日</p>`
            : '<p class="caption">需由数据提供方授权。热门榜单无法核实独立作者和发帖意向，缺失值保留为空。</p>')) +
      (!published && (!current || (broad && noMain)) ? '<div class="inline">' + btn('使用 CSV 模板', 'import:social', 'file', 'text') + '</div>' : ''),
    published ? btn('历史检验', 'test:' + cur, 'graph', 'text') : badge(label, 'watch'),
  );
  const sampleCard = !external && x?.count != null
    ? card(
        '样本覆盖',
        `<div class="stats">${metric('讨论数', check(x, 'count')) + metric('独立作者', check(x, 'authors')) + metric('新增作者', check(x, 'new_authors'))}</div>
         <p class="caption">原始 ${num(x.raw_count, 0)} 条，迟到 ${num(x.late_count, 0)} 条。${broad ? '跨平台作者按账号计。' : '股票占比 ' + pct(x.stock_share) + '，仅稳定全量分母可计。'}</p>`,
      )
    : '';
  const intro = external ? summary : `<div class="grid ${sampleCard ? 'thirds' : 'duo'}">${summary + sampleCard + v2}</div>`;
  const active = m.broad?.contributors || [];
  const platforms = card(
    '宝妈指数 · 三平台覆盖',
    `<p class="hint">${rules}</p>` +
    table(
      ['平台', '状态', '最近样本', '有效讨论', '独立作者', '有效历史日', '情绪分', '权重', '贡献点'],
      main.map((p) => {
        const r = m[p],
          a = active.find((v) => v.platform === p);
        return [
          `<button class="table-btn" data-set="platform" data-value="${p}">${names[p]}</button>`,
          badge(status(p), failed(p) ? 'watch' : r?.score == null ? 'muted' : ''),
          E(r?.date || '—'),
          check(r, 'count'),
          check(r, 'authors'),
          num(r?.history_days, 0),
          num(r?.score, 1),
          pct(a?.weight * 100, 0),
          num(a?.contribution),
        ];
      }),
      `${!noMain && m.broad?.date ? E(m.broad.date) + ' 批次' : '当前'}可评分 ${coverage} / 3。各平台列出最近样本，只有同日达标且参与合成的平台显示权重与贡献。迟到样本不回填历史。`,
    ),
    link('sources', '查看数据来源'),
  );
  const notice = warnings.length
    ? card('最近一次采集提示', `<div class="warning-list">${warnings.map((w) => '<p>' + E(w) + '</p>').join('')}</div><p class="caption">已有批次保留原日期。</p>`, badge(E(brief(latest.finished)), 'watch'))
    : '';
  const detail =
    x?.count > 0 && (!broad || published)
      ? `<div class="grid duo">
   ${card(
     '意向分布',
     `<div class="bars">${Object.entries(topics)
       .slice(2)
       .map(([k, t]) => `<div><span>${t}</span>${rail(x[k])}<b>${pct(x[k])}</b></div>`)
       .join('')}</div><p class="caption">标签可以重叠。广告、反讽、劝阻与引用等按规则处理，未经独立人工抽样校准。</p>`,
   )}
   ${card(
     '样本口径',
     (published
       ? `<div class="stats">${metric('讨论量变化', signed(x.volume_change, 1)) + metric('作者变化', signed(x.author_change, 1))}</div>`
       : '') +
     `<p class="hint">${E(x.scope || '各平台按可比口径加权')}<br>可用时间　${E(brief(x.available_at))}</p>
      <p class="caption">${links.join('　') || '仅展示汇总统计。'}</p>`,
   )}
   </div>`
      : '';
  const history = samples.filter((row) => row.count != null);
  const hasScores = history.some((row) => row.score != null);
  if (!hasScores) {
    specs.social = {
      dates: history.map((row) => row.date),
      series: [{ name: '有效讨论数', data: history.map((row) => row.count), type: 'bar', precision: 0 }],
    };
  }
  const historyTitle = hasScores ? '样本数与情绪历史' : '各批次有效讨论数';
  const sampleDate = broad && x?.raw_count == null ? null : x?.date;
  return (
    top +
    `<div class="filter-row">${tabs('platform', origins, cur, '样本平台')}<span>${E(n)} · ${sampleDate ? '最近批次 ' + E(sampleDate) : '暂无样本'}</span></div>` +
    intro +
    notice +
    (external ? detail + platforms : platforms + detail) +
    (history.length > 1 ? card(historyTitle, chart('social', historyTitle, 'tall')) : '') +
    (history.length > 1 && history.some((row) => row.aggressive != null)
      ? `<div class="grid ${broad || external ? '' : 'duo'}">${broad || external ? '' : card('新增作者与讨论量日变化', chart('pulse', '新增作者和讨论量日变化') + '<p class="caption">左轴为新增账号，右轴为讨论量较上一交易日的变化。相邻两日须满足同一采样条件。</p>')}${card('情绪表达占比', chart('intent', '进取意向、恐慌、梭哈与怕踏空占比'))}</div>`
      : '') +
    card(
      '检验民间说法',
      `<div class="questions">${btn('讨论量暴增后，一个月表现如何？', 'test:xhs_jump', 'graph') + btn('单纯讨论量高呢？', 'test:xhs_volume', 'graph') + btn('新增作者有用吗？', 'test:xhs_authors', 'graph') + btn('梭哈意愿高企时，回撤是否更深？', 'test:allin', 'graph')}</div>`,
    )
  );
}

export function retailTable(report) {
  const series = new Map(report.items.map(x => [x.month, x.accounts]));
  const rows = report.items.slice().reverse().map(({month, accounts}) => {
    const [y, m] = month.split('-').map(Number);
    function change(n) {
      const base = series.get(new Date(Date.UTC(y, m - 1 - n, 1)).toISOString().slice(0, 7));
      return base ? pct(100 * (accounts / base - 1), 2) : '—';
    }
    return [E(month), num(accounts, 0), change(1), change(12)];
  });
  return '<p class="caption">沪市个人 A 股新开户数按户统计，同一人可有多个账户。月报只用于观察参与度，不纳入情绪评分或历史回测。</p>' +
    table(['月份', '开户数（户）', '环比', '同比'], rows, '本机查询于 ' + brief(report.seen)) +
    out('https://www.sse.com.cn/aboutus/publication/monthly/investor/', '上交所月报');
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
