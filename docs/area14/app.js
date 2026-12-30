// Only this versioned preview page accepts writes. No arbitrary address commands.
const PAGE=0x07eedc00,BULK_IN_PKT=512,sleep=ms=>new Promise(r=>setTimeout(r,ms));
const sum=b=>b.slice(1,14).reduce((x,y)=>(x+y)&255,0);
function timed(p){let id;return Promise.race([p,new Promise((_,fail)=>id=setTimeout(()=>fail(Error('USB timeout')),4000))]).finally(()=>clearTimeout(id))}
class B16Camera {
 constructor(device){this.dev=device}
 async open(){
  const d=this.dev;
  if(d.opened&&!this.openedOnce)await timed(d.close()).catch(()=>{});
  await timed(d.open());this.openedOnce=true;
  if(!d.configuration)await timed(d.selectConfiguration(d.configurations[0].configurationValue));
  const intf=d.configuration.interfaces.find(i=>['in','out'].every(x=>i.alternate.endpoints.some(e=>e.type==='bulk'&&e.direction===x)));
  check(intf,'No compatible USB interface');
  this.intf=intf.interfaceNumber;
  await timed(d.claimInterface(this.intf));
  for(let e of intf.alternate.endpoints)if(e.type==='bulk')this[e.direction]=e.endpointNumber;
  check(await this.read(0x8647f5dc)===0x434d&&await this.read(0x8647f5de)===0x3038,'DC-S5 identity mismatch');
  await this.signature();
  const tick=await this.get(4);
  await sleep(90);
  check(tick!==await this.get(4),'Camera colour engine is not running');
  this.style=await this.get(6);
  this.epoch=await this.get(8);
  this.seq=await this.get(14);
  check(await this.get(12)===this.seq,'Camera busy');
  await this.guard();
  this.mode=await this.get(24);
  this.initial=await this.fetch();
  this.last=this.initial;
  if(this.initial && await this.command(8)===1){
   const bytes=new Uint8Array(1024),view=new DataView(bytes.buffer);
   for(let block=0;block<2;block++){
    if(block)await this.command(9);
    for(let j=0;j<512;j+=2)view.setUint16(block*512+j,await this.get(32+j),true);
   }
   this.staged=null;
   await this.guard();
   // A cable interruption can leave a different, unsaved live preview.
   if(this.mode===0 || view.getUint32(508,true)===crc(this.initial))
    this.edits=await unpackEdits(bytes,this.initial);
  }
 }
 async exchange(a,x){
  const d=this.dev,b=new Uint8Array(16),v=new DataView(b.buffer),write=x!==undefined;
  const offset=a-PAGE;
  check(!this.closed&&!(a&1)&&((!write&&[0x8647f5dc,0x8647f5de].includes(a))||
        (offset>=0&&offset<544&&(!write||[12,18,20,22].includes(offset)||offset>=32))),'Blocked USB request');b.set([8,0,255,write?156:155]);v.setUint32(4,a,true);if(write)v.setUint16(8,x,true);b[14]=sum(b);
  async function prepare(index){check((await timed(d.controlTransferOut({requestType:'vendor',recipient:'device',request:0,value:0,index}))).status==='ok')}
  const clear=async(dir,ep)=>{if(typeof d.clearHalt==='function')await timed(d.clearHalt(dir,ep)).catch(()=>{})};
  const receive=async n=>{await prepare(1);const r=await timed(d.transferIn(this.in,BULK_IN_PKT));if(r.status==='stall')await clear('in',this.in);check(r.status==='ok'&&r.data.byteLength===n);return new Uint8Array(r.data.buffer,r.data.byteOffset,n)};
  await prepare(0);let tx=await timed(d.transferOut(this.out,b));if(tx.status==='stall')await clear('out',this.out);check(tx.status==='ok'&&tx.bytesWritten===16);
  let t=(await receive(1))[0];check(t===8||(write&&t===1));
  const r=await receive(16);check(!r[15]&&sum(r)===r[14]&&(write||r[3]===54),'Bad camera reply');
  return r[4]+256*r[5];
 }
 read(a){return this.exchange(a)}
 get(i){return this.read(PAGE+i)}
 put(i,x){return this.exchange(PAGE+i,x)}
 async signature(){
  const magic=await this.get(0);
  check(magic!==0,'Plugins are not running yet. Cold boot with the SD card inserted, open Menu → Video → Rec Quality once, then enter Service Mode');
  check(magic===0xb616&&await this.get(2)===0x0109,'AREA 14 requires the matching S5UCORE.BIN and AREA14.S5P together on the card');
 }
 async guard(){
  await this.signature();
  check(this.style in styles&&this.style===await this.get(6),'Select a supported Photo Style and reconnect');
  check(await this.get(10)===1,'Use Movie standby and reconnect');
  check(await this.get(8)===this.epoch,'Camera state changed. Reconnect');
 }
 async command(op){
  await this.guard();
  await this.put(18,op);await this.put(20,this.style);await this.put(22,this.epoch);
  check(await this.get(18)===op&&await this.get(20)===this.style&&await this.get(22)===this.epoch,'USB readback failed');
  this.seq=(this.seq%65535)+1;
  await this.put(12,this.seq);
  for(let i=0;i<(op===5?200:28);i++){
   await sleep(25);
   if(await this.get(14)!==this.seq)continue;
   const result=await this.get(16);
   if(op===5 && result!==1) throw Error(result===6?'Save unconfirmed. Wait for card activity to stop, then restart and check':'Not saved. Check the card and camera');
   check(result===1||((op===1||op===8)&&result===2),'Camera refused the update');
   await this.guard();return result;
  }
  throw Error('No camera acknowledgement');
 }
 async save(bytes){
  check(this.last,'Preview changed');
  if(await this.get(24)!==1)await this.apply(this.last);
  const v=new DataView(bytes.buffer);
  for(let block=0;block<2;block++){
   for(let j=0;j<512;j+=2)await this.put(32+j,v.getUint16(block*512+j,true));
   await this.command(6+block);
  }
  this.staged=null;
  try {
   await this.command(5);
   check(await this.get(24)===0 && identical(this.last,await this.fetch()),'Save unconfirmed');
  } catch(e) {
   if(e.message.startsWith('Not saved.'))throw e;
   throw Error('Save unconfirmed. Wait for card activity to stop, then restart and check');
  }
 }
 async fetch(){
  if(await this.command(1)===2)return null;
  const b=new Uint8Array(512),v=new DataView(b.buffer);
  for(let i=0;i<512;i+=2)v.setUint16(i,await this.get(32+i),true);
  await this.guard();
  check(decode(b).id===this.style,'Unexpected look');
  this.staged=b;return b;
 }
 async apply(b,restore=false){
  await this.guard();
  if(restore&&this.mode===0)await this.command(3);
  else if(!b)await this.command(4);
  else {
   check(decode(b).id===this.style,'Wrong Photo Style');
   const v=new DataView(b.buffer,b.byteOffset,512);
   for(let i=0;i<512;i+=2){
    if(this.staged&&this.staged[i]===b[i]&&this.staged[i+1]===b[i+1])continue;
    await this.put(32+i,v.getUint16(i,true));
   }
   await this.command(2);this.staged=b;
  }
  // Acknowledgement means the processor verified the CRC and published this grade.
  check(await this.get(24)===(restore?this.mode:b?1:2),'Preview state mismatch');
  this.last=b;
 }
 async close(){
  this.closed=true;
  if(this.dev.opened){
   if(this.intf!==undefined&&typeof this.dev.releaseInterface==='function')await timed(this.dev.releaseInterface(this.intf)).catch(()=>{});
   await timed(this.dev.close()).catch(()=>{});
  }
 }
}

