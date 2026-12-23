import fs from 'node:fs';
import {gzipSync} from 'node:zlib';
import {extname} from 'node:path';
const types={'.bin':'application/octet-stream','.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.woff2':'font/woff2','.svg':'image/svg+xml'};
const assets={};
for(const rel of fs.readdirSync('public',{recursive:true}).sort()){
  const path='public/'+rel;
  if(!fs.statSync(path).isFile())continue;
  const ext=extname(rel), raw=fs.readFileSync(path), compress=!['.bin','.woff2'].includes(ext);
  assets['/'+rel.replaceAll('\\','/')]=[types[ext]||'text/plain; charset=utf-8',compress,(compress?gzipSync(raw):raw).toString('base64')];
}
fs.mkdirSync('dist/server',{recursive:true});
fs.mkdirSync('dist/.openai',{recursive:true});
fs.copyFileSync('.openai/hosting.json','dist/.openai/hosting.json');
fs.writeFileSync('dist/server/index.js',fs.readFileSync('worker/index.js','utf8')+'\nconst ASSETS='+JSON.stringify(assets)+';\n');
console.log('Embedded',Object.keys(assets).length,'public files');
