const glyphs = {
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  external: 'M6 18 18 6M6 6h12v12',
  down: 'm6 9 6 6 6-6',
  left: 'm15 18-6-6 6-6',
  close: 'M6 6l12 12m0-12L6 18',
  refresh: 'M20 10a8.2 8.2 0 1 0-1.5 7M20 4v6h-6',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 11v5m0-9v.5',
  spark: 'M10 4c0 5-2.5 8-8 8 5.5 0 8 3 8 8 0-5 2.5-8 8-8-5.5 0-8-3-8-8Zm8-3v6m-3-3h6',
  bell: 'M5 10a7 7 0 1 1 14 0c0 4 2 5 2 7H3c0-2 2-3 2-7Zm5 10a2.5 2.5 0 0 0 4 0',
  copy: 'M8 8h12v13H8zM4 16V3h11',
  file: 'M6 3h9l4 4v14H6V3Zm4 9h5m-5 4h5M14 3v5h5',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 7v5l4 2',
  slider: 'M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zm6 10h4v4h-4z',
  plus: 'M12 5v14M5 12h14',
  check: 'm5 12 5 5L20 6',
  graph: 'M3 4v16h18M6 15l5-6 4 3 6-7',
  send: 'M12 20V4M5 11l7-7 7 7',
};
export const I = (k, size = 17) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${glyphs[k] || glyphs.arrow}"/></svg>`;
export const E = (x) =>
  String(x ?? '').replace(
    /[&<>"']/g,
    (s) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[s],
  );
export const num = (v, d = 2, s = '') =>
  Number.isFinite(v)
    ? Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) + s
    : '—';
export const pct = (v, d = 1) => num(v, d, '%');
export const signed = (v, d = 2, unit = '%') =>
  Number.isFinite(v) ? (v > 0 ? '+' : v < 0 ? '−' : '') + num(Math.abs(v), d, unit) : '—';
export const delta = (v, d = 2, unit = '%') =>
  `<span class="delta ${v > 0 ? 'pos' : v < 0 ? 'neg' : ''}">${signed(v, d, unit)}</span>`;
export const brief = (s) => (s ? String(s).slice(0, 16).replace('T', ' ') : '暂无');
export const dateOnly = (s) => (s ? String(s).slice(0, 10) : '—');
export const labelScore = (v) =>
  !Number.isFinite(v)
    ? '样本不足'
    : v >= 80
      ? '极度贪婪'
      : v >= 60
        ? '贪婪'
        : v >= 40
          ? '中性'
          : v >= 20
            ? '恐惧'
            : '极度恐惧';
export const direction = (v) =>
  !Number.isFinite(v)
    ? '未判定'
    : { '-2': '强烈偏空', '-1': '偏空', 0: '中性', 1: '偏多', 2: '强烈偏多' }[v] || '未判定';
export const paths = {
  overview: '市场总览',
  social: '社交情绪',
  views: '李大霄观点',
  valuation: '估值对照',
  fear: '恐惧与贪婪',
  frenzy: '散户狂热指数',
  bottom: '抄底策略对比',
  backtest: '历史回测',
  sources: '数据来源',
  ai: 'AI 解读',
};
export const names = { xhs: '小红书', weibo: '微博', douyin: '抖音', v2ex: 'V2EX', broad: '宝妈指数' };
export const options = (items, value) =>
  Object.entries(items)
    .map(
      ([k, v]) =>
        `<option value="${E(k)}" ${String(k) === String(value) ? 'selected' : ''}>${E(v)}</option>`,
    )
    .join('');
export const select = (key, items, value, title) =>
  `<label class="selectbox">${title ? `<span>${E(title)}</span>` : ''}<select aria-label="${E(title || '选择基准指数')}" data-set="${key}">${options(items, value)}</select>${I('down', 14)}</label>`;
export const tabs = (key, items, value, title = '显示范围') =>
  `<div class="segments" role="group" aria-label="${title}">${Object.entries(items)
    .map(
      ([k, t]) =>
        `<button type="button" data-set="${key}" data-value="${E(k)}" aria-pressed="${String(k) === String(value)}">${E(t)}</button>`,
    )
    .join('')}</div>`;