// The only grade values are still low/high [x,y]. At zero radius a direction
// is just a choice for the next movement, local to this set of controls.
const neutralHues = new WeakMap();
function wheelPolar(k, p) {
  const [x,y] = p[k] || [0,0];
  const amount = Math.min(100, Math.hypot(x,y)*100);
  const hue = amount ? (Math.atan2(-x,-y)*180/Math.PI+360)%360 : neutralHues.get(p)?.[k] ?? 0;
  return {hue,amount};
}
function wheelControls(k,label) {
  return ['Hue','Amount'].map(field=>{
    const key=k+field, unit=field==='Hue'?'°':'%', max=field==='Hue'?359.9:100;
    const name=label+' '+field.toLowerCase()+(unit==='°'?' in degrees':' in percent');
    const attrs=' min="0" max="'+max+'" step="0.1"';
    return '<div class="tintRow"><label for="'+key+'">'+field+'</label>'+
      '<input type="range" id="'+key+'" aria-label="'+name+'"'+attrs+'>'+
      '<input type="number" id="'+key+'Value" aria-label="'+name+' value"'+attrs+'>'+
      '<span>'+unit+'</span></div>';
  }).join('');
}
function showTint(k, p, bypassed) {
  const {hue,amount}=wheelPolar(k,p);
  const h=Math.round(hue*10)%3600/10, a=bypassed?0:Math.round(amount*10)/10;
  for (const [field,v] of [['Hue',h],['Amount',a]]) {
    const range=$(k+field), number=$(k+field+'Value');
    range.value=v;
    if (document.activeElement!==number) number.value=v;
    range.setAttribute('aria-valuetext',v+(field==='Hue'?' degrees':' percent'));
  }
  $(k+'Amount').style.setProperty('--amount',a+'%');
  $(k+'Amount').style.setProperty('--tint','hsl('+h+' 82% 64%)');
}
function bindTint(k) {
  for (const field of ['Hue','Amount']) {
    const range=$(k+field), number=$(k+field+'Value');
    function edit(value) {
      if (!Number.isFinite(value)) return;
      const p=data().p, previous=wheelPolar(k,p);
      value=Math.round(clamp(value,0,field==='Hue'?359.9:100)*10)/10;
      const h=field==='Hue'?value:previous.hue;
      const radius=(field==='Amount'?value:previous.amount)/100;
      start();
      if (!radius) {
        neutralHues.set(p,{...neutralHues.get(p),[k]:h});
        if (!p[k] && !compare) { showTint(k,p,p.off0); return; }
      }
      const angle=h*Math.PI/180;
      setWheel(k,-Math.sin(angle)*radius,-Math.cos(angle)*radius);
      showTint(k,p,false);
    }
    range.oninput=()=>edit(+range.value);
    range.onchange=end;
    range.ondblclick=()=>{edit(0);end();};
    number.onchange=()=>{
      if (number.value!=='') {edit(+number.value);end();}
      number.value=range.value;
    };
    number.onblur=()=>{number.value=range.value;};
    number.onkeydown=e=>{
      if (e.key==='Escape') number.value=range.value;
      if (e.key==='Enter'||e.key==='Escape') number.blur();
    };
  }
}

'use strict';
const $ = id => document.getElementById(id), desk = $('desk');
const rootStyle = getComputedStyle(document.documentElement);
const css = name => rootStyle.getPropertyValue(name).trim();

const stageNames = ['Emulsion', 'Tone', 'Colour'], ids = ['raw', 'tone', 'colour'];
let camera = null, pending, working = false, ending = false, poll;
let id = 9, channel = 0, sector = 4, compare = false, drag = null, before = null, beforeCompare = false;

const bank = {};
const data = () => bank[id] ??= {base: fresh(id), p: {}, undo: [], redo: [], name: ''};
const specs = {}, rows = [];

function row(key, label, min, max, def = 0, tint = '', step = 1) {
  specs[key] = {min, max, def, step};
  rows.push(key);
  const styleAttr = tint ? ' style="--t:' + tint + '"' : '';
  return '<div class="row"' + styleAttr + '><label for="r' + key + '">' + label + '</label>' +
    '<input type="range" min="' + min + '" max="' + max + '" id="r' + key + '">' +
    '<input aria-label="' + label + ' value" type="number" id="n' + key + '" min="' + min + '" max="' + max + '"></div>';
}

// Monochrome optical filter presets (pre-demosaic RGB channel trims in EV).
const monoPresets = [
  ['Off',    [0, 0, 0]],
  ['Yellow', [.15, .10, -.75]],
  ['Orange', [.40, 0, -1.20]],
  ['Red',    [.55, -.45, -1.45]],
  ['Green',  [-.75, .45, -.45]]
];

const panels = [
  '<div class="split"><div>' +
    '<div class="inline">' + ['RGB', 'R', 'G', 'B'].map((x, i) => '<button id="ch' + i + '">' + x + '</button>').join('') + '<button id="curveMode">Curves</button><button id="gainMode">Gain</button><button id="fineMode" title="Fine vertical adjustment · Shift-drag">Fine</button><small id="cursor"></small></div>' +
    '<div class="visual"><svg id="raw" tabindex="0" role="group" aria-label="Gain in stops below sensor clipping"></svg></div>' +
    '<div class="mono-bar" id="monoBar" hidden><small>Filter</small>' +
      monoPresets.map(([label], i) => '<button type="button" data-mono="' + i + '">' + label + '</button>').join('') +
    '</div>' +
    row('trim', 'Exposure EV', -.5, .5, 0, '', .01) +
    row('onset', 'Roll-off EV', -2.5, -.25, -1.5, '', .05) +
    row('compression', 'Compression %', 0, 80) +
    row('soft', 'Softness %', 0, 100, 50) +
  '</div><div>' +
    '<div class="inline">Split tone<small id="wbState"></small><button type="button" class="plain" id="wbUpgrade" hidden>Upgrade to WB-Lock</button></div>' +
    '<div id="wheels" class="visual wheels"></div>' +
    '<div id="blend"><div id="swatch" title="Drag to set crossover"><i id="indicator"></i></div>' +
      '<div class="axis"><span>−5</span><span style="position:absolute;left:40%;transform:translateX(-50%)">−3</span>' +
      '<span style="position:absolute;left:70%;transform:translateX(-50%)">−1.5</span><span>0 EV</span></div></div>' +
    row('cross', 'Crossover EV', -4.5, -.25, emulsion.cross, '', .05) +
    row('blend', 'Blend EV', .5, 3, 1.5, '', .05) +
    row('protect', 'Black Protection', 0, 100) +
  '</div></div>' +
  '<div class="inline">Neutral ramp<small id="rampNote"></small></div>' +
  '<canvas id="ramp" height="44" width="40" aria-label="Approximate response to a neutral exposure ramp"></canvas>',

  '<div class="inline"><span id="toneLabel">Master</span><small>Stops (input) → Output</small></div>' +
  '<div class="mono-bar" id="vlogBar" hidden><small>V-Log Base</small>' +
    '<button type="button" data-vbase="0">Native V-Log</button>' +
    '<button type="button" data-vbase="1">Print 709</button>' +
  '</div>' +
  row('black', 'Black', -4, 15) +
  row('toe', 'Toe', -12, 20) +
  row('contrast', 'Contrast', -80, 80) +
  row('pivot', 'Pivot', 15, 85, 45) +
  row('shoulder', 'Shoulder', -20, 12) +
  '<details><summary>Levels</summary>' +
    row('mid', 'Midtones', -20, 20) +
    row('white', 'White', -20, 0) +
  '</details>',

  '<div class="mono-note" id="monoNote" hidden>Monochrome style · camera discards downstream chroma</div>' +
  '<div class="inline"><span id="chip"></span><select id="band" aria-label="Hue sector"></select><small id="angle"></small></div>' +
  row('sat', 'Saturation', -100, 80) +
  row('hue', 'Hue °', -24, 24) +
  row('amount', 'Chroma %', -80, 80) +
  row('width', 'Width °', 25, 100, 55) +
  row('density', 'Density', -64, 64) +
  '<details><summary>Colour axes</summary>' +
    ['Red', 'Cyan', 'Blue', 'Yellow'].map((c, i) => row('axis' + i, c + ' %', -60, 60)).join('') +
    ['Blue → red', 'Yellow → red', 'Red → blue', 'Cyan → blue'].map((c, i) => row('mat' + i, c, -64, 64)).join('') +
  '</details>'
];

desk.innerHTML = panels.map((body, i) =>
  '<section id="stage' + i + '"><div class="head">' +
  '<button class="switch" aria-label="Enable ' + stageNames[i] + '" id="toggle' + i + '"></button>' +
  '<b>' + stageNames[i] + '</b><div class="spacer"></div>' +
  '<button class="plain" id="reset' + i + '" title="Reset only this panel. Keep the base look and other panels.">Reset</button></div>' +
  (i ? '<div class="plot"><svg role="group" aria-label="' + stageNames[i] + ' plot" class="chart" id="' + ids[i] + '" viewBox="0 0 360 278"></svg></div>' : '') +
  body + '</section>'
).join('');

// Add compact Copy-to-style selector in nav (offline retargeting without extra dialogs).
const copySelect = document.createElement('select');
copySelect.id = 'copyTo';
copySelect.className = 'plain';
copySelect.setAttribute('aria-label', 'Copy look to another Photo Style');
copySelect.add(new Option('Copy to…', ''));
for (const [k, label] of Object.entries(styles)) {
  $('style').add(new Option(label, k));
  copySelect.add(new Option(label, k));
}
$('clearStock').before(copySelect);

