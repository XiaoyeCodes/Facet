// Embedded public files are appended by tools/build.mjs. No file path maps to a private object.
const seed = {id:'seed',asof:'2026-12-22',generated:'2026-12-23T11:32:54+08:00'};
const rev = /^[0-9]{14}-[a-f0-9]{12}$/;
const file = /^[a-z0-9][a-z0-9_.-]{0,80}\.bin$/;
const headers = {'cache-control':'no-store','x-content-type-options':'nosniff'};
const binary = {...headers,'content-type':'application/octet-stream'};
const err = status => new Response(null,{status, headers});
const json = value => Response.json(value,{headers});
const encoder = new TextEncoder();
async function authorized(req,env) {
  const key=req.headers.get('X-Facet-Key') || '';
  if(!/^[\w-]{64}$/.test(key) || !/^[a-f0-9]{64}$/.test(env.FACET_PUBLISH_HASH||'')) return false;
  const bytes=new Uint8Array(await crypto.subtle.digest('SHA-256',encoder.encode(key)));
  let diff=0;
  for(let i=0;i<32;i++) diff|=bytes[i]^parseInt(env.FACET_PUBLISH_HASH.slice(i*2,i*2+2),16);
  return diff===0;
}
async function current(bucket) {
  const head=await bucket.get('current.json');
  return head ? {value:await head.json(),etag:head.etag} : {value:seed};
}
async function cleanup(bucket,active) {
  const all=await bucket.list({prefix:'releases/',limit:500});
  const ids=[...new Set(all.objects.map(o=>o.key.split('/')[1]))].filter(x=>rev.test(x)&&x<active).sort();
  const expired=new Set(ids.slice(0,-7));
  const keys=all.objects.filter(o=>expired.has(o.key.split('/')[1])).map(o=>o.key);
  if(keys.length) await bucket.delete(keys);
}
async function upload(req,bucket,id,ctx) {
  const data=new Uint8Array(await req.arrayBuffer());
  if(data.length<8 || data.length>24000000) return err(413);
  const size=new DataView(data.buffer).getUint32(0);
  if(size>50000 || size+4>=data.length) return err(400);
  let meta;
  try{ meta=JSON.parse(new TextDecoder().decode(data.slice(4,4+size))) }catch{return err(400)}
  const {value,etag}=await current(bucket);
  if(value.id===id) return json(value);
  if(meta.previous!==value.id || (etag && id<=value.id) || meta.asof<value.asof) return err(409);
  if(!/^\d{4}-\d\d-\d\d$/.test(meta.asof) || !Number.isFinite(Date.parse(meta.generated))) return err(400);
  const ranges=Object.create(null);
  let offset=4+size;
  for (const [name,length] of Object.entries(meta.entries||{})) {
    if(!file.test(name)||name.includes('..')||!Number.isInteger(length)||length<18||
       data[offset]!==31||data[offset+1]!==139) return err(400);
    ranges[name]={offset,length};
    offset+=length;
  }
  if(offset!==data.length || !['meta','sources','compare','000001-desk','000300-desk','000905-desk','000852-desk'].every(x=>ranges[x+'.bin'])) return err(400);
  const root='releases/'+id+'/';
  if(!await bucket.head(root+'state')) return err(409);
  await bucket.put(root+'pack',data);
  await bucket.put(root+'ranges',JSON.stringify(ranges));
  const next={id,asof:meta.asof,generated:meta.generated,partial:!!meta.partial,scheduled:!!meta.scheduled};
  const ok=await bucket.put('current.json',JSON.stringify(next),{onlyIf:etag?{etagMatches:etag}:{etagDoesNotMatch:'*'}});
  if(!ok) return err(409);
  ctx.waitUntil(cleanup(bucket,id).catch(()=>{}));
  return json(next);
}
async function api(req,env,ctx,path) {
  if(!await authorized(req,env)) return err(403);
  const bucket=env.BUCKET;
  const [, ,op,id,...rest]=path.split('/');
  if(rest.length || !(rev.test(id)||id==='seed')) return err(404);
  const key='releases/'+id+'/state';
  if(op==='checkpoint' && req.method==='GET'){
    const obj=await bucket.get(key);
    return obj?new Response(obj.body,{headers:binary}):err(404);
  }
  if(req.method!=='PUT' || !(Number(req.headers.get('content-length'))<=32000000)) return err(400);
  if(op==='checkpoint') {
    const bytes=new Uint8Array(await req.arrayBuffer());
    if(bytes.length<100 || bytes.length>32000000 || bytes[0]!==80||bytes[1]!==75) return err(400);
    const obj=await bucket.put(key,bytes,{onlyIf:{etagDoesNotMatch:'*'}});
    return err(obj?201:409);
  }
  if(op==='release' && rev.test(id)) return upload(req,bucket,id,ctx);
  return err(404);
}
function asset(path) {
  if(!Object.hasOwn(ASSETS,path)) return err(404);
  const [type,compressed,str]=ASSETS[path];
  const bytes=Uint8Array.from(atob(str),c=>c.charCodeAt(0));
  const body=compressed?new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')):bytes;
  return new Response(body,{headers:{...headers,'content-type':type,'cache-control':path.startsWith('/vendor/')?'public,max-age=86400':'no-cache'}});
}
async function handle(req,env,ctx){
  const path=new URL(req.url).pathname;
  if(path.startsWith('/api/')) return api(req,env,ctx,path);
  if(!['GET','HEAD'].includes(req.method)) return err(405);
  if(path==='/feed/current.json') return json((await current(env.BUCKET)).value);
  if(path.startsWith('/feed/')) {
    const parts=path.split('/');
    const name=parts.pop();
    if(!file.test(name)||name.includes('..')||parts.length>3) return err(404);
    const id=parts[2] || (await current(env.BUCKET)).value.id;
    if(id==='seed') return asset('/feed/'+name);
    if(!rev.test(id)) return err(404);
    const root='releases/'+id+'/';
    const obj=await env.BUCKET.get(root+'ranges');
    if(!obj) return err(404);
    const ranges=await obj.json();
    if(!Object.hasOwn(ranges,name)) return err(404);
    const pack=await env.BUCKET.get(root+'pack',{range:ranges[name]});
    return pack ? new Response(pack.body,{headers:binary}) : err(503);
  }
  if(path==='/') return asset('/index.html');
  if(path==='/terminal'||path==='/terminal/') return asset('/terminal/index.html');
  return asset(path);
}
export default {async fetch(req,env,ctx){
  try{return await handle(req,env,ctx)}catch{return err(503)}
}};
