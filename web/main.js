import {
  api,
  E,
  I,
  paths,
  num,
  pct,
  signed,
  labelScore,
  iconBtn,
  btn,
  methods,
  select,
  link,
  gap,
  card,
  brief,
  saveCSV,
  reduced,
} from './ui.js';
import { overview, valuations, fear } from './markets.js';
import { frenzy } from './frenzy.js';
import { bottom } from './bottom.js';
import { views, social, retailTable } from './people.js';
import { study, researchAI, promptAt } from './study.js';
import { sourcePage, docTitles, alertList, traceMarkup, renderDoc, importMarkup } from './sources.js';
import { createHero } from './hero.js';
import { draw, clearCharts, loadCharts } from './charts.js';

const $ = (id) => document.getElementById(id);
const host = $('hero'),
  desk = $('desk'),
  main = $('main'),
  drawer = $('drawer');
const screens = {
  overview,
  valuation: valuations,
  views,
  social,
  fear,
  frenzy,
  bottom,
  backtest: study,
  ai: researchAI,
  sources: sourcePage,
};
const s = {
  page: 'home',
  meta: null,
  d: null,
  status: {},
  compactRange: '63',
  column: 'pe',
  platform: 'xhs',
  plot: 'pulse',
  trendRange: '252',
  frenzyRange: 'year',
  bottomHorizon: '20',
  bottomMode: 'grid',
  bottomPair: '15-30',
  bottomPeriod: 'test',
  bottomStrategy: 'combo',
  frenzyPlot: 'score',
  frenzyTarget: 'returns',
  frenzyHorizon: '20',
  viewFilter: 'all',
  viewLimit: 15,
  valuationField: 'pe',
  range: '252',
  event: '0',
  signal: 'fear',
  threshold: '80',
  split: '0.7',
  vintage: 'history',
  horizon: '20',
  period: 'test',
  remote: false,
  draft: '',
  question: '',
  answer: null,
  asking: false,
};
let hero,
  epoch = 0,
  toastTimer,
  pollTimer,
  updated,
  progresskey,
  dialogSerial = 0;