// BT.709-aligned 16-sector names and swatches (colors live in theme.css).
const hues = ['Blue', 'Violet', 'Magenta', 'Rose', 'Red', 'Vermilion', 'Orange', 'Amber', 'Yellow', 'Chartreuse', 'Green', 'Mint', 'Cyan', 'Aqua', 'Azure', 'Sky'];
const sectorColor = i => css('--sector-' + i);
hues.forEach((x, i) => $('band').add(new Option(x, i)));

$('rprotect').closest('.row').title = '0–100% · Return tinted shadows toward the original sensor response. Higher values protect a wider range. Saved into the RGB curves.';
const alias = k => ({trim: channel ? 'rgb' + (channel - 1) : 'gain', hue: 'h' + sector, amount: 's' + sector, density: 'd'+sector}[k] || k);
function densityBase(base,k,fallback) {
  if(k!=='density') return fallback;
  return base.density?.[sector]?.[0] ?? 0;
}
const trimBounds = () => (channel && isMono(id) ? {min: -1.5, max: 1.5} : {min: -.5, max: .5});
function specFor(k) {
  const s = specs[k] || {min: -15, max: 15, def: 0, step: 1};
  return k === 'trim' ? {...s, ...trimBounds()} : s;
}
function value(k) { return data().p[alias(k)] ?? specFor(k).def ?? 0; }

let rendered = null;

function paint() {
  rendered = null;
  try {
    const base = compare && camera ? camera.saved.base : data().base;
    const params = compare ? camera?.saved?.p || {} : data().p;
    const result = compileRender(base, params);
    rendered = result.grade;
    curvePlots = result.curves || [];
    drawGrade(rendered, result.swatch);
  } catch (err) {
    rendered = null;
    $('msg').textContent = 'Grade unavailable · ' + String(err.message || err);
    syncSave();
  }
}

function submitLook(action = null) {
  if (!camera || ending || before || !rendered) return;
  sendRendered(action);
}

async function updatePreview(c, {grade, action}) {
  const restore = action === 'reset' && identical(grade, c.initial);
  if (action || !identical(c.last, grade)) await c.apply(grade, restore);
  if (!action) return;
  check(identical(grade, await c.fetch()),
    'Could not verify the camera look. Reconnect and check before recording.');
  c.lastTick = undefined;
}

function snap(s) { return {base: structuredClone(s.base), p: structuredClone(s.p), name: s.name}; }
function start() { if (!before) { before = snap(data()); beforeCompare = compare; } }
function end(action = null) {
  const s = data();
  const changed = before && (!same(s.p, before.p) || !same(s.base, before.base) || s.name !== before.name);
  const compareChanged = before && compare !== beforeCompare;
  if (changed) {
    s.undo.push(before);
    if (s.undo.length > 80) s.undo.shift();
    s.redo = [];
  }
  before = null;
  drag = null;
  paint();
  if (action || changed || compareChanged) submitLook(action);
}

function change(k, x) {
  if (!Number.isFinite(x)) return;
  const stage = /^(trim|onset|compression|soft|cross|blend|protect)$/.test(k) ? 0
    : /^(black|toe|mid|contrast|pivot|white|shoulder)$/.test(k) ? 1 : 2;
  delete data().p['off' + stage];
  const a = specFor(k), p = data().p, step = a.step || 1;
  x = +clamp(round(x / step) * step, a.min, a.max).toFixed(3);
  if (x === densityBase(data().base,k,a.def)) delete p[alias(k)];
  else p[alias(k)] = x;
  compare = false;
  $('msg').textContent = '';
  paint();
}

function historyStep(a, b) {
  end();
  const s = data();
  if (!s[a].length) return;
  s[b].push(snap(s));
  const prev = s[a].pop();
  s.base = prev.base;
  s.p = prev.p;
  s.name = prev.name;
  compare = false;
  paint();
  submitLook();
}
$('undo').onclick = () => historyStep('undo', 'redo');
$('redo').onclick = () => historyStep('redo', 'undo');

for (const k of rows) {
  const r = $('r' + k), num = $('n' + k);
  r.step = num.step = specs[k].step;
  r.oninput = () => { start(); change(k, +r.value); };
  r.onchange = () => end();
  num.onchange = () => { start(); if (num.value !== '') change(k, +num.value); end(); };
  num.onkeydown = e => { if (e.key === 'Enter') num.blur(); };
  r.ondblclick = () => { start(); change(k, specFor(k).def); end(); };
}

for (let i = 0; i < 3; i++) {
  $('toggle' + i).onclick = () => {
    start();
    const p = data().p, k = 'off' + i;
    if (p[k]) delete p[k];
    else p[k] = 1;
    compare = false;
    end();
  };
  $('reset' + i).onclick = () => {
    start();
    const p = data().p;
    if (i === 0) neutralHues.delete(p);
    for (const key of Object.keys(p)) {
      if ([
        /^(rgb\d|curves|legacyCurve|gain|onset|compression|soft|low|high|cross|blend|protect|wbLock|off0)$/,
        /^(black|toe|contrast|pivot|shoulder|mid|white|print709|off1)$/,
        /^(sat|width|[hsld]\d+|axis\d|mat\d|off2)$/
      ][i].test(key)) delete p[key];
    }
    compare = false;
    end('reset');
  };
}

$('clearStock').onclick = () => {
  start();
  const s = data();
  s.base = fresh(id);
  s.p = {};
  s.name = '';
  compare = false;
  $('msg').textContent = '';
  end('stock');
};

$('wbUpgrade').onclick = () => {
  start();
  data().p.wbLock = true;
  delete data().p.off0;
  compare = false;
  $('msg').textContent = '';
  end();
};

$('vlogBar').onclick = e => {
  const mode = e.target.dataset.vbase;
  if (mode === undefined) return;
  start();
  const p = data().p;
  if (mode === '1') {
    p.print709 = 1;
    if (p.sat === undefined && p.axis0 === undefined && p.axis1 === undefined) {
      p.sat = 15; p.axis0 = 50; p.axis1 = 50;
    }
    delete p.off1; delete p.off2;
  } else {
    delete p.print709;
    if (p.sat === 15 && p.axis0 === 50 && p.axis1 === 50) {
      delete p.sat; delete p.axis0; delete p.axis1;
    }
  }
  compare = false;
  $('msg').textContent = '';
  end();
};

$('monoBar').onclick = e => {
  const idx = e.target.dataset.mono;
  if (idx === undefined) return;
  const [, vals] = monoPresets[+idx];
  start();
  const p = data().p;
  vals.forEach((val, c) => { if (val) p['rgb' + c] = val; else delete p['rgb' + c]; });
  delete p.off0;
  compare = false;
  $('msg').textContent = '';
  end();
};

copySelect.onchange = async () => {
  const raw = copySelect.value;
  copySelect.value = '';
  if (raw === '' || camera || !rendered || compare) return;
  const target = +raw;
  if (!(target in styles) || target === id) return;
  const g = rendered;
  if (!g.flags.some(Boolean) && !g.nrOff) return;
  if (bank[target] && (bank[target].name || Object.keys(bank[target].p).length) &&
      !await window.bayerConfirm('Replace the open ' + styles[target] + ' look?')) return;
  const copied = structuredClone(g);
  copied.id = target;
  if (!copied.flags[1]) copied.tone = seed(target, copied.kelvin).tone;
  id = target;
  bank[target] = {base: copied, p: {}, name: 'Copied look', undo: [], redo: []};
  compare = false;
  before = drag = null;
  $('msg').textContent = 'Copied look to ' + styles[target];
  paint();
};

for (let i = 0; i < 4; i++) $('ch' + i).onclick = () => { channel = i; paint(); };
$('nrOff').onchange = () => { start(); data().p.nrOff = $('nrOff').checked; compare = false; end(); };
$('band').onchange = () => { sector = +$('band').value; paint(); };
$('style').onchange = () => { const chosen = +$('style').value; end(); id = chosen; compare = false; $('msg').textContent = ''; paint(); submitLook(); };
$('original').onclick = () => { compare = !compare; paint(); submitLook(); };

function freeze(value) {
  desk.inert = value;
  document.querySelector('nav').inert = value;
  for (const k of ['open', 'connect']) $(k).disabled = value;
}

window.addEventListener('pagehide', () => {
  clearInterval(poll);
  if (camera) { const c = camera; camera = null; pending = undefined; c.close(); }
});
window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
navigator.usb?.addEventListener?.('disconnect', e => {
  if (camera && e.device === camera.dev) disconnect(camera, Error('Camera disconnected'));
});

async function disconnect(c, error) {
  c.endError = error;
  if (camera !== c) return;
  clearInterval(poll);
  camera = null; pending = undefined; ending = false;
  await c.close();
  freeze(false);
  $('style').disabled = false;
  $('connectionAction').textContent = 'Connect';
  paint();
  $('msg').textContent = c.endError ? userMessage(c.endError) : 'Session ended';
}

