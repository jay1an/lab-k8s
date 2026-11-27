// Resource-page regression from the R25 user screenshot; not a browser screenshot.
const fs = require('node:fs');
const path = require('node:path');
const source = path.resolve(process.argv[2]);
const { JSDOM } = require(path.join(source, 'web/lab-portal/node_modules/jsdom'));
const css = fs.readFileSync(path.join(source, 'web/lab-portal/src/styles.css'), 'utf8');
const dom = new JSDOM(`<html><head><style>${css}</style></head><body>
<div class="summary-card"><span class="summary-label">GPU 总览</span><p class="summary-value">4 张</p></div>
<div class="node-metric"><span class="summary-label">CPU</span><dl class="summary-rows"><div><dt>容量</dt><dd>12 vCPU</dd></div></dl></div>
</body></html>`);
const win = dom.window;
const root = win.getComputedStyle(win.document.documentElement);
function rgb(s) {
  s = s.trim().replace(/var\((--[\w-]+)\)/g, (_, key) => root.getPropertyValue(key).trim());
  if (/^#[a-f\d]{6}$/i.test(s)) return [1,3,5].map(i => parseInt(s.slice(i,i+2),16));
  if (/^#[a-f\d]{3}$/i.test(s)) return [...s.slice(1)].map(v => parseInt(v+v,16));
  const parts = s.match(/^rgb\((\d+),\s*(\d+),\s*(\d+)\)$/);
  if (!parts) throw Error(`unsupported color: ${s}`);
  return parts.slice(1).map(Number);
}
function luminance(c) {
  return rgb(c).map(x => x/255).map(x => x<=0.04045 ? x/12.92 : ((x+0.055)/1.055)**2.4)
    .reduce((n,x,i) => n+x*[0.2126,0.7152,0.0722][i],0);
}
let failed = 0;
function background(element) {
  for (let el=element; el; el=el.parentElement) {
    const st=win.getComputedStyle(el);
    if(st.backgroundColor !== 'rgba(0, 0, 0, 0)' && st.backgroundColor !== 'transparent') return st.backgroundColor;
    if(st.background.includes('var(')) return st.background;
  }
  return root.getPropertyValue('--bg');
}
for (const selector of ['.summary-card .summary-value','.summary-card .summary-label','.node-metric dd','.node-metric .summary-label']) {
  const el=win.document.querySelector(selector), st=win.getComputedStyle(el);
  // jsdom retains var() in color and shorthand background; resolve root tokens.
  const bg=background(el);
  const a=luminance(st.color), b=luminance(bg), ratio=(Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
  const ok=ratio>=4.5; if(!ok) failed++;
  console.log(JSON.stringify({selector,color:st.color,background:bg,contrast:Number(ratio.toFixed(2)),minimum:4.5,ok}));
}
process.exitCode=failed ? 1 : 0;