const navNames = {
  overview: '总览',
  social: '社交情绪',
  views: '李大霄',
  valuation: '估值',
  fear: '恐惧与贪婪',
  frenzy: '散户狂热',
  bottom: '抄底策略',
  backtest: '回测',
  sources: '数据源',
};
const today = () => s.d?.asof || '等待行情';
function heroValues() {
  const d = s.d,
    l = d.latest,
    p = d.metrics.pe,
    x = d.social.xhs,
    n = d.opinion_summary.eligible;
  return [
    {
      key: 'overview',
      label: '市场温度',
      value: num(l.temperature, 1),
      price: num(l.close),
      change: signed(l.change),
      asof: today(),
      benchmark: d.name,
      caption: l.temperature != null
        ? labelScore(l.temperature)
        : Number.isFinite(l.frenzy)
          ? '散户狂热 ' + num(l.frenzy, 1) + ' · 综合待样本'
          : '综合分暂缺，等待样本',
    },
    {
      key: 'social',
      label: '小红书指数',
      value: !x ? '待授权' : l.xhs == null ? '积累中' : num(l.xhs, 1),
      caption: !x ? '未接入笔记样本' : l.xhs == null ? '等待有效历史' : '社交情绪 · ' + labelScore(l.xhs),
    },
    { key: 'views', label: '李大霄观点', value: n ? n + ' 条' : '待核实', caption: '可评观点 · 历史样本' },
    { key: 'valuation', label: d.name + ' 估值', value: num(p.value, 2, '×'), caption: '滚动市盈率' },
    {
      key: 'fear',
      label: '恐惧与贪婪',
      value: num(l.fear, 1),
      caption: '交易情绪 · ' + labelScore(l.fear),
    },
  ];
}
function notice(message) {
  $('notice').hidden = false;
  $('notice').textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('notice').hidden = true), 4800);
}
function header() {
  const active = (k) => (s.page === k ? 'aria-current="page"' : '');
  $('nav').innerHTML =
    `<a href="#home" class="brand" aria-label="返回玻璃主页"><img src="/mark.svg" alt="" width="24" height="24"><b>Facet</b></a>
   <nav aria-label="模块">${Object.entries(navNames)
     .map(([k, v]) => `<a ${active(k)} href="#${k}">${v}</a>`)
     .join('')}</nav>
   <div class="nav-tools">${select('code', s.meta.config.indices, s.code)}
     <span class="bell ${s.d?.alerts.some((a) => a.severity !== 'info') ? 'flag' : ''}">${iconBtn('观察提醒', 'alerts', 'bell')}</span>
     ${iconBtn('刷新数据', 'update', 'refresh', s.status.running ? 'disabled' : '')}
     <a href="#ai" ${active('ai')} class="ai-link">${I('spark', 15)}<span>AI 解读</span></a>
   </div><div class="live-status" hidden></div>`;
  $('foot').innerHTML =
    `<span>棱镜　/　A 股研究　·　仅供研究参考</span><div class="inline">${methods('indicators', '方法手册')}${saveCSV('history', '指标历史', 'code=' + s.code)}<a href="#home">玻璃主页 ${I('external', 14)}</a></div>`;
  showStatus();
  const nav = $('nav').querySelector('nav'),
    selected = nav.querySelector('[aria-current]');
  if (selected && nav.scrollWidth > nav.clientWidth)
    nav.scrollLeft = Math.max(
      0,
      selected.offsetLeft - nav.offsetLeft - nav.clientWidth / 2 + selected.clientWidth / 2,
    );
}
function showStatus() {
  const z = s.status;
  const line = $('nav').querySelector('.live-status');
  const label = `更新 ${z.done || 0} / ${z.total || '…'}　${z.step || '正在准备'}`;
  if (line) {
    line.hidden = !z.running;
    line.textContent = label;
  }
  for (const el of document.querySelectorAll('[data-action=update],[data-action=full]'))
    el.disabled = !!z.running;
  if (z.running && $('job-live')) $('job-live').textContent = label;
}
const where = () => (Object.hasOwn(screens, location.hash.slice(1)) ? location.hash.slice(1) : 'home');
function go(page) {
  if (drawer.open) drawer.close();
  if (where() === page) render({ reset: true });
  else location.hash = page;
}
function readData(page, code) {
  const req = {},
    q = '?code=' + code;
  if (page === 'sources') {
    req.providers = api('sources');
    req.status = api('status');
  } else if (!s.d?.asof) return {};
  else if (page === 'overview' || page === 'valuation' || page === 'fear') {
    const fields =
      page === 'overview'
        ? 'close'
        : page === 'valuation'
          ? 'close,pe,pb,pe_rank,pb_rank,yield_gap,yield_gap_rank,bond10'
          : 'close,fear,price_core,vix,turnover,breadth';
    const length = page === 'overview' ? s.compactRange : s.range;
    req.history = api('history' + q + '&length=' + length + '&fields=' + fields);
    if (page !== 'fear') req.compare = api('compare');
    if (page === 'overview') req.trends = api('trends' + q + '&length=' + s.trendRange);
  } else if (page === 'bottom') {
    req.bottom = api('bottom' + q);
  } else if (page === 'frenzy') {
    req.frenzyTrend = s.d.frenzy
      ? api('history' + q + '&fields=frenzy,frenzy_margin_rank,frenzy_share_rank,frenzy_spread_rank&length=0')
          .catch(() => null)
      : null;
  } else if (page === 'social') req.social = api('social' + q);
  else if (page === 'views') req.opinions = api('opinions' + q);
  else if (page === 'backtest') {
    const basis = `&split=${s.split}&vintage=${s.vintage}`;
    req.backtest = api('backtest' + q + `&signal=${s.signal}&threshold=${s.threshold}` + basis);
    const identity = `${code}·${s.horizon}·${s.d.cutoff}·${basis}`;
    if (s.lastIndependent !== identity) {
      req.independent = api('independent' + q + '&horizon=' + s.horizon + basis);
      req.lastIndependent = identity;
    }
  } else if (page === 'ai') req.meta = api('meta');
  return req;
}
async function render({ reset = false, reload = false, local = false, focus = null, reveal = null } = {}) {
  const version = ++epoch,
    page = where(),
    code = s.code;
  const changed = page !== s.page;
  s.page = page;
  if (changed || reset) {
    scrollTo(0, 0);
    if (drawer.open) drawer.close();
  }
  if (!s.meta) return;
  const isHome = page === 'home';
  if (!isHome) {
    hero?.hide();
    host.hidden = true;
    desk.hidden = false;
    header();
    if (changed) {
      clearCharts();
      main.innerHTML = '<div class="loading-panel">读取本机数据…</div>';
    }
    main.setAttribute('aria-busy', 'true');
  }
  document.title = isHome ? '棱镜 · A 股市场温度' : (paths[page] || navNames[page]) + ' · 棱镜';
  try {
    if (!s.d || code !== s.d.code || reload) {
      const d = await api('overview?code=' + code);
      if (epoch !== version) return;
      s.d = d;
      if (hero) hero.update(heroValues());
    }
    if (isHome) {
      clearCharts();
      main.replaceChildren();
      desk.hidden = true;
      host.hidden = false;
      if (!hero) hero = createHero(host, heroValues(), go);
      else hero.show();
      $('loading').hidden = true;
      return;
    }
    $('loading').hidden = true;
    if (!local || changed || reload) {
      const req = readData(page, code);
      const data = await Promise.all(Object.values(req));
      if (epoch !== version) return;
      Object.keys(req).forEach((k, i) => (s[k] = data[i]));
    }
    const specs = {};
    const ready = s.d.asof || page === 'sources';
    const html = ready
      ? screens[page](s, specs)
      : card(
          '',
          gap(
            '正在准备基准行情',
            s.status.running
              ? '公开数据分批入库，更新进度见上方。'
              : '请先获取数据，或在数据源页面核对最近任务。',
            link('sources', '查看来源') + btn('立即更新', 'update', 'refresh'),
          ),
        );
    clearCharts();
    header();
    main.className = 'page-' + page;
    main.innerHTML = html;
    main.removeAttribute('aria-busy');
    if (changed) main.focus({ preventScroll: true });
    if (focus) {
      const el = [...document.querySelectorAll('[data-set]')].find(
        (e) => e.dataset.set === focus && (!e.dataset.value || e.dataset.value === String(s[focus])),
      );
      el?.focus({ preventScroll: true });
    }
    if (reveal)
      main
        .querySelector(reveal)
        ?.scrollIntoView({ block: 'center', behavior: reduced() ? 'instant' : 'smooth' });
    if (Object.keys(specs).length) {
      await loadCharts();
      if (epoch === version) await draw(specs, showTrace);
    }
  } catch (e) {
    if (version !== epoch) return;
    clearCharts();
    host.hidden = true;
    desk.hidden = false;
    $('loading').hidden = true;
    main.removeAttribute('aria-busy');
    main.innerHTML = card(
      '',
      gap('未能显示本页', e.message, btn('重试', 'retry', 'refresh') + link('sources', '查看数据源')),
    );
    console.error(e);
  }
}
function modal(title, html) {
  const id = ++dialogSerial;
  drawer.innerHTML = `<header><h2>${E(title)}</h2>${iconBtn('关闭', 'close', 'close')}</header><section class="drawer-body">${html}</section>`;
  if (!drawer.open) drawer.showModal();
  drawer.scrollTop = 0;
  return id;
}
async function loadModal(title, route, format, payload) {
  const id = modal(title, '<p>读取中…</p>');
  try {
    const q = await api(route, payload);
    if (drawer.open && id === dialogSerial) modal(title, format(q));
  } catch (e) {
    if (drawer.open && id === dialogSerial) modal(title, `<p>${E(e.message)}</p>`);
  }
}
function showTrace(date) {
  return loadModal(
    '每日溯源　' + date,
    'trace?code=' +
      s.code +
      '&date=' +
      date +
      '&vintage=' +
      (s.page === 'backtest' ? s.vintage : 'history'),
    (p) => traceMarkup(s, p),
  );
}
async function poll() {
  clearTimeout(pollTimer);
  try {
    const z = await api('status');
    const key = z.jobs.find((x) => x.finished)?.id;
    const finished = (updated !== undefined && key !== updated) || (s.status.running && !z.running);
    const progress = z.running && s.d && !s.d.asof && z.done !== progresskey;
    updated = key;
    progresskey = z.done;
    s.status = z;
    showStatus();
    if (finished && !z.running) {
      notice('采集结束，新增或修订 ' + (z.jobs[0]?.inserted || 0) + ' 条记录');
      await render({ reload: true });
    } else if (progress) await render({ reload: true });
  } catch {
    if (s.status?.running) notice('与本机采集服务的连接暂时中断');
  }
  pollTimer = setTimeout(poll, s.status?.running ? 2400 : 45000);
}
async function setting(key, value) {
  if (value === s[key]) return;
  s[key] = value;
  if (key === 'code') {
    s.event = '0';
    s.answer = null;
  }
  if (key === 'viewFilter') s.viewLimit = 15;
  if (key === 'vintage' && value === 'recorded' && s.signal === 'review') s.signal = 'view';
  if (key === 'signal' && value === 'review') s.vintage = 'history';
  const local =
    ['bottomHorizon', 'bottomPeriod', 'bottomStrategy', 'bottomMode', 'bottomPair'].includes(key) ||
    ['frenzyRange', 'frenzyPlot', 'frenzyTarget', 'frenzyHorizon'].includes(key) ||
    ['period', 'column', 'plot', 'event', 'platform', 'viewFilter', 'valuationField'].includes(key) ||
    (s.page === 'ai' && key !== 'code');
  await render({ local, focus: key });
}
async function action(value) {
  const [item, x] = value.split(':');
  if (item === 'close') drawer.close();
  else if (item === 'retry') await render({ reload: true });
  else if (item === 'sources') go('sources');
  else if (item === 'alerts') modal('观察提醒', alertList(s));
  else if (item === 'doc') await loadModal(docTitles[x] || '研究手册', 'docs/' + x, renderDoc);
  else if (item === 'trace') await showTrace(x);
  else if (item === 'retail') await loadModal('沪市个人 A 股新开户', 'retail', retailTable, {});
  else if (item === 'job')
    modal(
      '采集提示',
      s.providers.jobs
        .find((j) => j.id === +x)
        .warnings.map((w) => '<p>' + E(w) + '</p>')
        .join(''),
    );
  else if (item === 'import') modal('导入授权数据', importMarkup(x));
  else if (item === 'benchmark') {
    await setting('code', x);
    scrollTo({ top: 0, behavior: reduced() ? 'instant' : 'smooth' });
  } else if (item === 'event') {
    s.event = x;
    await render({ local: true, reveal: 'select[data-set="event"]' });
  } else if (item === 'more') {
    s.viewLimit += 15;
    await render({ local: true });
  } else if (item === 'v2ex') {
    await setting('platform', 'v2ex');
    scrollTo({ top: 0, behavior: reduced() ? 'instant' : 'smooth' });
  } else if (item === 'test') {
    s.signal = x;
    s.period = 'test';
    if (s.page === 'frenzy' && x === 'frenzy') {
      s.horizon = s.frenzyHorizon;
      s.vintage = 'history';
      s.threshold = '80';
      s.split = '0.7';
    }
    if (s.page === 'social') s.horizon = '20';
    if (x === 'review' || s.page === 'ai') s.vintage = 'history';
    if (s.page === 'ai' && s.answer) {
      s.horizon = String(s.answer.horizon);
      s.threshold = String(s.meta.config.alert_level);
      s.split = String(s.meta.config.split);
    }
    go('backtest');
  } else if (item === 'prompt') {
    s.draft = promptAt(+x);
    const el = $('ask-form').elements.question;
    el.value = s.draft;
    el.focus();
  } else if (item === 'update' || item === 'full') {
    if (item === 'full') {
      modal(
        '补取全部历史',
        `<p>将重新请求公开历史数据，可能需要数分钟。系统保留已有记录和修订时间，不覆盖首版。中证月报只补缺失月份。</p>${btn('开始补取', 'repair', 'refresh', 'bright')}`,
      );
      return;
    }
    await refresh(false);
  } else if (item === 'repair') {
    drawer.close();
    await refresh(true);
  }
}
async function refresh(full) {
  await api('update?full=' + full, {});
  notice('已开始更新，仍可浏览已存数据');
  await poll();
}
async function ask() {
  if (s.asking || s.draft.trim().length < 2) return;
  const code = s.code;
  s.asking = true;
  s.question = s.draft.trim();
  s.answer = null;
  const payload = { question: s.question, signal: s.signal, horizon: +s.horizon, code, remote: s.remote };
  await render({ local: true, reveal: '#answer' });
  try {
    const result = await api('ask', payload);
    if (code === s.code) {
      s.answer = result;
      s.draft = '';
      s.horizon = String(result.horizon);
    }
  } catch (e) {
    notice(e.message);
  } finally {
    s.asking = false;
    if (s.page === 'ai') await render({ local: true, reveal: '#answer' });
  }
}
async function upload(form) {
  const file = form.elements.file.files[0],
    msg = form.querySelector('[role=status]'),
    button = form.querySelector('button[type=submit]');
  try {
    button.disabled = true;
    if (!file || file.size > 12 * 1024 * 1024) throw new Error('请选择不超过 12 MB 的 CSV 文件。');
    const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer());
    msg.textContent = '正在校验…';
    const result = await api('import/' + form.dataset.kind, text);
    if (drawer.contains(form)) drawer.close();
    notice('已校验 ' + result.n + ' 条，新增 ' + result.inserted + ' 条');
    s.lastIndependent = null;
    await render({ reload: true });
  } catch (e) {
    msg.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}