function sendRendered(action = null) {
  if (!camera || ending || !rendered) return;
  try {
    const g = rendered;
    const grade = compare ? camera.initial : (g.flags.some(Boolean) || g.nrOff) ? encode(g) : null;
    pending = {grade, action: action || pending?.action || null};
    $('status').textContent = 'Syncing · ' + styles[camera.style];
    $('save').disabled = true;
    pump();
  } catch (e) { $('msg').textContent = userMessage(e); }
}

async function pump() {
  if (working || !camera) return;
  const c = camera;
  working = true;
  try {
    if (!ending && pending === undefined) {
      await c.guard();
      const tick = await c.get(4);
      check(c.lastTick !== tick, 'Camera stopped responding');
      c.lastTick = tick;
    }
    while (!ending && pending !== undefined) {
      const next = pending; pending = undefined;
      await updatePreview(c, next);
    }
    if (ending) {
      await c.apply(c.initial, true);
      check(identical(c.initial, await c.fetch()), 'Restore not verified');
      await disconnect(c);
      return;
    }
    $('status').textContent = 'Live · ' + styles[c.style];
  } catch (e) { await disconnect(c, e); }
  finally { working = false; if (camera === c) syncSave(); }
}

function confirmDensityLoss() {
  return window.bayerConfirm('This editor can’t keep legacy high-density adjustments. Open a copy without them? Keep the original to preserve the full look.');
}

async function openCameraWithRecovery(c) {
  await c.open();
  if (c.mode === 0) return;
  check(c.mode === 1 || c.mode === 2, 'Unknown preview state. Restart the camera.');
  const accepted = await window.bayerConfirm(
    'An earlier preview is still active. Discard it and return to the saved look or stock?');
  check(accepted, 'Preview left on camera. Reconnect to restore the saved look.');
  const style = c.style, epoch = c.epoch;
  await c.command(3);
  check(await c.get(24) === 0, 'Could not restore the saved look');
  c.edits = c.staged = null;
  await c.open();
  check(c.mode === 0 && c.style === style && c.epoch === epoch,
    'Camera changed during recovery. Reconnect.');
}

$('connect').onclick = async () => {
  if (camera) { ending = true; pending = undefined; freeze(true); $('status').textContent = 'Restoring'; pump(); return; }
  if (!navigator.usb) { $('msg').textContent = 'Open in Chrome or Edge on desktop or Android with WebUSB to connect (offline editing works here without USB)'; return; }
  freeze(true); $('msg').textContent = ''; $('status').textContent = 'Connecting';
  let c;
  try {
    const dev = await navigator.usb.requestDevice({filters: [{vendorId: 0x04da, productId: 0x2370}]});
    c = new B16Camera(dev);
    await openCameraWithRecovery(c);
    const existing = bank[c.style];
    if (existing && (existing.name || Object.keys(existing.p).length) &&
        !await window.bayerConfirm('Load the camera’s ' + styles[c.style] + ' look over the open edits?')) {
      await c.close(); paint(); return;
    }
    const rawInitial = c.initial ? decode(c.initial) : null;
    if ((hasHighDensity(rawInitial) || c.edits?.droppedHigh) && !await confirmDensityLoss()) {
      await c.close(); paint(); return;
    }
    await c.guard();
    pending = undefined;
    id = c.style; camera = c; compare = false;
    const sessionBase = rawInitial ? lowOnly(rawInitial) : fresh(id);
    bank[id] = {base: structuredClone(sessionBase), p: {}, name: c.initial ? 'Camera look' : '', undo: [], redo: []};
    if(c.edits){
      const {base,p,channel:ch,sector:band}=c.edits;
      Object.assign(bank[id],{base,p});
      channel=ch;sector=band;
    }
    c.saved=snap(bank[id]);
    $('style').disabled = true;
    $('connectionAction').textContent = 'End';
    $('status').textContent = 'Live · ' + styles[id];
    paint();
    poll = setInterval(pump, 650);
  } catch (e) {
    if (c) await c.close();
    camera = null; pending = undefined; paint();
    $('msg').textContent = e.name === 'NotFoundError' ? '' : userMessage(e);
  } finally { freeze(false); }
};

function syncSave() {
  let valid = false, encoded = null;
  try {
    const g = rendered;
    valid = !!g && (g.flags.some(Boolean) || g.nrOff);
    if (valid && camera) encoded = encode(g);
  } catch { valid = false; }
  $('saveLabel').textContent = camera ? 'Save to SD' : 'Export';
  $('save').title = camera ? 'Save to the plugin card' : 'Export editable AREA 14 look with controls';
  $('export').hidden = !camera;
  $('cameraBin').disabled = $('export').disabled = compare || !valid || desk.inert;
  $('save').disabled = compare || !valid || !!(camera && (working || ending || pending !== undefined || !identical(camera.last, encoded) || (camera.mode===0 && identical(camera.initial,encoded) && same(data().p,camera.saved?.p) && same(data().base,camera.saved?.base))));
  copySelect.disabled = !!camera || compare || !valid;
  copySelect.hidden = !!camera;
}

document.addEventListener('keydown', e => {
  const action = {F1:'connect', F2:'open', F3:'save'}[e.key];
  if (action && !e.metaKey && !e.altKey && !e.ctrlKey && !e.shiftKey) {
    e.preventDefault();
    if (!desk.inert && !e.repeat) $(action).click();
    return;
  }
  if (desk.inert || e.target.matches('input[type=number],select')) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); $(e.shiftKey ? 'redo' : 'undo').click(); }
  if (e.code === 'Space' && !e.repeat && !e.target.matches('button')) { e.preventDefault(); $('original').click(); }
});

$('open').onclick = () => $('file').click();
async function load(b, name) {
  // Only on explicit file import, never reinterpret the camera's initial payload.
  const old = b[293], mapped = ({8:13,12:5,26:29})[old];
  if (mapped && b[3] === 49) {
    check(b.length === 512 && new DataView(b.buffer,b.byteOffset).getUint32(508,true) === crc(b), 'Invalid file checksum');
    b = b.slice();
    b[293] = mapped;
    new DataView(b.buffer,b.byteOffset).setUint32(508, crc(b), true);
  }
  const decoded = decode(b);
  if (hasHighDensity(decoded) && !await confirmDensityLoss()) return;
  const base = lowOnly(decoded);
  if (!base.relative && mapped && !await window.bayerConfirm('Import earlier ID ' + old + ' as ' + styles[mapped] + ' (ID ' + mapped + ')?')) return;
  if (!base.relative && !mapped && [5,13].includes(base.id) && !await window.bayerConfirm('This file targets ' + styles[base.id] + ' (ID ' + base.id + '). Earlier editors used a different label. Open with this native ID?')) return;
  if (camera && camera.style !== base.id) {
    if (!await window.bayerConfirm('Load this ' + styles[base.id] + ' look onto ' + styles[camera.style] + '?')) return;
    base.id = camera.style;
    if (!base.flags[1]) base.tone = seed(camera.style).tone;
    name = name + ' → ' + styles[camera.style];
  }
  await replaceLook(base, name);
}
async function replaceLook(base, name, edits) {
  if (bank[base.id] && (bank[base.id].name || Object.keys(bank[base.id].p).length) &&
      !await window.bayerConfirm('Replace the open ' + styles[base.id] + ' look?')) return;
  id = base.id;
  bank[id] = {base, p: edits ? edits.p : {}, name, undo: [], redo: []};
  if (edits) { channel = edits.channel; sector = edits.sector; }
  compare = false; before = drag = null;
  $('msg').textContent = '';
  paint();
  submitLook();
}

async function editableRecord(grade) {
  const {base, p} = data();
  const recipe = packEdits(base, p, grade, channel, sector);
  await unpackEdits(recipe, grade);
  const bytes = new Uint8Array(1548);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, 0x32565342, true); // BSV2
  view.setUint32(4, 1, true);
  bytes.set(grade, 8);
  bytes.set(recipe, 520);
  view.setUint32(1544, crc(bytes, 516) ^ view.getUint32(1540, true), true);
  return bytes;
}

