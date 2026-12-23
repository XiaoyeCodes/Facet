import fs from "node:fs";
import assert from "node:assert/strict";
import {gunzipSync} from 'node:zlib';
import {resolve} from 'node:path';
const directory = resolve(process.argv[2] || 'public/feed');
const feed = name => JSON.parse(gunzipSync(fs.readFileSync(resolve(directory,name+'.bin'))));
const list=fs.readdirSync(process.argv[2]?directory:'public',{recursive:true,withFileTypes:true}).filter(x=>x.isFile());
for(const item of list){
  const file=resolve(item.parentPath,item.name);
  assert(!/\.env|sqlite|database|\.key$|\.salt$|\.log$|\.csv$|\.py$/i.test(item.name),file);
  const raw=fs.readFileSync(file);
  const buf=file.endsWith('.bin')?gunzipSync(raw):raw;
  assert(!/(?:sk-[a-zA-Z0-9_-]{18,}|ghp_[a-zA-Z0-9]{24,}|github_pat_|-----BEGIN [\w ]*PRIVATE KEY-----|[A-Z]:[\\/]+Users[\\/]+happy|127\.0\.0\.1:8786)/i.test(buf.toString()),file);
  if(file.endsWith('.bin')){
    const text=buf.toString();
    assert(!/\"(author|pid|author_hash|body|token|evidence|key_secret)\":|v2ex\.com\/t\/[0-9]+#reply|[a-f0-9]{64}/i.test(text),file);
    JSON.parse(text)
  }
}
const m=feed('meta');
assert(!m.ai.configured && !m.config.update_enabled);
globalThis.fetch=async path=>{
  if(path==='/feed/current.json') return Response.json({id:'seed'});
  assert.match(path,/^\/feed\/seed\/[a-z0-9._-]+\.bin$/);
  return new Response(fs.readFileSync(resolve(directory,path.split('/').pop())));
};
const {api}=await import('../public/cloud.js');
let combos=0, qa=0, strategies=0, gridRows=0;
const average = xs => xs.reduce((s,x)=>s+x,0)/xs.length;
const closeEnough = (x,y) => {
  if(y===null) assert.equal(x,null);
  else assert(Number.isFinite(x) && Math.abs(x-y)<1e-7);
};
for (const code of Object.keys(m.config.indices)){
  let d=feed(code+'-desk');
  assert(d.asof && d.gaps.length===0);
  const study=await api('bottom?code='+code);
  assert.equal(study.asof,d.asof);
  assert.equal(study.split_date,'2023-06-28');
  const dates=feed(code+'-charts').date, paths=feed(code+'-paths');
  const positions=new Map(dates.map((day,i)=>[day,i]));
  assert.equal(study.rows.length,54);
  const grid=study.grid;
  assert.equal(grid.rows.length,81);
  assert.equal(grid.latest.length,9);
  assert.equal(grid.recovery,20);
  const pairs=[10,15,20].flatMap(low=>[20,30,40].map(cap=>low+'-'+cap));
  assert.deepEqual(grid.latest.map(x=>x.pair),pairs);
  for (const strategy of ['ice','turn','value','panic','deep','combo',...pairs]){
    for(const period of ['all','train','test'])for(const h of [5,20,60]){
      const isGrid=pairs.includes(strategy);
      const subset=x=>x.period===period && x.horizon===h;
      const r=isGrid?grid.rows.find(x=>x.pair===strategy && subset(x)):
        study.rows.find(x=>x.strategy===strategy && subset(x));
      assert(r && r.n===r.events.length && r.raw_n>=r.n);
      if(isGrid){
        assert.equal(r.low+'-'+r.cap,strategy);
        const original=study.rows.find(x=>x.strategy==='combo' && subset(x));
        if(strategy==='10-20'){
          for(const key of Object.keys(original))assert.deepEqual(r[key],original[key]);
        }
        const base=new Set(original.events.map(e=>e.date));
        const added=r.events.filter(e=>!base.has(e.date));
        assert.equal(r.added_n,added.length);
        assert.equal(r.dropped_n,base.size+added.length-r.n);
        closeEnough(r.added_mean,added.length?average(added.map(e=>e.return_pct)):null);
        const ret=r.events.map(e=>e.return_pct).sort((a,b)=>a-b);
        assert.equal(r.wins,ret.filter(x=>x>0).length);
        closeEnough(r.win_rate,r.n?100*r.wins/r.n:null);
        closeEnough(r.ex_best,r.n>1?average(ret.slice(0,-1)):null);
        closeEnough(r.median_return,r.n?(ret[(r.n-1)>>1]+ret[r.n>>1])/2:null);
        assert.equal(r.years,new Set(r.events.map(e=>e.date.slice(0,4))).size);
      }
      let next=0;
      for(const e of r.events){
        const i=positions.get(e.date);
        if(isGrid)assert(positions.get(e.ice_date)<i && e.frenzy>20 &&
          Number.isFinite(e.pe_rank) && e.pe_rank<r.cap);
        assert(i>=next && paths[h][i]);
        next=i+h;
        assert.equal(e.entry_date,dates[i+1]);
        assert.equal(e.exit_date,dates[i+h+1]);
        if(period==='test')assert(e.date>=study.split_date);
        if(period==='train')assert(e.exit_date<study.split_date);
        assert(Math.abs(e.return_pct-paths[h][i][0])<1e-7);
        assert(Math.abs(e.drawdown_pct-paths[h][i][1])<1e-7);
      }
      for(const [field,key] of [['mean_return','return_pct'],['mean_drawdown','drawdown_pct']]){
        if(r.n)assert(Math.abs(r.events.reduce((a,b)=>a+b[key],0)/r.n-r[field])<1e-7);
        else assert.equal(r[field],null);
      }
      if(isGrid)gridRows++;else strategies++;
    }
  }
  const trend=await api('trends?code='+code+'&length=252');
  assert.equal(trend.date.at(-1),d.asof);
  assert.equal(trend.close.at(-1),d.latest.close);
  const trace=await api('trace?code='+code+'&date='+trend.date[0]);
  assert.equal(trace.inputs.close.value,trend.close[0]);
  for(const h of [5,20,60]) {
    for (const question of ['李大霄','小红书讨论量暴增','估值和情绪共振','梭哈','哪些指标有独立预测能力',...(m.signals.frenzy?['散户狂热指数']:[])]){
      let a=await api('ask',{code,horizon:h,question,signal:'fear'});
      assert(a.local && a.evidence);
      if (question==='散户狂热指数') assert.equal(a.signal,'frenzy');
      qa++;
    }
    for(const split of [0.6,0.7,0.8])assert.equal((await api('independent?code='+code+'&horizon='+h+'&split='+split)).length,Object.keys(m.signals).length-1)
  }
  for (const signal of Object.keys(m.signals)){
    for(const split of [0.6,0.7,0.8])for(const level of [70,75,80,85,90]){
      const t=await api('backtest?code='+code+'&signal='+signal+'&split='+split+'&threshold='+level);
      if(signal==='frenzy' && level===80 && split===0.7) {
        const report=d.frenzy.summary;
        assert.equal(report.split_date,t.split_date);
        for (const a of report.rows){
          const row=t.rows.find(r=>r.period===a.period && r.group===a.group && r.horizon===a.horizon);
          for(const field of ['n','n_nonoverlap','mean_return','mean_drawdown','mean_volatility']) assert.equal(a[field],row[field]);
        }
      }
      assert.equal(t.n_scores,d.counts[signal]);assert.equal(t.threshold,level);
      for(const r of t.rows.filter(r=>['high','low'].includes(r.group))){
        const events=t.events.filter(e=>e.horizon===r.horizon&&e.group===r.group&&(e.period===r.period||r.period==='all'));
        assert.equal(events.length,r.n);
        assert.equal(events.filter(e=>r.period==='all'?e.nonoverlap_all:e.nonoverlap).length,r.n_nonoverlap);
        for(const [a,b] of [['mean_return','return_pct'],['mean_drawdown','drawdown_pct'],['mean_volatility','volatility_pct']]){
          if (r.n)assert(Math.abs(events.reduce((n,e)=>n+e[b],0)/events.length-r[a])<1e-7);
          else assert.equal(r[a],null);
        }
      }
      combos++;
    }
  }
  console.log(code,d.asof,d.n);
}
console.log({combos,qa,strategies,gridRows,files:list.length});