export const btn = (text, action, icon = '', kind = 'subtle', extra = '') =>
  `<button type="button" class="btn ${kind}" data-action="${E(action)}" ${extra}>${icon ? I(icon, 15) : ''}${text}</button>`;
export const iconBtn = (title, action, icon, extra = '') =>
  `<button type="button" class="iconbtn" data-action="${E(action)}" aria-label="${E(title)}" title="${E(title)}" ${extra}>${I(icon)}</button>`;
export const link = (page, text, kind = 'jump') =>
  `<a class="${kind}" href="#${page}">${text} ${I('external', 15)}</a>`;
export const out = (url, label = '查看来源') =>
  /^https:\/\/[^\s]+$/i.test(url || '')
    ? `<a class="out" href="${E(url)}" target="_blank" rel="noreferrer">${E(label)} ${I('external', 13)}</a>`
    : '';
export const saveCSV = (kind, text = '导出 CSV', params = '') =>
  `<a class="btn subtle" download href="/api/export/${kind}?${E(params)}">${I('download', 15)}${text}</a>`;
export const heading = (title, tools = '') => `<div class="panel-head"><h2>${title}</h2>${tools}</div>`;
export const metric = (name, value, subtitle = '') =>
  `<div class="metric"><span>${name}</span><strong>${value}</strong>${subtitle ? `<small>${subtitle}</small>` : ''}</div>`;
export const badge = (text, style = '') => `<span class="badge ${style}">${text}</span>`;
export const dot = (text, pale = false) => `<span class="point ${pale ? 'pale' : ''}">${text}</span>`;
export const chart = (key, title, style = '') =>
  `<div class="chart ${style}" data-chart="${key}" aria-label="${E(title)}" role="img"></div>`;
export const gap = (main, desc = '', extra = '') =>
  `<div class="gap"><strong>${E(main)}</strong><p>${E(desc)}</p>${extra}</div>`;
export const card = (title, body, tools = '', style = '') =>
  `<section class="card ${style}">${title ? heading(title, tools) : ''}${body}</section>`;
export const table = (heads, rows, foot = '', css = '') =>
  `<div class="scroll-table ${css}" tabindex="0"><table><thead><tr>${heads.map((h) => `<th scope="col">${h}</th>`).join('')}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((v, i) => (i === 0 ? `<th scope="row">${v ?? '—'}</th>` : `<td>${v ?? '—'}</td>`)).join('')}</tr>`).join('')}</tbody></table></div>${foot ? `<p class="caption">${foot}</p>` : ''}`;
export const rail = (value, cls = '') =>
  `<div class="rail ${cls}"><i style="width:${Math.min(100, Math.max(0, Number(value) || 0))}%"></i></div>`;
export const boxTitle = (title, subtitle, tools = '') =>
  `<div class="title-row"><div><h1>${title}</h1><p>${subtitle}</p></div><div class="toolbar">${tools}</div></div>`;
export function methods(file = 'indicators', name = '计算方法') {
  return btn(name, 'doc:' + file, 'info', 'text');
}
export const risks = { warn: '需核对', info: '数据覆盖', watch: '阈值提醒' };
export async function api(route, payload, options = {}) {
  const opts = { ...options };
  if (payload !== undefined)
    Object.assign(opts, {
      method: 'POST',
      headers: {
        'X-Prism': 'local',
        'Content-Type': typeof payload === 'string' ? 'text/plain; charset=utf-8' : 'application/json',
      },
      body: typeof payload === 'string' ? payload : JSON.stringify(payload),
    });
  const res = await fetch('/api/' + route, opts);
  const data = /json/i.test(res.headers.get('content-type') || '') ? await res.json() : await res.text();
  if (!res.ok)
    throw new Error(typeof data.detail === 'string' ? data.detail : '暂时无法读取，请检查本机服务或参数');
  return data;
}
export const fullRange = {
  21: '1 月',
  63: '3 月',
  126: '半年',
  252: '1 年',
  756: '3 年',
  1210: '5 年',
  0: '全部',
};
export const reduced = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
