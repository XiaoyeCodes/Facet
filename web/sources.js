import {
  E,
  I,
  num,
  pct,
  signed,
  brief,
  dateOnly,
  dot,
  badge,
  link,
  methods,
  btn,
  card,
  metric,
  table,
  gap,
  rail,
  boxTitle,
  saveCSV,
  out,
  names,
  paths,
  risks,
} from './ui.js';
const titles = { social: '社交样本', valuation: '历史估值', opinions: '公开观点' };
export const docTitles = {
  indicators: '指标计算与权重',
  frenzy: '散户狂热指数 · 计算与检验',
  bottom: '抄底策略 · 计算与检验',
  'frenzy-sources': '散户狂热指数 · 数据依据',
  backtesting: '回测与样本外验证',
  'valuation-sources': '行情与估值',
  'market-sources': '指数日报、融资与 VIX',
  'pb-archive': '中证月报档案',
  bond: '中债国债收益率',
  'social-sources': '社交平台接入',
  sentiment: '中文情绪分类',
  'opinion-sources': '观点核验',
  ai: '研究问答与隐私',
  research: '文献与开源项目',
  'data-dictionary': '数据字典与接口',
};
const labels = {
  close: '收盘点位',
  volume: '成交量',
  amount: '成交额',
  pe: '滚动 PE',
  pb: '市净率',
  vix: 'VIX',
  bond10: '10 年国债',
  yield_gap: '股债收益率差',
  margin_buy: '沪市融资买入',
  turnover: '换手率',
  breadth: '上涨占比',
  relative_volume: '相对成交量',
  momentum: '价格动量',
  margin: '相对融资额',
  volatility: '波动率',
};
Object.assign(docTitles, { 'social-datasets': '公开数据集核查', setup: '安装与维护' });
const states = { ok: '已完成', failed: '未成功', running: '正在更新', partial: '部分可用' };
export function sourcePage(s) {
  const q = s.providers,
    z = s.status,
    d = s.d;
  const count = q.items.filter((x) => x.stats?.n).length,
    latest = q.jobs[0],
    snap = q.snapshots.find((x) => x.code === s.code);
  const grouped = {
    finance: ['csindex', 'csi_daily', 'sse_margin', 'cboe', 'chinabond', 'szse_calendar', 'pb_archive'],
    social: ['xhs', 'weibo', 'douyin', 'v2ex'],
    views: ['sina_li', 'sina_finance_li', 'sina_live_li'],
    refs: ['qieman', 'xueqiu'],
  };
  const recorded = Object.values(grouped).flat();
  const more = q.items.filter((x) => !recorded.includes(x.id)).map((x) => x.id);
  if (more.length) grouped.files = more;
  const keys = {
    finance: '金融市场',
    social: '社交平台',
    views: '观点记录',
    refs: '人工核对',
    files: '本地数据',
  };
  const sources = Object.entries(grouped)
    .map(([k, ids]) =>
      card(
        keys[k],
        `<div class="providers">${q.items
          .filter((x) => ids.includes(x.id))
          .map((x) => {
            const st = x.stats;
            const state = st?.n
              ? '已有记录'
              : x.id === 'szse_calendar'
                ? '日历补充'
                : k === 'refs'
                  ? x.access
                  : k === 'social'
                    ? '待接入'
                    : '暂未入库';
            return `<details><summary><span><strong>${E(x.name)}</strong><small>${E(x.fields)}</small></span>${badge(E(state), st?.n ? '' : 'muted')}
      <span>${st?.n ? num(st.n, 0) + ' 条' : '—'}<small>${st?.start ? st.start + ' 至 ' + st.end : E(x.frequency)}</small></span>${I('down', 16)}</summary>
      <div class="source-copy"><p>${E(x.access)}　${E(x.frequency)}</p><p>${E(x.notes)}</p>
      <p>来源编号　${E(x.id)}　最近读取　${brief(st?.last_success)}　${out(x.url, '官方网站')}</p></div></details>`;
          })
          .join('')}</div>`,
      ),
    )
    .join('');
  const warnings = latest?.warnings || [];
  return (
    boxTitle(
      '数据来源',
      '公开来源、授权接口与本机档案。下列日期按观测日统计，最新可见时刻可在每日溯源中核对。',
      btn('补取历史', 'full', 'refresh', 'subtle', z.running ? 'disabled' : '') +
        btn(z.running ? '更新中' : '立即更新', 'update', 'refresh', 'bright', z.running ? 'disabled' : ''),
    ) +
    `<div class="grid thirds">${card('本机数据', `<div class="hero-number">${count}<small> / ${q.items.length} 个来源</small></div><p class="caption">合并所有指数与类型统计，记录数包含存档的修订版。部分来源只供核对。</p>`)}
    ${card('采集状态', `<h3 id="job-live">${z.running ? E(z.step) : latest ? states[latest.status] : '等待首次采集'}</h3><p class="hint">${z.enabled ? '服务运行时每天 ' + z.daily + ' 更新' : '自动采集已关闭'} · 北京时间</p><p class="caption">上次完成　${brief(q.jobs.find((x) => x.finished)?.finished)}</p>`, badge(z.running ? '运行中' : '本机'))}
    ${card('运行快照', `<div class="hero-number">${num(snap?.count ?? 0, 0)}<small> 份</small></div><p class="caption">${d.name} · ${brief(snap?.last)}<br>保留当时的分数、来源、覆盖和计算参数。</p>`, saveCSV('snapshots', '导出', 'code=' + s.code))}</div>` +
    (warnings.length
      ? card(
          '最近一次更新的提示',
          `<div class="warning-list">${warnings.map((x) => `<p>${E(x)}</p>`).join('')}</div>`,
          badge(warnings.length + ' 项', 'watch'),
        )
      : '') +
    card(
      '接入授权数据',
      `<div class="toolbar">${Object.entries(titles)
        .map(([k, t]) => btn('导入' + t, 'import:' + k, 'plus'))
        .join('')}${saveCSV('history', '导出指标历史', 'code=' + s.code)}</div>
      <p class="caption">使用本机 UTF-8 CSV 或按接入文档配置获准的服务端接口。没有稳定采样范围的平台不参与综合评分。历史估值按来源隔离。</p>`,
      methods('data-dictionary', '数据格式'),
    ) +
    sources +
    card(
      '研究手册',
      `<div class="docs">${Object.entries(docTitles)
        .map(([key, label]) => btn(label, 'doc:' + key, 'file', 'text'))
        .join('')}</div>`,
    ) +
    card(
      '采集记录',
      q.jobs.length
        ? table(
            ['启动时间', '任务', '结果', '读取', '新增 / 修订', '提示'],
            q.jobs.map((j) => [
              brief(j.started),
              E(j.name),
              states[j.status],
              num(j.n, 0),
              num(j.inserted, 0),
              j.warnings.length ? btn(j.warnings.length + ' 项', 'job:' + j.id, 'info', 'text') : '—',
            ]),
            '单个来源失败时保留已核实记录。首次安装会分批读取历史月报。任务进行中不要关闭进程。',
          )
        : gap('尚无采集记录'),
    )
  );
}
export function alertList(s) {
  const notes = s.d.alerts
    .map(
      (a) =>
        `<article>${badge(risks[a.severity] || '提醒', a.severity)}<h3>${E(a.title)}</h3><p>${E(a.detail)}</p>${link(a.page, paths[a.page])}</article>`,
    )
    .join('');
  return `<p class="hint">${s.d.name} · ${s.d.asof || '等待收盘'} · 本机观察</p><div class="alerts">${notes || gap('本期未触发观察规则')}<p class="caption">当前高低分阈值为 ${s.meta.config.alert_level} 与 ${100 - s.meta.config.alert_level}，单日分数变化达到 20 点会提示。提醒仅在本机显示。</p></div>`;
}
export function importMarkup(kind) {
  const con = {
    valuation:
      '日期采用 YYYY-MM-DD，代码保留六位。只接受 pe、pb 正数。来源编号以 import_ 开头，导入后按手册切换口径。',
    social: '只导入获准使用的公开内容。作者和帖子编号在本机匿名化，正文仅用于提取特征。',
    opinions: '依据发言原文填入发布时间、可核验链接和首次可用时间。未核验的条目不得计分。',
  };
  return `<p>${E(con[kind])}</p><p>请按原始表头提交 UTF-8 文件，不超过 12 MB，时间戳必须包含时区。校验失败整批回滚。</p><div class="toolbar">
   <a class="btn subtle" download href="/api/template/${kind}">${I('download', 15)}下载${titles[kind]}模板</a>${methods('data-dictionary', '字段说明')}</div>
   <form id="import-form" data-kind="${kind}"><input type="file" name="file" accept=".csv,text/csv" required><label class="consent"><input type="checkbox" required>我有权处理这批数据，已核实来源与可用时间。</label>
   <p class="warning-text" role="status"></p><button class="btn bright" type="submit">校验并写入本机</button></form>`;
}
export function traceMarkup(s, p) {
  const inputs = Object.entries(p.inputs)
    .filter(([, v]) => v)
    .map(
      ([k, r]) => `<article>
   <div class="spread inline"><b>${labels[k] || E(k)}</b><strong>${num(r.value, ['volume', 'amount', 'margin_buy'].includes(k) ? 0 : 4)} ${s.meta.units[k] || ''}</strong></div>
   <p>观测　${r.day}　可用　${brief(r.available)}</p>
   ${k === 'yield_gap' ? `<p>100 ÷ ${num(r.pe)} − ${num(r.bond10, 4)}</p>` : ''}
   <p>入库　${brief(r.seen)}　${out(r.url, r.source)} ${out(r.bond_url, '国债')}</p></article>`,
    )
    .join('');
  return `<p>${s.d.name} · ${p.recorded_at ? '本机留痕时间 ' + brief(p.recorded_at) + '，采用当时的输入和参数。' : '按北京时间当日可得信息重建，历史入库时间可能晚于估计的可用时间。'}</p>
    ${p.frenzy != null ? `<p class="caption">散户狂热 ${num(p.frenzy, 2)} 分 · 融资强度 ${pct(p.frenzy_margin, 2)} · 小盘成交占比 ${pct(p.frenzy_share, 2)} · 相对涨幅 ${num(p.frenzy_spread, 2)} 个百分点</p>` : ''}
    <div class="stats">${metric('恐贪', num(p.fear, 1)) + metric('综合温度', num(p.temperature, 1)) + metric('PE 分位', pct(p.pe_rank, 2))}</div>
    <h3>可用输入</h3><div class="alerts">${inputs || gap('当日没有可用输入')}</div>
    <h3>历史分位复核</h3>${table(
      ['指标', '值', '更低', '相等', '总数'],
      Object.entries(p.ranks).map(([k, r]) => [
        labels[k] || k,
        num(r.value, 4),
        num(r.less, 0),
        num(r.equal, 0),
        num(r.n, 0),
      ]),
      '分位数 = 100 ×（更低数 + 0.5 × 相等数）÷ 先前有效数。低波动偏好用 100 减去分位数。',
    )}
     <h3>同日讨论与观点</h3>${
       p.social.length
         ? table(
             ['平台', '有效讨论', '作者', '分数'],
             p.social.map((x) => [names[x.platform], num(x.count, 0), num(x.authors, 0), num(x.score, 1)]),
           )
         : '<p>当日没有合格的社交样本。</p>'
     }
     <p>李大霄观点　留痕 ${num(p.view, 1)}　回顾 ${num(p.review, 1)}</p>${methods('indicators')}`;
}
// No raw HTML from Markdown. Render local text and allow explicit HTTPS links only.
const inline = (t) =>
  E(t)
    .replace(
      /\[([^\]]+)\]\((https:\/\/[^()\s]+)\)/g,
      '<a class="out" rel="noreferrer" target="_blank" href="$2">$1</a>',
    )
    .replace(/\[([^\]]+)\]\((?:\.\/)?([a-z0-9-]+)\.md(?:#[^)]*)?\)/g, (_, label, key) =>
      Object.hasOwn(docTitles, key)
        ? `<button class="btn text" data-action="doc:${key}">${label}</button>`
        : label,
    )
    .replace(/\[([^\]]+)\]\((?:\.\.\/)+(?:prism|data|scripts)\/[^()]+\)/g, '<code>$1</code>')
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\x60([^\x60]+)\x60/g, '<code>$1</code>');
export function renderDoc(src) {
  const lines = src.replace(/\r/g, '').split('\n');
  let html = '',
    pre = null,
    grid = [];
  function endTable() {
    if (grid.length) {
      const heads = grid.shift();
      html += table(
        heads,
        grid.filter((r) => !r.every((x) => /^[-: ]+$/.test(x))),
      );
      grid = [];
    }
  }
  for (const t of lines) {
    if (t.startsWith('\x60\x60\x60')) {
      if (pre) {
        html += '<pre>' + E(pre.join('\n')) + '</pre>';
        pre = null;
      } else {
        pre = [];
      }
      continue;
    }
    if (pre) {
      pre.push(t);
      continue;
    }
    if (t.startsWith('|')) {
      grid.push(
        t
          .replace(/^\||\|$/g, '')
          .split('|')
          .map((x) => inline(x.trim())),
      );
      continue;
    }
    endTable();
    if (!t.trim() || t === '---') continue;
    if (/^#+ /.test(t)) {
      html += '<h3>' + inline(t.replace(/^#+ /, '')) + '</h3>';
      continue;
    }
    html += '<p>' + inline(t.replace(/^[-*] /, '• ').replace(/^> /, '')) + '</p>';
  }
  endTable();
  return '<div class="doc">' + html + '</div>';
}