function triggerDownload(bytes, name) {
  const url = URL.createObjectURL(new Blob([bytes], {type: 'application/octet-stream'}));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function exportLook(editable) {
  try {
    check(rendered && !compare, 'Wait for the current grade');
    const grade = encode(rendered);
    const bytes = editable ? await editableRecord(grade) : grade;
    const name = editable ? styles[id] + '.area14' : filename(id);
    triggerDownload(bytes, name);
    $('msg').textContent = 'Exported ' + name;
  } catch (e) {
    $('msg').textContent = userMessage(e);
  }
}

async function openEditable(bytes, name) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  check(bytes.length === 1548 && view.getUint32(0, true) === 0x32565342 && view.getUint32(4, true) === 1,
    'Invalid AREA 14 look file');
  const recipeCrc = view.getUint32(1540, true);
  check(view.getUint32(1544, true) === ((crc(bytes, 516) ^ recipeCrc) >>> 0),
    'AREA 14 look checksum failed');
  const grade = bytes.subarray(8, 520);
  const target = decode(grade).id;
  const edits = await unpackEdits(bytes.subarray(520, 1544), grade);
  check(!camera || camera.style === target,
    'This look uses ' + styles[target] + '. End the session to open it offline.');
  if (edits.droppedHigh && !await confirmDensityLoss()) return;
  await replaceLook(edits.base, name, edits);
}

$('file').onchange = async e => {
  try {
    const f = e.target.files[0];
    if (!f) return;
    check(f.size === 1548 || f.size === 512, 'Choose an editable .area14 look (1,548 B) or camera .BIN (512 B)');
    const bytes = new Uint8Array(await f.arrayBuffer());
    if (bytes.length === 1548) return await openEditable(bytes, f.name);
    await load(bytes, f.name);
  } catch (err) {
    $('msg').textContent = userMessage(err);
  } finally {
    $('file').value = '';
  }
};

$('save').onclick = async () => {
  if (!camera) return exportLook(true);
  const c = camera;
  if (working || ending || pending !== undefined || compare || !c.last) return;
  working = true;
  freeze(true);
  syncSave();
  $('msg').textContent = 'Saving…';
  try {
    const bytes=packEdits(data().base,data().p,c.last,channel,sector);
    await unpackEdits(bytes,c.last);
    await c.save(bytes);
    c.saved=snap(data());
    c.initial = c.last;
    c.mode = 0;
    c.lastTick = undefined;
    $('msg').textContent = 'Saved to SD · ' + styles[c.style];
  } catch (e) {
    await disconnect(c, e);
  } finally {
    working = false;
    freeze(false);
    syncSave();
  }
};
$('export').onclick = () => exportLook(true);
$('cameraBin').onclick = () => exportLook(false);

// --- SVG Drawing Primitives (colors driven by theme.css tokens) ---
const path = (pts, stroke, w = 1, extra = '') =>
  '<path d="M' + pts.map(p => p.map(x => x.toFixed(2)).join(',')).join(' L') + '" stroke="' + stroke + '" stroke-width="' + w + '" fill="none" ' + extra + '/>';
const circ = (x, y, r, fill, stroke = 'none', attr = '') => r < 10 ? `<rect x="${x-r}" y="${y-r}" width="${2*r}" height="${2*r}" fill="${fill}" stroke="${stroke}"/>` :
  '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" fill="' + fill + '" stroke="' + stroke + '" stroke-width="1.6" ' + attr + '/>';
const text = (x, y, s, a = 'start') => '<text x="' + x + '" y="' + y + '" text-anchor="' + a + '">' + s + '</text>';
const hit = (x, y, k) => circ(x, y, 13, 'transparent', 'none', 'data-drag="' + k + '"');
const xy = (x, y) => [25 + x * 310, 245 - y * 220];
const line = (x, y, u, v, c, attr = '') => '<path d="M' + x + ' ' + y + 'L' + u + ' ' + v + '" stroke="' + c + '" ' + attr + '/>';
const fmt = (v, places = 2) => (v < 0 ? '−' : v > 0 ? '+' : '') + Math.abs(v).toFixed(places);

for (const [k, label] of [['low', 'Shadows'], ['high', 'Highlights']]) {
  const box = document.createElement('div');
  box.className = 'wheelBox';
  box.innerHTML = '<div tabindex="0" role="group" aria-label="' + label + ' colour, arrow keys to move" class="wheel" id="' + k + '"><svg viewBox="0 0 200 200"></svg></div><b>' + label + '</b>' + wheelControls(k,label);
  $('wheels').append(box);
  bindTint(k);

  $(k).ondblclick = () => { start(); if (neutralHues.has(data().p)) delete neutralHues.get(data().p)[k]; setWheel(k, 0, 0); end(); };
  $(k).onkeydown = e => {
    const d = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1]}[e.key];
    if (!d) return;
    e.preventDefault(); start();
    const point = data().p[k] || [0, 0];
    setWheel(k, ...d.map((v, i) => point[i] + v * (e.shiftKey ? .005 : .025)));
    end();
  };
}

function setWheel(k, x, y) {
  const r = Math.max(1, Math.hypot(x, y)), p = data().p;
  if (x || y) p[k] = [x / r, y / r];
  else delete p[k];
  delete p.off0; compare = false; $('msg').textContent = ''; paint();
}

function sample(raw) {
  const is14 = raw[0][0] === 128, ob = is14 ? OB : 128, span = is14 ? FULL : 3968;
  const gridX = is14 ? xs : xs.map(x => x >> 2);
  const knots = [[0, [0, 0, 0]]];
  for (let i = 0; i < 46; i++) knots.push([gridX[i + 1], raw.map((r, c) => knots[i][1][c] + r[i])]);
  return e => {
    const v = span * 2 ** e, x = ob + v;
    if (x <= ob) return [0, 0, 0];
    const j = knots.findIndex(q => q[0] >= x), [x0, a] = knots[j - 1], [x1, b] = knots[j];
    return a.map((y, i) => Math.log2((y + (b[i] - y) * (x - x0) / (x1 - x0) - ob) / v));
  };
}

