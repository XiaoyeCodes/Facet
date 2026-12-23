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
let combos=0, qa=0, strategies=0;
for (const code of Object.keys(m.config.indices)){
  let d=feed(code+'-desk');
  assert(d.asof && d.gaps.length===0);
  const study=await api('bottom?code='+code);
  assert.equal(study.asof,d.asof);
  assert.equal(study.split_date,'2023-06-28');
  const dates=feed(code+'-charts').date, paths=feed(code+'-paths');
  const positions=new Map(dates.map((day,i)=>[day,i]));
  assert.equal(study.rows.length,54);
  for (const strategy of ['ice','turn','value','panic','deep','combo']){
    for(const period of ['all','train','test'])for(const h of [5,20,60]){
      const r=study.rows.find(x=>x.strategy===strategy && x.period===period && x.horizon===h);
      assert(r && r.n===r.events.length && r.raw_n>=r.n);
      let next=0;
      for(const e of r.events){
        const i=positions.get(e.date);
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
      strategies++;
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
console.log({combos,qa,strategies,files:list.length});
