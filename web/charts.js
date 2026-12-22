import { E, num, pct, gap, reduced } from './ui.js';

const font = '"Facet Inter","Microsoft YaHei","PingFang SC",sans-serif';
const colors = ['#f2f2f3', '#aeabe0', '#93c6b8', '#e1b98b', '#8d9cba', '#b8b7be'];
const instances = [];
let loading;
export const loadCharts = () =>
  (loading ??= new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = '/vendor/echarts.min.js';
    s.onload = resolve;
    s.onerror = reject;
    document.head.append(s);
  }));
export function clearCharts() {
  while (instances.length) instances.pop().dispose();
}
const tt = {
  trigger: 'axis',
  appendToBody: true,
  confine: true,
  backgroundColor: 'rgba(27,28,31,.98)',
  borderColor: '#4c4d53',
  borderWidth: 1,
  padding: [11, 14],
  textStyle: { fontFamily: font, color: '#eeeef2', fontSize: 12 },
  transitionDuration: 0,
  extraCssText: 'border-radius:10px;box-shadow:0 10px 35px #0005',
  axisPointer: { type: 'line', lineStyle: { color: '#a6a8b6', width: 1, type: 'dashed' } },
};

function trend(el, spec) {
  const {
    dates,
    series,
    compact = false,
    dual = false,
    percent = false,
    bounds,
    highlights,
    zoom = false,
  } = spec;
  if (!dates?.length || !series.some((s) => s.data?.some(Number.isFinite))) return null;
  const small = el.offsetWidth < 510;
  const textColor = '#aaaab3';
  const axis = (sec = false) => ({
    type: 'value',
    show: !compact,
    scale: true,
    splitNumber: 4,
    ...(bounds && !sec ? { min: bounds[0], max: bounds[1] } : {}),
    ...(sec && spec.rankAxis ? { min: 0, max: 100, interval: 20 } : {}),
    axisLabel: {
      color: textColor,
      fontSize: 11.5,
      fontFamily: font,
      formatter: (v) => (!sec && percent ? v + '%' : Math.abs(v) > 9999 ? num(v / 1e4, 1) + '万' : v),
    },
    splitLine: { show: !sec, lineStyle: { color: '#ffffff12', type: 'dashed' } },
    axisLine: { show: false },
    axisTick: { show: false },
  });
  return {
    tooltip: {
      ...tt,
      formatter: (arr) => {
        let tip = `<div style="margin-bottom:5px;color:#b4b5be">${E(arr[0]?.axisValue || '')}</div>`;
        arr.forEach((a) => {
          const s = series[a.seriesIndex] || {};
          tip += `<div style="display:flex;gap:12px;align-items:center"><span style="flex:1">${a.marker || ''}${E(a.seriesName)}</span><b>${num(a.value, s.precision ?? 2, s.unit || '')}</b></div>`;
        });
        return tip;
      },
    },
    legend: {
      show: !compact,
      top: 0,
      left: 0,
      itemWidth: 14,
      itemHeight: 6,
      textStyle: { color: '#c6c6cd', fontFamily: font, fontSize: 12 },
      itemGap: small ? 10 : 20,
      icon: 'roundRect',
      type: 'scroll',
      pageTextStyle: { color: '#aaa' },
    },
    grid: compact
      ? { left: 0, right: 1, top: 10, bottom: 0 }
      : { left: 5, right: 9, top: 44, bottom: zoom ? 43 : 8, containLabel: true },
    xAxis: {
      type: 'category',
      data: dates,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        show: !compact,
        color: textColor,
        fontFamily: font,
        hideOverlap: true,
        fontSize: 11,
        showMinLabel: true,
        showMaxLabel: true,
        interval: Math.max(0, Math.floor(dates.length / (small ? 3 : 7)) - 1),
        formatter: (s) => (spec.monthly || dates.length >= 205 ? s.slice(0, 7) : s.slice(5)),
      },
      boundaryGap: false,
    },
    yAxis: dual ? [axis(), axis(true)] : axis(),
    dataZoom: zoom
      ? [
          {
            type: 'slider',
            height: 21,
            bottom: 2,
            borderColor: 'transparent',
            textStyle: { color: '#cacacf' },
            showDetail: false,
            moveHandleSize: 0,
            backgroundColor: '#ffffff06',
            brushSelect: false,
            handleSize: '94%',
            handleStyle: { color: '#989aa4', borderColor: '#ccc' },
            fillerColor: '#ffffff12',
            dataBackground: {
              lineStyle: { color: '#888896' },
              areaStyle: { color: '#454550' },
            },
            selectedDataBackground: {
              lineStyle: { color: '#adadb6' },
              areaStyle: { color: '#92929e' },
            },
          },
        ]
      : [],
    series: series.map((s, i) => {
      const color = s.color || colors[i % colors.length];
      return {
        type: s.type || 'line',
        name: s.name,
        data: s.data,
        showSymbol: s.type === 'scatter' || !!s.dots,
        connectNulls: false,
        symbol: 'circle',
        symbolSize: s.type === 'scatter' ? 7 : 4,
        barMaxWidth: 10,
        smooth: false,
        yAxisIndex: dual && s.secondary ? 1 : 0,
        sampling: s.type || s.dots || s.data?.some((v) => v == null) ? 'none' : 'lttb',
        itemStyle: { color, borderRadius: [2, 2, 0, 0] },
        emphasis: { focus: 'series', scale: 1.5 },
        lineStyle: { color, width: compact ? 1.6 : 1.65, type: s.dash ? 'dashed' : 'solid' },
        areaStyle:
          s.fill || compact
            ? {
                color: new window.echarts.graphic.LinearGradient(0, 0, 0, 1, [
                  { offset: 0, color: compact ? 'rgba(238,239,249,.29)' : 'rgba(212,215,230,.17)' },
                  { offset: 1, color: 'rgba(195,195,210,0)' },
                ]),
              }
            : undefined,
        markLine: s.guides
          ? {
              silent: true,
              animation: false,
              symbol: 'none',
              label: { show: false },
              lineStyle: { color: '#ffffff48', type: 'dotted' },
              data: s.guides.map((v) => ({ yAxis: v })),
            }
          : undefined,
        markArea:
          i === 0 && highlights
            ? {
                silent: true,
                label: { show: false },
                itemStyle: { color: '#e398751c' },
                data: highlights.map((i) => [{ xAxis: i[0] }, { xAxis: i[1] }]),
              }
            : undefined,
      };
    }),
  };
}
function radar(el, spec) {
  const valid = spec.parts.filter((p) => Number.isFinite(p.score));
  if (valid.length < 3) return null;
  const title = {
    momentum: '动量',
    volatility: '低波动',
    activity: '活跃度',
    breadth: '宽度',
    margin: '融资',
  };
  return {
    tooltip: {
      ...tt,
      trigger: 'item',
      formatter: () => valid.map((p) => `${title[p.id]}　${num(p.score, 1)}`).join('<br>'),
    },
    radar: {
      shape: 'polygon',
      center: ['50%', '52%'],
      radius: Math.max(28, Math.min(el.offsetWidth * 0.5 - 45, el.offsetHeight * 0.5 - 25)),
      splitNumber: 4,
      axisNameGap: 7,
      axisName: { color: '#c4c4cc', fontSize: 12, fontFamily: font },
      indicator: valid.map((p) => ({ name: title[p.id], max: 100, min: 0 })),
      axisLine: { lineStyle: { color: '#ffffff22' } },
      splitArea: { show: true, areaStyle: { color: ['#ffffff04', '#ffffff06', '#ffffff0a', '#ffffff02'] } },
      splitLine: { lineStyle: { color: '#ffffff33', width: 0.85 } },
    },
    series: [
      {
        type: 'radar',
        data: [{ value: valid.map((p) => p.score), name: '分位得分' }],
        symbol: 'circle',
        symbolSize: 4,
        lineStyle: { color: '#eeeef2', width: 1.35 },
        itemStyle: { color: '#fff' },
        areaStyle: { color: 'rgba(225,225,230,.33)' },
      },
    ],
  };
}
let resizer;
export async function draw(specs, showTrace) {
  await loadCharts();
  clearCharts();
  for (const el of document.querySelectorAll('#main .chart')) {
    const cfg = specs[el.dataset.chart];
    if (!cfg || !el.isConnected || !el.clientWidth) continue;
    const opt = cfg.type === 'radar' ? radar(el, cfg) : trend(el, cfg);
    if (!opt) {
      el.innerHTML = gap(cfg.empty || '这段时间没有可比较的数据', '缺失日期不补零。');
      continue;
    }
    const chart = window.echarts.init(el, null, {
      renderer: 'canvas',
      devicePixelRatio: Math.min(2, window.devicePixelRatio || 1),
    });
    chart.setOption({ animation: false, color: colors, textStyle: { fontFamily: font }, ...opt });
    if (cfg.inspect) {
      chart.getZr().on('click', (p) => {
        const a = [p.offsetX, p.offsetY];
        if (chart.containPixel('grid', a)) {
          const date = cfg.dates[chart.convertFromPixel({ xAxisIndex: 0 }, a[0])];
          if (date) showTrace(date);
        }
      });
    }
    instances.push(chart);
  }
}
window.addEventListener('resize', () => {
  clearTimeout(resizer);
  resizer = setTimeout(() => instances.forEach((c) => !c.isDisposed() && c.resize()), 110);
});
