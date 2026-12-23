// Public edition. All model results are produced by the versioned Python engine.
// Questions stay in the browser. Only allow local, precomputed public feed names.
const loaded = new Map();
async function head(){
  const res=await fetch('/feed/current.json',{cache:'no-store'});
  if(!res.ok) throw new Error('无法读取发布记录');
  const info=await res.json();
  if(!/^(seed|[0-9]{14}-[a-f0-9]{12})$/.test(info.id)) throw new Error('无效版本');
  return info;
}
let edition;
const current=()=>edition ||= head().catch(e=>{edition=null;throw e});
if(typeof document!=='undefined'){
  let last=Date.now();
  async function refresh(){
    if(document.hidden||Date.now()-last<60000||!edition) return;
    last=Date.now();
    try{
      if((await head()).id!==(await current()).id && !document.querySelector('dialog[open],textarea:focus') &&
        !document.querySelector('textarea')?.value) location.reload();
    }catch{/* Keep the current view while offline. */}
  }
  setInterval(refresh,300000);
  document.addEventListener('visibilitychange',refresh);
}
async function unpack(name) {
  const res = await fetch('/feed/' + (await current()).id + '/' + name + '.bin', {cache:'no-cache'});
  if (!res.ok) throw new Error('研究数据暂不可用，请稍后重新加载');
  let bytes = new Uint8Array(await res.arrayBuffer());
  if (bytes[0] === 31 && bytes[1] === 139) {
    if (!globalThis.DecompressionStream) throw new Error('请使用支持数据解压的新版浏览器');
    return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}
function load(name) {
  if (!/^[a-z0-9._-]+$/.test(name) || name.includes('..')) throw new Error('数据名称无效');
  if (!loaded.has(name)) {
    if (loaded.size >= 28) loaded.delete(loaded.keys().next().value);
    loaded.set(name,unpack(name).catch(e=>{loaded.delete(name);throw e}));
  }
  return loaded.get(name);
}
const fields = table => table.slice(1).map(vals=>Object.fromEntries(table[0].map((k,i)=>[k,vals[i]])));
async function backtest(p) {
  const {code, signal, split, threshold} = p;
  const d = await load(code+'-desk');
  if (!Object.hasOwn(d.counts,signal)) throw new Error('未知指标');
  const empty = !d.counts[signal];
  const [grid, chart, paths] = await Promise.all([load(code+'-grid-'+(empty?'empty':signal)), load(code+'-charts'),empty?null:load(code+'-paths')]);
  const base=grid[split+'-'+(empty?80:threshold)];
  if (!base) throw new Error('请选择支持的门槛和样本划分');
  const t={...base,signal,threshold:+threshold,rows:fields(base.rows),sensitivity:fields(base.sensitivity),events:[]};
  if(empty){
    if(signal==='view') t.warnings=['仅统计事先核验的可用发言。','尚无合格留痕，不能推断预测能力。'];
    return t;
  }
  const cut=chart.date.indexOf(t.split_date);
  for(const h of [5,20,60]){
    const next={};
    for(let i=0;i<grid.score.length-h-1;i++){
      const v=grid.score[i];
      if (v==null || (v < +threshold && v>100-threshold) || !paths[h][i]) continue;
      const group=v>=+threshold?'high':'low';
      const end=i+h+1;
      const period=i>=cut?'test':end<cut?'train':'purged';
      function chosen(k) {
        if((next[group+k]??0)>i) return false;
        next[group+k]=i+h;
        return true;
      }
      const [return_pct,drawdown_pct,volatility_pct]=paths[h][i];
      t.events.push({horizon:h,period,group,date:chart.date[i],entry_date:chart.date[i+1],exit_date:chart.date[end],
        score:v,return_pct,drawdown_pct,volatility_pct,nonoverlap:period!=='purged' && chosen(period),nonoverlap_all:chosen('all')});
    }
  }
  t.events.sort((a,b)=>b.date.localeCompare(a.date)||a.horizon-b.horizon);
  return t;
}
async function trace(code,date) {
  const [a,history,d] = await Promise.all([load(code+'-audit'),load(code+'-charts'),load(code+'-desk')]);
  if (date===d.asof) return d.aligned;
  const i=history.date.indexOf(date);
  if (i<0) throw new Error('选择有效交易日');
  const out={...Object.fromEntries(Object.entries(history).map(([k,x])=>[k,x[i]])),ranks:{},inputs:{},social:d.reports.filter(r=>r.date===date)};
  for(const [key,series] of Object.entries(a.ranks)) {
    if(!series[i]) continue;
    const [value,less,equal,n]=series[i];
    out.ranks[key]={value,less,equal,n};
  }
  for(const [key,series] of Object.entries(a.inputs)) {
    if(!series[i]) continue;
    const [ref,day,available]=series[i], [source,url,bond_url,seen]=a.refs[ref];
    out.inputs[key]={source,url,bond_url,seen,day,available,value:out[key],pe:out.pe,bond10:out.bond10};
  }
  return out;
}
function match(q) {
  if (/散户(?:交易)?狂热|狂热指数|小盘偏好/.test(q)) return 'frenzy';
  if (/股债|国债|风险溢价/.test(q))return 'yield_gap_rank';
  if (/大霄|观点指数|观点留痕/.test(q))return /留痕|实时|前瞻|当时已|实盘/.test(q)?'view':'review';
  if (/梭哈|all[- ]?in|满仓|全仓/.test(q))return !/梭哈|all[- ]?in/.test(q)?'full':/微博|小红书|抖音/.test(q)&&!/跨平台|多平台/.test(q)?'single':'allin';
  if (/小红书/.test(q)) return /新增作者|新作者|新增参与|首次参与/.test(q)?'xhs_authors':/暴增|激增|突增|暴涨|大增|剧增|猛增|单日增速|日环比/.test(q)?'xhs_jump':/讨论量|发帖量|帖子数|热度|大量|热议|多少人/.test(q)?'xhs_volume':'xhs';
  if (/市净|\bpb\b/.test(q))return 'pb_rank';
  if (/市盈|\bpe\b|估值|高估|低估/.test(q))return /情绪|散户|亢奋|宝妈|共振/.test(q)?'hot_and_rich':'pe_rank';
  return [[/微博/,'weibo'],[/抖音/,'douyin'],[/讨论量/,'xhs_volume'],[/收益率差/,'yield_gap_rank'],[/综合|温度/,'temperature'],[/宝妈|散户|跨平台/,'broad'],[/三项|三因子/,'price_core'],[/vix|海外/,'vix_rank'],[/恐惧|贪婪|恐贪|交易情绪/,'fear'],[/融资/,'margin_score'],[/市场宽度|涨跌家数/,'breadth_score'],[/动量/,'momentum_score'],[/波动/,'volatility_score'],[/交易活跃/,'activity_score'],[/换手/,'turnover_score'],[/成交量|相对量/,'volume_score'],[/哪[个些]|所有指标|各指标/,'all']].find(([r])=>r.test(q))?.[1];
}
async function ask({code,question,signal,horizon}) {
  const q=question.normalize('NFKC').toLowerCase();
  const key=match(q)||signal;
  const h=/60\s*(?:个)?(?:交易)?[日天]|六十|[一1]个?季度|[三3]个月/.test(q)?60:/20\s*(?:个)?(?:交易)?[日天]|二十|[一1]个月/.test(q)?20:/[五5]\s*(?:个)?(?:交易)?[日天]|[一1]周/.test(q)?5:horizon;
  const data=await load(code+'-ask-'+h);
  const more=/独立(?!作者)|增量|重复反映|预测力|预测能|共线|重合|额外信息/.test(q);
  const a=data[key+(more?'+':'')];
  if(!a) throw new Error('请选择一个研究指标');
  return {...a,evidence:a.proof};
}
export async function api(route,payload) {
  const [op,query]=route.split('?');
  const p=Object.fromEntries(new URLSearchParams(query)), code=p.code;
  if(op.startsWith('docs/') && /^docs\/[a-z-]+$/.test(op)){
    const r=await fetch('/'+op+'.md');
    if(!r.ok)throw new Error('文档不可用');
    return r.text();
  }
  if(op==='status')return {enabled:false,running:false,jobs:(await load('sources')).jobs};
  if(['meta','compare','sources'].includes(op))return load(op);
  if(op==='ask')return ask(payload);
  if(!Object.hasOwn((await load('meta')).config.indices,code))throw new Error('未知指数');
  if(op==='overview')return load(code+'-desk');
  if(op==='bottom')return load(code+'-bottom');
  if(op==='opinions'||op==='social')return load(code+'-'+op);
  if(op==='trace')return trace(code,p.date);
  if(op==='backtest')return backtest(p);
  if(op==='independent')return load(code+'-reg-'+p.horizon+'-'+p.split);
  if(op==='history'||op==='trends'){
    const chart=await load(code+'-charts');
    const keys=p.fields?p.fields.split(','):Object.keys(chart);
    const tail=arr=>arr.slice(-Number(p.length||0));
    const data=Object.fromEntries(['date',...keys].map(k=>[k,tail(chart[k])]));
    if(op==='history')return data;
    const codes=Object.keys((await load('meta')).config.indices);
    const curves=await Promise.all(codes.map(async k=>{
      const z=await load(k+'-curve');
      const map=new Map(z.date.map((date,i)=>[date,z.close[i]]));
      return data.date.map(day=>map.get(day)??null);
    }));
    const start=data.date.findIndex((_,i)=>curves.every(c=>c[i]>0));
    data.base=data.date[start]||null;
    data.relative=Object.fromEntries(codes.map((k,i)=>[k,curves[i].map((value,j)=>start<0||j<start||value==null?null:(value/curves[i][start]-1)*100)]));
    return data;
  }
  throw new Error('公开版仅提供研究查询');
}
function csvValue(v) {
  let x=v==null?'':typeof v==='object'?JSON.stringify(v):String(v);
  if(typeof v==='string' && /^[\s]*[=+@-]/.test(x))x="'"+x;
  return '"'+x.replaceAll('"','""')+'"';
}
export async function download(kind,query) {
  const p=Object.fromEntries(new URLSearchParams(query));
  let rows;
  if(kind==='history'){
    const h=await load(p.code+'-charts');
    const fields=['date','fear','price_core','pe_rank','pb_rank','yield_gap_rank','broad','temperature',
      'frenzy','frenzy_margin','frenzy_share','frenzy_spread','frenzy_margin_rank','frenzy_share_rank','frenzy_spread_rank'].filter(k=>h[k]);
    rows=h.date.map((d,i)=>Object.fromEntries(fields.map(k=>[k,h[k][i]])));
  }else if(kind==='bottom'||kind==='grid'){
    const report=await api('bottom?'+query);
    const study=kind==='grid'?report.grid:report;
    rows=study.rows.filter(r=>r.period===p.period&&r.horizon===+p.horizon)
      .flatMap(r=>r.events.map(e=>({strategy:r.strategy,...(kind==='grid'?{low:r.low,cap:r.cap}:{}),...e})));
  }else if(kind==='social'||kind==='opinions')rows=(await api(kind+'?'+query)).items;
  else if(kind==='independent')rows=await api('independent?'+query);
  else if(['events','rows','sensitivity'].includes(kind))rows=(await backtest(p))[kind];
  else throw new Error('此项不提供批量下载');
  if(!rows?.length)throw new Error('没有可导出的合格记录');
  const all=rows.map(r=>({...p,...r}));
  const keys=[...new Set(all.flatMap(r=>Object.keys(r)))];
  const csv=[keys,...all.map(r=>keys.map(k=>r[k]))].map(r=>r.map(csvValue).join(',')).join('\r\n');
  const a=document.createElement('a');
  a.download='Facet-'+p.code+'-'+kind+'.csv';
  a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
}