// Curves shows the four editable layers. Gain shows the combined PP1 output.
let curveMode = true, fineMode = false, curveBox, selectedPoint = -1, selectedSet = null;
function pointSets() {
  const p = compare ? camera?.saved?.p : data().p;
  return p?.curves || blankCurves();
}
function drawCurves() {
  const svg = $('raw'), W = svg.clientWidth, H = svg.clientHeight;
  if (!W || !H) return;
  const L = 31, R = W-14, T = 14, B = H-26;
  const X = x => L+(R-L)*x/curveMax, Y = y => B-(B-T)*y/curveMax;
  curveBox = {L,R,T,B,X,Y};
  const sets = pointSets();
  if (selectedSet !== sets[channel]) selectedPoint = -1;
  let s = '';
  for (let i=0;i<=4;i++) {
    const x = X(i*1024), y = Y(i*1024);
    s += line(x,T,x,B,css('--line')) + line(L,y,R,y,css('--line'));
    s += text(x,B+19,String(i*25),'middle') + text(L-7,y+5,String(i*25),'end');
  }
  s += line(L,B,R,T,css('--dim'),'stroke-dasharray="3 5"');
  const inks = ['#e1ffe9',css('--ink-r'),css('--ink-g'),css('--ink-b')];
  for (const c of [0,1,2,3].sort((a,b) => Number(a===channel)-Number(b===channel))) {
    if (c!==channel && sets[c].every(([x,y])=>x===y)) continue;
    const plot = curvePlots[c] || [[0,0],[curveMax,curveMax]];
    s += path(plot.map(([x,y])=>[X(x),Y(y)]),inks[c],c===channel?2.2:1.5,
      'style="shape-rendering:geometricPrecision" opacity="'+(c===channel?1:.58)+'"');
  }
  const active=sets[channel][selectedPoint];
  if (active && (fineMode || drag?.fine)) {
    const x=X(active[0]), y=Y(active[1]);
    s += line(x,T,x,B,inks[channel],'stroke-dasharray="2 4" opacity=".7"');
    s += line(L,y,R,y,inks[channel],'stroke-dasharray="2 4" opacity=".7"');
  }
  s += circ(L,B,3,css('--dim'));
  sets[channel].forEach(([x,y],i)=>{
    s += '<circle cx="'+X(x)+'" cy="'+Y(y)+'" r="5" fill="'+
      (i===selectedPoint?inks[channel]:'#000')+'" stroke="'+inks[channel]+'" stroke-width="2"/>';
  });
  svg.innerHTML = s;
  const pt = sets[channel][selectedPoint];
  $('cursor').textContent = pt ? pt.map(v=>(100*v/curveMax).toFixed(2)).join(' → ') : '';
}
function installCurves() {
  const svg = $('raw');
  const fineButton=$('fineMode');
  function precision(active) {
    fineButton.setAttribute('aria-pressed',active);
    svg.style.cursor = curveMode ? (active?'ns-resize':'crosshair') : '';
  }
  fineButton.onclick=()=>{
    if (drag || !curveMode) return;
    fineMode=!fineMode;
    precision(fineMode);
    if (selectedPoint>=0) svg.focus?.({preventScroll:true});
    graph();
  };
  // Fine insertion follows the displayed native curve, not the pointer's Y.
  function plottedY(x) {
    const plot=curvePlots[channel];
    if (!plot?.length) return x;
    const j=plot.findIndex(pt=>pt[0]>=x);
    if (j<1) return x;
    const [a,b]=plot[j-1], [c,d]=plot[j];
    return b+(x-a)*(d-b)/(c-a);
  }
  function mode(on) {
    if (drag) return;
    curveMode = on;
    $('curveMode').setAttribute('aria-pressed',on);
    $('gainMode').setAttribute('aria-pressed',!on);
    svg.setAttribute('aria-label',on?'Input and output curves. Click to add, drag to move, Shift-drag for fine output, arrows to nudge, double-click to remove.':'Gain in stops below sensor clipping');
    svg.setAttribute('data-view',on?'curves':'gain');
    fineButton.hidden=!on;
    precision(fineMode);
    svg.parentNode && (svg.parentNode.title = on ? 'Shift-drag for fine output · Arrows to nudge · Double-click to remove' : '');
    hover = null;
    graph();
  }
  $('curveMode').onclick = ()=>mode(true);
  $('gainMode').onclick = ()=>mode(false);
  const gainDown=svg.onpointerdown, gainMove=svg.onpointermove, gainUp=svg.onpointerup;
  const local = e => {
    const b=svg.getBoundingClientRect();
    return [(e.clientX-b.left)*svg.clientWidth/b.width, (e.clientY-b.top)*svg.clientHeight/b.height];
  };
  function closest(e) {
    const [px,py]=local(e), {X,Y}=curveBox;
    let best=e.pointerType==='touch'?24:11, index=-1;
    pointSets()[channel].forEach(([x,y],i)=>{
      const d=Math.hypot(px-X(x),py-Y(y));
      if (d<best) { best=d; index=i; }
    });
    return index;
  }
  function update(sets,i) {
    const p=data().p;
    if (before?.p.legacyCurve && same(sets,before.p.curves)) p.legacyCurve=true;
    else delete p.legacyCurve;
    if (sets.every(a=>a.length===1 && a[0][1]===curveMax)) delete p.curves;
    else p.curves=sets;
    delete p.off0;
    compare=false;
    selectedSet=sets[channel]; selectedPoint=i;
    $('msg').textContent='';
    paint();
  }
  function move(sets,i,x,y) {
    const pts=sets[channel], prev=pts[i-1] || [0,0], next=pts[i+1];
    pts[i]=[next?clamp(round(x),prev[0]+1,next[0]-1):curveMax,
            clamp(round(y),prev[1]+1,next?next[1]-1:curveMax)];
    update(sets,i);
  }
  svg.onpointerdown = e => {
    if (!curveMode) return gainDown(e);
    if (!curveBox || compare || drag || e.isPrimary===false || e.button!==0) return;
    const {L,R,T,B}=curveBox, [px,py]=local(e);
    let i=closest(e);
    const sets=pointSets(), pts=sets[channel], insert=i<0;
    if (insert) {
      if (px<L || px>R || py<T || py>B || Math.hypot(px-L,py-B)<8) return;
      if (pts.length>=8) { $('msg').textContent='Seven points per curve · Double-click a point to remove it'; return; }
      const x=clamp(round((px-L)*curveMax/(R-L)),1,curveMax-1);
      i=pts.findIndex(pt=>pt[0]>=x);
      const prev=pts[i-1] || [0,0];
      if (pts[i][0]-prev[0]<2 || pts[i][1]-prev[1]<2) return;
    }
    e.preventDefault();
    svg.focus?.({preventScroll:true});
    svg.setPointerCapture(e.pointerId);
    start();
    const fine=fineMode || !!e.shiftKey;
    if (insert) {
      const x=clamp(round((px-L)*curveMax/(R-L)),1,curveMax-1);
      pts.splice(i,0,[0,0]);
      move(sets,i,x,fine?plottedY(x):(B-py)*curveMax/(B-T));
    }
    selectedSet=pts;selectedPoint=i;
    drag={svg,key:'curve',sets,i,px,py,fine,origin:pts[i],pointer:e.pointerId};
    precision(fine);
    graph();
  };
  svg.onpointermove = e => {
    if (!curveMode) return gainMove(e);
    if (drag?.key!=='curve' || e.pointerId!==drag.pointer) return;
    const [px,py]=local(e), {L,R,T,B}=curveBox;
    const {sets,i}=drag;
    const fine=fineMode || !!e.shiftKey;
    if (fine!==drag.fine) {
      // Rebase at the last sample so changing Shift never replays the drag.
      drag.origin=sets[channel][i];
      drag.px=drag.lastX ?? drag.px;
      drag.py=drag.lastY ?? drag.py;
      drag.fine=fine;
      precision(fine);
    }
    drag.lastX=px; drag.lastY=py;
    const dx=fine?0:(px-drag.px)*curveMax/(R-L);
    // Fine is one code value per screen pixel, independent of editor scale.
    const dy=(drag.py-py)*(fine?svg.getBoundingClientRect().height/svg.clientHeight:curveMax/(B-T));
    move(sets,i,drag.origin[0]+dx,drag.origin[1]+dy);
  };
  svg.onpointerup=svg.onlostpointercapture=svg.onpointercancel=e=>{
    if (!curveMode) return gainUp(e);
    if (drag?.key!=='curve' || drag.pointer!==e.pointerId) return;
    if (e.type==='pointercancel') data().p=before.p;
    precision(fineMode);
    end();
  };
  function remove(i) {
    if (compare || drag || i<0) return;
    const sets=pointSets(), pts=sets[channel];
    if (!pts[i]) return;
    start();
    if (i===pts.length-1) pts[i]=[curveMax,curveMax];
    else pts.splice(i,1);
    update(sets,-1);end();
  }
  svg.ondblclick=e=>{if(curveMode && curveBox)remove(closest(e));};
  svg.onkeydown=e=>{
    if (!curveMode || compare || drag || selectedPoint<0) return;
    if (e.key==='Delete'||e.key==='Backspace') { e.preventDefault();remove(selectedPoint);return; }
    const dir={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,1],ArrowDown:[0,-1]}[e.key];
    if (!dir) return;
    e.preventDefault();
    const sets=pointSets(), [x,y]=sets[channel][selectedPoint], d=e.shiftKey?10:1;
    start();move(sets,selectedPoint,x+d*dir[0],y+d*dir[1]);end();
  };
  for (let c=0;c<4;c++) {
    const btn=$('ch'+c);
    btn.title='Double-click to reset this curve';
    btn.ondblclick=()=>{
      if (!curveMode || compare || drag || !data().p.curves) return;
      start();
      const sets=pointSets();
      sets[c]=[[curveMax,curveMax]];
      update(sets,-1);
      end();
    };
  }
  mode(true);
}

let hover = null, actual, geom;
function master(e) {
  const v = actual(e);
  return channel ? v[channel - 1] : (v[0] + v[1] + v[2]) / 3;
}