document.addEventListener('click', (e) => {
  const target = e.target.closest('button,a');
  if (e.target === drawer && e.clientX < drawer.getBoundingClientRect().left) {
    drawer.close();
    return;
  }
  if (!target || target.disabled) return;
  if (target.matches('.skip')) {
    e.preventDefault();
    main.focus();
    return;
  }
  if (target.matches('a[href^="#"]') && drawer.open) drawer.close();
  if (target.dataset.action) action(target.dataset.action).catch((e) => notice(e.message));
  if (target.dataset.set) setting(target.dataset.set, target.dataset.value);
});
document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.matches('select[data-set]')) setting(t.dataset.set, t.value);
  if (t.matches('input[name=aiMode]')) {
    s.remote = t.value === 'remote';
    render({ local: true });
  }
});
document.addEventListener('input', (e) => {
  if (e.target.matches('#ask-form textarea')) s.draft = e.target.value;
});
document.addEventListener('submit', (e) => {
  e.preventDefault();
  if (e.target.id === 'ask-form') ask();
  if (e.target.id === 'import-form') upload(e.target);
});
window.addEventListener('hashchange', () => render({ reset: true }));
window.addEventListener('pageshow', (e) => {
  if (e.persisted) render({ reload: true });
});
async function start() {
  try {
    [s.meta, s.status] = await Promise.all([api('meta'), api('status')]);
    s.code = s.meta.config.benchmark;
    s.threshold = String(s.meta.config.alert_level);
    s.split = String(s.meta.config.split);
    updated = s.status.jobs.find((x) => x.finished)?.id;
    await render({ reset: true });
    poll();
  } catch (e) {
    $('loading').innerHTML = `<p>本机服务暂未连接</p><button class="btn subtle">重新连接</button>`;
    $('loading').querySelector('button').onclick = start;
  }
}
start();