function graph() {
  if (!actual) return;
  if (curveMode) return drawCurves();
  const p = {...emulsion, ...(compare ? {} : data().p)}, bypassed = p.off0;
  const W = $('raw').clientWidth, H = $('raw').clientHeight, L = 45, R = W - 22, T = 34, B = H - 48;
  const a = Array.from({length: 221}, (_, i) => actual(-5 + 5 * i / 220));
  const top = Math.max(.75, Math.max(...a.flat()) + .15);
  const bottom = Math.min(-1.25, Math.min(...a.flat()) - .15);
  const span = top - bottom;
  const X = e => L + (e + 5) / 5 * (R - L), Y = v => T + (top - v) / span * (B - T);
  geom = {X, Y, L, R, T, B, span};
  const E = i => -5 + 5 * i / 220;
  const inks = [css('--ink-r'), css('--ink-g'), css('--ink-b')];
  const gridX = css('--plot-raw-grid-x'), gridY = css('--plot-raw-grid-y'), zeroC = css('--plot-zero');

  let s = text(L, 19, 'GAIN · EV') + text(R, 19, 'CLIP', 'end');
  for (let i = -5; i <= 0; i++) s += line(X(i), T, X(i), B, gridX) + text(X(i), B + 18, i ? ('−' + -i) : '0', 'middle');
  for (let i = Math.ceil((bottom + .1) * 2) / 2; i <= top - .1; i += .5) s += line(L, Y(i), R, Y(i), i ? gridY : zeroC) + text(L - 9, Y(i) + 4, i ? fmt(i, 1) : '0', 'end');
  s += text((L + R) / 2, H - 8, 'Input · stops below clipping', 'middle');
  if (!bypassed) {
    s += line(X(p.cross), T, X(p.cross), B, css('--plot-guide'), 'stroke-dasharray="2 5"');
    s += line(X(p.onset), Y(master(p.onset)), X(p.onset), B, css('--plot-onset'), 'stroke-dasharray="3 5" opacity=".5"');
  }
  for (const c of [0, 1, 2].sort((a, b) => Number(a === channel - 1) - Number(b === channel - 1))) {
    s += '<path fill="none" stroke="' + inks[c] + '" opacity="' + (!channel || channel === c + 1 ? 1 : .36) + '" stroke-width="1.9" d="' +
      a.map((v, i) => (i ? 'L' : 'M') + X(E(i)) + ' ' + Y(clamp(v[c], bottom, top))).join('') + '"/>';
  }
  if (!bypassed) {
    const y = Y(master(p.onset)), x = X(p.onset), endY = Y(master(0));
    s += '<rect x="' + (x - 5) + '" y="' + (y - 5) + '" width="10" height="10" rx="2" fill="' + css('--ink-handle-bg') + '" stroke="' + css('--ink-handle-stroke') + '" stroke-width="2"/>';
    s += '<circle cx="' + R + '" cy="' + endY + '" r="5" fill="' + css('--ink-handle-bg') + '" stroke="' + css('--ink-handle-accent') + '" stroke-width="2"/>';
    for (const [k, cx, cy] of [['onset', x, y], ['compression', R, endY]]) s += '<circle data-drag="' + k + '" cx="' + cx + '" cy="' + cy + '" r="14" fill="transparent"/>';
  }
  if (hover !== null) {
    const x = X(hover), v = actual(hover);
    s += line(x, T, x, B, css('--plot-cursor'), 'opacity=".45" pointer-events="none"');
    $('cursor').textContent = fmt(hover) + ' / ' + fmt(master(hover)) + ' EV';
  } else $('cursor').textContent = '0 EV = sensor clip';
  $('raw').innerHTML = s;
}

function drawWheel(k, p, bypassed) {
  const [x, y] = bypassed ? [0, 0] : p[k], cx = 100 + x * 90, cy = 100 + y * 90;
  let s = [30, 60, 90].map(r => '<circle cx="100" cy="100" r="' + r + '" stroke="' + css('--wheel-ring-s1') + '" stroke-width=".8" fill="none"/>').join('');
  for (let i = 0; i < 6; i++) s += line(100, 100, 100 + 90 * Math.sin(i * Math.PI / 3), 100 + 90 * Math.cos(i * Math.PI / 3), css('--wheel-spoke-s1'));
  s += line(100, 100, cx, cy, css('--wheel-arm-s1')) +
    '<circle cx="100" cy="100" r="2" fill="' + css('--wheel-center-s1') + '"/>' +
    '<circle cx="' + cx + '" cy="' + cy + '" r="7" fill="' + css('--wheel-knob-bg') + '" stroke="' + css('--wheel-knob-stroke') + '" stroke-width="2.2"/>';
  $(k).querySelector('svg').innerHTML = s;
  showTint(k, compare ? camera?.saved?.p || {} : data().p, bypassed);
}

function rawPlot(g, params, swatch) {
  const p = {...emulsion, ...params}, bypassed = p.off0;
  actual = sample(g.raw);
  graph();
  drawWheel('low', p, bypassed);
  drawWheel('high', p, bypassed);
  $('rtrim').previousElementSibling.textContent = channel ? 'RGB'[channel - 1] + ' trim EV' : 'Exposure EV';
  $('indicator').style.left = clamp((p.cross + 5) / 5, 0, 1) * 100 + '%';
  const cols = Array.from({length: 49}, (_, i) => {
    const e = -5 + 5 * i / 48;
    const gains = p.protect ? actual(e) : swatch[i];
    const mean = gains.reduce((sum,x) => sum+x,0)/3;
    return 'rgb(' + gains.map(v => clamp(round(135 + (bypassed ? 0 : 180*(v-mean))),0,255)).join(',') + ')';
  });
  $('swatch').style.background = 'linear-gradient(to right,' + cols.join(',') + ')';
  const ctx = $('ramp').getContext('2d');
  for (let i = 0; i < ctx.canvas.width; i++) {
    const e = -5 + 5 * i / (ctx.canvas.width - 1);
    ctx.fillStyle = 'rgb(' + actual(e).map(g => Math.round(255 * clamp(2 ** (e + g), 0, 1) ** (1 / 2.2))).join(',') + ')';
    ctx.fillRect(i, 0, 1, 44);
  }
}

function position(el, e) { const r = el.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; }

for (const k of ['raw', 'low', 'high', 'swatch']) {
  const el = $(k);
  el.onpointerdown = e => {
    const key = k === 'raw' ? e.target.dataset.drag : k;
    if (!key || drag || e.isPrimary === false) return;
    e.preventDefault(); el.setPointerCapture(e.pointerId); start(); hover = null;
    drag = {svg: el, key, initial: value(key), x: e.clientX, y: e.clientY, span: geom?.span};
    if (k !== 'raw') el.onpointermove(e);
  };
  el.onpointermove = e => {
    const [x, y] = position(el, e);
    if (drag?.svg !== el) {
      if (k === 'raw' && !drag) { hover = clamp(5 * (x * el.clientWidth - geom.R) / (geom.R - geom.L), -5, 0); graph(); }
      return;
    }
    const {key, initial} = drag;
    if (key === 'onset') change(key, initial + (e.clientX - drag.x) * 5 / (geom.R - geom.L));
    else if (key === 'compression') change(key, initial + 100 * drag.span * (e.clientY - drag.y) / (geom.B - geom.T) / (-value('onset') * (1 - value('soft') / 200)));
    else if (key === 'swatch') change('cross', -5 + 5 * x);
    else setWheel(k, (x - .5) / .45, (y - .5) / .45);
  };
  el.onpointerup = el.onpointercancel = el.onlostpointercapture = () => { if (drag?.svg === el) end(); };
}
$('raw').onpointerleave = () => { hover = null; graph(); };
installCurves();
new ResizeObserver(graph).observe($('raw'));

function tonePlot(g, refTone) {
  const gridMinor = css('--plot-grid'), gridMajor = css('--plot-grid-major');
  const bg = n(9, i => path([xy(i / 8, 0), xy(i / 8, 1)], i % 4 ? gridMinor : gridMajor) +
                       path([xy(0, i / 8), xy(1, i / 8)], i % 4 ? gridMinor : gridMajor)).join('') +
             path([xy(0, 0), xy(1, 1)], css('--plot-diag'), 1, 'stroke-dasharray="3 5"');
  const points = g.tone.map((h, i) => xy(toneX[i], h / 4095));
  let out = bg + text(25, 263, '−5 EV') + text(335, 263, '0 EV', 'end') + text(25, 16, 'OUT') + text(335, 16, 'INPUT · STOPS', 'end');
  out += path(refTone.map((y, i) => xy(toneX[i], y / 4095)), css('--plot-ref'), 1, 'stroke-dasharray="3 4"');
  out += path([...points, xy(1, 0), xy(0, 0)], 'none', 0).replace('fill="none"', 'fill="' + css('--ink-tone-fill') + '" opacity=".045"');
  out += path(points, css('--ink-tone'), 2);
  for (const [i, k] of [[0, 'black'], [7, 'toe'], [16, 'mid'], [28, 'shoulder'], [42, 'white']]) {
    const [x, y] = points[i];
    out += circ(x, y, 4.6, css('--bg'), css('--ink-tone')) + hit(x, y, k);
  }
  $('tone').innerHTML = out;
}

const polar = (t, r) => [180 + r * Math.cos(t), 139 - r * Math.sin(t)];
function wheel(g) {
  const base = colourSource(compare && camera ? camera.saved.base : data().base);
  const anc = anchorsFor(base.id);
  const ringC = css('--wheel-ring'), ringRef = css('--wheel-ring-ref'), spokeC = css('--wheel-spoke');
  let out = [23, 46, 69, 92, 115].map(r => circ(180, 139, r, 'none', r === 92 ? ringRef : ringC)).join('');
  const pts = anc.map((a, i) => polar(
    a + (g.h[i] - base.h[i]) * Math.PI / 256,
    clamp(92 * (1 + (compare || data().p.off2 ? 0 : value('sat')) / 100) * (g.a[i] / Math.max(1, base.a[i])), 18, 123)
  ));
  for (let i = 0; i < 16; i++) {
    const a = anc[i];
    out += path([[180, 139], polar(a, 119)], spokeC);
    const next = a + distance(a, anc[(i + 1) % 16]), last = a - distance(a, anc[(i + 15) % 16]);
    out += path(n(12, j => polar(a + (last - a) * .47 + (next - last) * .47 * j / 11, 129)), sectorColor(i), i === sector ? 5 : 2.4);
  }
  out += path(pts.concat([pts[0]]), css('--wheel-poly'), 1.3).replace('fill="none"', 'fill="' + css('--wheel-poly-fill') + '"');
  for (let i = 0; i < 16; i++) {
    const [x, y] = pts[i];
    out += circ(x, y, i === sector ? 6.2 : 4.1, sectorColor(i), i === sector ? css('--wheel-dot-active') : css('--wheel-dot-ring')) + hit(x, y, 'sector' + i);
  }
  out += hit(...pts[sector], 'sector' + sector);
  $('colour').innerHTML = out;
}

function coord(svg, e) { return new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse()); }
for (const key of ['tone', 'colour']) {
  const svg = $(key);
  svg.onpointerdown = e => {
    const k = e.target.dataset.drag;
    if (!k) return;
    e.preventDefault(); start(); svg.setPointerCapture(e.pointerId);
    if (k.startsWith('sector')) sector = +k.slice(6);
    drag = {svg, k, pt: coord(svg, e), x: value(k), h: value('hue'), s: value('amount')};
    paint();
  };
  svg.onpointermove = e => {
    if (drag?.svg !== svg) return;
    const {k, pt, x, h, s} = drag, q = coord(svg, e);
    if (key === 'colour') {
      const a = anchorsFor(id)[sector], dx = q.x - pt.x, dy = pt.y - q.y;
      change('hue', h + (-dx * Math.sin(a) + dy * Math.cos(a)) * .62);
      change('amount', s + (dx * Math.cos(a) + dy * Math.sin(a)) * 1.09);
    } else change(k, x + (pt.y - q.y) * .45);
  };
  svg.onpointerup = svg.onpointercancel = svg.onlostpointercapture = () => { if (drag?.svg === svg) end(); };
}

function refSubtitle(styleId) {
  if (styleId === 9) return 'Like709 reference';
  if (styleId === 10) return 'V-Log · set View Assist OFF for Print 709';
  if (styleId >= 30 && styleId <= 33) return styles[styleId] + ' · save base as V-Log, View Assist OFF';
  if (styleId === 15) return 'Cinelike D2 reference';
  if (isMono(styleId)) return 'Monochrome · optical B&W filter';
  return styles[styleId] + ' · reference tone';
}

function drawGrade(g, swatch) {
  const s = data(), p = compare ? camera?.saved?.p || {} : s.p, activeBase = compare && camera ? camera.saved.base : s.base;

  $('colourMode').textContent = activeBase.relative ? 'Auto WB' : 'Fixed colour';
  const view = structuredClone(g), ref = seed(id, activeBase.kelvin);
  const source = colourSource(activeBase);
  if (!g.flags[0]) view.raw = ref.raw;
  if (!g.flags[1]) view.tone = ref.tone;
  if (!g.flags[4]) { view.a = source.a; view.h = source.h; }

  $('style').value = id;
  $('current').textContent = (s.name || refSubtitle(id)) + (compare ? ' · Original' : '');
  $('fileName').textContent = styles[id] + '.area14';
  if (!camera) $('status').textContent = 'Offline';

  const rawBypassed = Boolean(p.off0);
  const isLegacyRaw = Boolean(!rawBypassed && g.flags[0] && !g.wbLock);
  $('wbState').textContent = rawBypassed ? 'Bypassed'
    : !g.flags[0] ? 'Stock'
    : isLegacyRaw ? 'Pre-WB (legacy)' : 'WB-scaled';
  $('wbUpgrade').hidden = compare || !isLegacyRaw;
  $('rampNote').textContent = rawBypassed ? 'bypassed'
    : isLegacyRaw ? 'pre-WB' : 'WB-scaled';

  const isVlog = isVlogSlot(id);
  $('vlogBar').hidden = !isVlog;
  if (isVlog) {
    const isPrint = Boolean(p.print709);
    for (const btn of $('vlogBar').querySelectorAll('button')) {
      btn.setAttribute('aria-pressed', (btn.dataset.vbase === '1') === isPrint);
    }
  }

  const mono = isMono(id);
  $('monoBar').hidden = !mono;
  $('monoNote').hidden = !mono;
  if (mono) {
    const cur = [0, 1, 2].map(c => p['rgb' + c] || 0);
    for (const btn of $('monoBar').querySelectorAll('button')) {
      const [, vals] = monoPresets[+btn.dataset.mono];
      btn.setAttribute('aria-pressed', vals.every((val, c) => Math.abs(val - cur[c]) < 1e-4));
    }
  }

  const atBlankStock = !s.name && !Object.keys(s.p).length && !s.base.flags.some(Boolean) && !s.base.nrOff;
  $('clearStock').disabled = compare || atBlankStock;
  $('undo').disabled = !s.undo.length;
  $('redo').disabled = !s.redo.length;
  $('original').setAttribute('aria-pressed', compare);
  desk.classList.toggle('compare', compare);
  syncSave();

  $('band').value = sector;
  $('chip').style.background = sectorColor(sector);
  const dAngle = (view.h[sector] - source.h[sector]) * 180 / 256;
  $('angle').textContent = dAngle === 0 ? '0°' : dAngle.toFixed(1) + '°';

  // Checkbox reflects true compiled nrOff state (zero mismatch with camera or Original compare).
  $('nrOff').checked = g.nrOff;

  for (let i = 0; i < 3; i++) {
    $('stage' + i).classList.toggle('off', !!p['off' + i]);
    $('toggle' + i).setAttribute('aria-pressed', !p['off' + i]);
  }
  for (let i = 0; i < 4; i++) $('ch' + i).setAttribute('aria-pressed', channel === i);

  for (const k of rows) {
    const r = $('r' + k), num = $('n' + k), spec = specFor(k), x = p[alias(k)] ?? densityBase(activeBase,k,spec.def);
    if (k==='density') {
      r.disabled=num.disabled=!activeBase.relative;
      r.title=num.title=!activeBase.relative?'Density needs an Auto WB look':
        'Positive darkens the selected colour · Negative lightens it';
    }
    r.min = num.min = spec.min;
    r.max = num.max = spec.max;
    r.value = x; num.value = x;
    const pct = z => 100 * (z - spec.min) / (spec.max - spec.min) + '%';
    r.style.setProperty('--a', pct(Math.min(spec.def, x)));
    r.style.setProperty('--b', pct(Math.max(spec.def, x)));
  }

  rawPlot(view, p, swatch);
  tonePlot(view, ref.tone);
  wheel(view);
}

// Static pixel artwork. The live wheel overlay stays in its own SVG.
const sprite=$('alien').getContext('2d');
sprite.fillStyle=css('--lit');
[
  '...##.....##.....',
  '....#.....#......',
  '.....#####.......',
  '...#########...#.',
  '..###########.#.#',
  '..##..###..##.###',
  '..##..###..##..#.',
  '..###########..#.',
  '...###...###.##..',
  '..###########....',
  '.#..#######......',
  '##...#...#.......',
  '.....#...#.......',
  '...###...###.....'
].forEach((row,y)=>[...row].forEach((pixel,x)=>{if(pixel==='#')sprite.fillRect(x,y,1,1)}));
for(const k of ['low','high']){
 let c=document.createElement('canvas');c.width=c.height=80;$(k).prepend(c);
 let ctx=c.getContext('2d');
 for(let x=0;x<80;x++)for(let y=0;y<80;y++){
 let a=x-39.5,b=y-39.5,r=Math.hypot(a,b)/40;if(r>1)continue;
 let hue=Math.round(Math.atan2(-a,-b)*24/Math.PI)*7.5;
 let d=((x%2)*2+(y%2)*3)%4;
 let l=r>.92?62:Math.floor((r*r*44+5+d*2.5)/10)*10;
 ctx.fillStyle='hsl('+hue+' 83% '+l+'%)';ctx.fillRect(x,y,1,1);
 }}

for (const stage of [$('stage1'), $('stage2')]) {
  stage.querySelector('.inline').after(stage.querySelector('.plot'));
}
const rampBox = document.createElement('div');
rampBox.id = 'rampBox';
rampBox.append($('rampNote').parentNode, $('ramp'));
$('stage1').append(rampBox);
desk.querySelectorAll('details').forEach(drawer => drawer.open = true);
plotDefaults = buildPlotDefaults();
syncSave();
paint();
document.fonts.ready.then(graph);
const editorReady = Promise.resolve();

function userMessage(error) {
  return String(error?.message ?? error);
}

window.bayerConfirm = async message => window.confirm(message);

window.addEventListener('beforeunload', e => {
  if (camera) {
    e.preventDefault();
    e.returnValue = '';
  }
});
