/* 第二季 Phase 6 验收驱动：仅 ?test=1 且 auto 以 console 开头时由 test-probe 注入（不参与正式页面逻辑）。
   结果挂到 window.__consoleTest，由 test-probe 写入 #test-result 的 consoleTest 字段。 */
(function(){
'use strict';
var STORE = 'xmas-console-test-v1';
var T = window.__consoleTest = {errs: [], timeouts: [], notes: [], snaps: {}, done: false, scenario: ''};
/* 同一标签页内 reload 链（编辑 → 刷新保留 → ?reset=1 → URL 显式写回）把快照累积到 sessionStorage，reload 后继续收集 */
(function(){
try{
var prev = JSON.parse(sessionStorage.getItem(STORE) || 'null');
if(prev && typeof prev === 'object'){
T.snaps = prev.snaps || {}; T.notes = (prev.notes || []).concat(T.notes); T.errs = (prev.errs || []).concat(T.errs); T.timeouts = (prev.timeouts || []).concat(T.timeouts);
T.chain = prev.chain || []; T.link = prev.link; T.exp = prev.exp; T.ro = prev.ro; T.roMode = prev.roMode;
}
}catch(_e){}
try{ sessionStorage.setItem(STORE, JSON.stringify({snaps: {}, notes: T.notes})); }catch(_e){}
})();
function persist(){
try{ sessionStorage.setItem('xmas-console-test-v1', JSON.stringify({snaps: T.snaps, notes: T.notes, errs: T.errs, timeouts: T.timeouts, done: T.done, scenario: T.scenario})); }catch(_e){}
}
setInterval(persist, 120);
function q(s, r){ return (r || document).querySelector(s); }
function qa(s, r){ return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
function sleep(ms){ return new Promise(function(r){ setTimeout(r, ms); }); }
function waitFor(fn, label, timeout){
timeout = timeout || 18000;
return new Promise(function(res){
var t0 = Date.now();
(function tick(){
var v = false; try{ v = fn(); }catch(_e){ v = false; }
if(v){ res(v); return; }
if(Date.now() - t0 > timeout){ T.timeouts.push(label || 'wait'); res(false); return; }
setTimeout(tick, 50);
})();
});
}
function setVal(el, v){ if(!el) return; el.focus(); el.value = v; el.dispatchEvent(new Event('input', {bubbles:true})); }
function setSel(el, v){ if(!el) return; el.value = v; el.dispatchEvent(new Event('change', {bubbles:true})); }
function click(sel, root){ var e = (typeof sel === 'string') ? q(sel, root) : sel; if(!e) return false; e.click(); return true; }
function key(k){ document.body.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles:true, cancelable:true})); }
window.addEventListener('error', function(e){ T.errs.push('err:' + String(e.message || e)); });
window.addEventListener('unhandledrejection', function(e){ T.errs.push('rej:' + String(e.reason && e.reason.message || e.reason)); });

function net(){
try{ var n = window.__memory.debug().memory.net; return {uploads: n.uploads, external: n.external, recorded: n.recorded}; }catch(_e){ return null; }
}
function info(){
var d = window.__opening ? window.__opening.debug() : {};
var m = window.__memory;
var ls = null; try{ ls = JSON.parse(localStorage.getItem('xmas-console-v1') || 'null'); }catch(_e){}
var ct = q('#cardCover .cover-title'), cb = q('#insideRight #cardPlainText'), cto = q('#coverTo'), sheet = q('#cardSheet');
var story = null, ssen = null, sl = null;
try{ story = m.story(); }catch(_e){}
try{ var md = m.debug(); ssen = md.slideshow.storyEnabled; sl = md.slideshow; }catch(_e){}
return {
state: d.state, errors: d.errors || [], theme: d.theme, motif: d.motif, pattern: d.pattern, pineMotif: d.themeInfo ? d.themeInfo.pineMotif : null,
quickPicker: !!q('#cardActions,.theme-chip'), finish: sheet.dataset.finish,
copy: d.copy, toText: (q('#toText') || {}).textContent || '', plain: (q('#cardPlainText') || {}).textContent || '',
pencilCount: qa('#cardCopy .pencil-line').length, revealed: qa('#cardCopy .pencil-line.revealed').length, hint: d.hintAfterReveal,
coverTitle: ct ? ct.textContent : null, insideText: cb ? cb.textContent : null, coverTo: cto ? cto.textContent : null,
coverTheme: q('#cardCover') ? q('#cardCover').getAttribute('data-theme') : null, coverMotif: q('#cardCover') ? q('#cardCover').getAttribute('data-motif') : null,
coverPattern: q('#cardCover') ? q('#cardCover').getAttribute('data-pattern') : null,
insideTheme: q('.card-inside') ? q('.card-inside').getAttribute('data-theme') : null, insideMotif: q('.card-inside') ? q('.card-inside').getAttribute('data-motif') : null,
sheetText: sheet ? sheet.textContent : '', consoleInfo: d.console, readonly: d.readonly, source: d.source,
draft: ls, story: story, storyEnabled: ssen, slideshowState: sl ? sl.state : null, slideshowReject: sl ? sl.lastReject : null, slideshowStory: sl ? sl.story : null,
memCount: m ? m.state().count : -1, memReady: m ? m.state().ready : false
};
}
function photoUI(){
return {
count: qa('.cs-photo').length, empty: q('#csPhotosEmpty') ? q('#csPhotosEmpty').textContent : null,
summary: q('.cs-sum span') ? q('.cs-sum span').textContent : null,
idx: qa('.cs-pidx').map(function(e){ return e.textContent; }), dims: qa('.cs-pdim').map(function(e){ return e.textContent; }),
sizes: qa('.cs-psize').map(function(e){ return e.textContent; }),
ids: qa('.cs-photo').map(function(e){ return e.getAttribute('data-photo-id'); }),
imgs: qa('.cs-photo img').map(function(e){ return (e.src || '').slice(0, 5); }),
msg: q('#csPhotoMsg') ? q('#csPhotoMsg').textContent : null,
dropText: q('#csDrop') ? q('#csDrop').textContent : null,
priv: qa('.cs-priv').map(function(e){ return e.textContent; }),
}
}
function mkFile(name, w, h, colors){
return new Promise(function(res){
var seed = 0; for(var i = 0; i < name.length; i++) seed = (seed * 31 + name.charCodeAt(i)) >>> 0;
var cv = document.createElement('canvas'); cv.width = w; cv.height = h; var cx = cv.getContext('2d');
var g = cx.createLinearGradient(0, 0, w, h);
for(var i = 0; i < colors.length; i++) g.addColorStop(i / (colors.length - 1), colors[i]);
cx.fillStyle = g; cx.fillRect(0, 0, w, h);
var rx = w * (0.25 + ((seed % 50) / 100)), ry = h * (0.22 + (((seed >> 3) % 40) / 100));
cx.globalAlpha = .5; cx.fillStyle = '#fff8e6'; cx.beginPath(); cx.arc(rx, ry, Math.min(w, h) * .17, 0, Math.PI * 2); cx.fill();
cx.globalAlpha = .32; cx.fillStyle = '#111c2c'; cx.fillRect(0, h * .74, w, h * .26);
cx.globalAlpha = .9; cx.fillStyle = '#fff6e0'; cx.font = 'bold ' + Math.round(Math.min(w, h) * .11) + 'px sans-serif'; cx.fillText('MERRY', w * .08, h * .18);
cx.globalAlpha = 1;
cv.toBlob(function(blob){ res(new File([blob], name, {type: 'image/jpeg'})); }, 'image/jpeg', .9);
});
}
function addViaInput(files){
var inp = q('#csPhotoFile'); if(!inp) return false;
var dt = new DataTransfer(); files.forEach(function(f){ dt.items.add(f); });
inp.files = dt.files; inp.dispatchEvent(new Event('change', {bubbles:true})); return true;
}
function longText(seed, n){
var pool = '的一是不了人我在有他这为之大来以个中上们到说国和地也子时道出而要于就下得可你年生自会那后能对着事其里所去行过家十用发天如然作方成者多日都三小军二无同么经法当起与好看学进种将还分此心前面又定见只主没公从';
var out = '', k = seed * 7;
for(var i = 0; i < n; i++){ out += pool.charAt((k * 13 + i * 17 + (i * i)) % pool.length); k += 5; }
return out;
}

/* ==================== 场景：默认值 / 入口 / 5 Tab / 键盘（?console=1 自动打开） ==================== */
async function scDefaults(){
await waitFor(function(){ return window.__console && window.__opening && q('#btnConsole'); }, 'boot');
await sleep(900);
T.snaps.autoOpen = {console: window.__console.debug(), expanded: q('#btnConsole').getAttribute('aria-expanded'), drawerOn: !!q('#consoleDrawer.on'), maskOn: !!q('#consoleMask.on'), drawerInBody: q('#consoleDrawer').parentNode === document.body,
headTitle: q('.cs-title') ? q('.cs-title').textContent : '', headSub: q('.cs-subtitle') ? q('.cs-subtitle').textContent : '',
tabs: qa('.cs-tab').map(function(t){ return t.textContent; }), tabKeys: qa('.cs-tab').map(function(t){ return t.getAttribute('data-tab'); }), selected: qa('.cs-tab[aria-selected="true"]').map(function(t){ return t.getAttribute('data-tab'); })};
T.snaps.scenes=qa('.cs-bg').length;
click('.cs-steps .cs-primary');
T.snaps.second=window.__console.debug().tab;
click('.cs-steps .cs-primary');
T.snaps.content = {to: q('#cs-to').value, from: q('#cs-from').value, title: q('#cs-title').value, lines: qa('[data-line-input]').map(function(e){ return e.value; }),
max: [q('#cs-to').getAttribute('maxlength'), q('#cs-from').getAttribute('maxlength'), q('#cs-title').getAttribute('maxlength'), q('[data-line-input]').getAttribute('maxlength')],
counters: [q('#cs-to').parentNode.querySelector('.cs-c').textContent, q('#cs-from').parentNode.querySelector('.cs-c').textContent, q('#cs-title').parentNode.querySelector('.cs-c').textContent, q('[data-line-input]').parentNode.querySelector('.cs-c').textContent],
addDisabled: q('#csAddLine').disabled, delDisabledCount: qa('.cs-x').filter(function(b){ return b.disabled; }).length, resetCopy: q('#csResetCopy') ? q('#csResetCopy').textContent : ''};
/* 正文 3–9 行动态增删：添加空行 → 草稿忽略空行；删掉末行恢复 7 行 */
click('#csAddLine'); await sleep(170);
var lIn2 = qa('[data-line-input]');
T.snaps.lineAdd = {n: lIn2.length, last: lIn2[lIn2.length - 1].value, delDisabled: qa('.cs-x').filter(function(b){ return b.disabled; }).length, addDisabled: q('#csAddLine').disabled, lastCounter: qa('.cs-line .cs-c').pop().textContent, draftLines: (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').lines || []).length};
var xs2 = qa('.cs-x'); click(xs2[xs2.length - 1]); await sleep(170);
var lIn3 = qa('[data-line-input]');
T.snaps.lineDel = {n: lIn3.length, last: lIn3[lIn3.length - 1].value, draftLines: (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').lines || []).length};
/* E：打开中 → 关闭 */
key('e'); await sleep(120);
T.snaps.eClosed = {console: window.__console.debug(), expanded: q('#btnConsole').getAttribute('aria-expanded'), drawerOn: !!q('#consoleDrawer.on')};
/* E：再次打开 → 应回到默认内容 Tab（未改过） */
key('e'); await sleep(120);
T.snaps.eReopen = {console: window.__console.debug(), expanded: q('#btnConsole').getAttribute('aria-expanded'), drawerOn: !!q('#consoleDrawer.on')};
/* 主题 Tab */
click('.cs-tab[data-tab="theme"]'); await sleep(140);
T.snaps.theme = {cards: qa('.cs-theme').length, keys: qa('.cs-theme').map(function(c){ return c.getAttribute('data-theme'); }), sel: qa('.cs-theme.sel').map(function(c){ return c.getAttribute('data-theme'); }),
pressed: qa('.cs-theme[aria-pressed="true"]').map(function(c){ return c.getAttribute('data-theme'); }), lead: q('.cs-lead') ? q('.cs-lead').textContent : '',
finishes: qa('.cs-finishes button').map(b=>b.dataset.finish), thumbs: qa('.cs-theme .csThumb img').length,
names: qa('.cs-tname').map(function(n){ return n.textContent; }), namesVisible: qa('.cs-tname').filter(function(n){ return n.getClientRects().length > 0 && n.getBoundingClientRect().width > 0; }).length,
cols: getComputedStyle(q('.cs-themes')).gridTemplateColumns.split(' ').length, pineBtns: qa('.cs-theme[data-theme="pine"]').map(function(b){ return b.dataset.design + ':' + b.getAttribute('aria-pressed'); }),
drawerW: Math.round(q('#consoleDrawer').getBoundingClientRect().width), drawerPos: getComputedStyle(q('#consoleDrawer')).position, drawerZ: getComputedStyle(q('#consoleDrawer')).zIndex};
/* 照片 Tab（0 张空态） */
click('.cs-tab[data-tab="photos"]'); await sleep(140);
T.snaps.photos = photoUI();
/* 语录 Tab（默认 6 句） */
click('.cs-tab[data-tab="quotes"]'); await sleep(140);
T.snaps.quotes = {storyOn: q('#csStory').getAttribute('aria-checked'), switchMain: q('.cs-switchMain') ? q('.cs-switchMain').textContent : '', switchSub: q('.cs-switchSub') ? q('.cs-switchSub').textContent : '',
count: qa('.cs-q').length, texts: qa('[data-qtext]').map(function(e){ return e.value; }), secs: qa('[data-qsec]').map(function(e){ return e.value; }), selects: qa('[data-qphoto]').map(function(e){ return e.value; }),
opts: qa('[data-qphoto="0"] option').map(function(o){ return o.textContent; }), sum: q('#csQSum') ? q('#csQSum').textContent : '', addDisabled: q('#csAddQuote').disabled, resetQuotes: q('#csResetQuotes') ? q('#csResetQuotes').textContent : '',
secAttrs: (function(){ var e = q('[data-qsec="0"]'); return [e.getAttribute('min'), e.getAttribute('max'), e.getAttribute('step')]; })()};
/* 分享 Tab */
click('.cs-tab[data-tab="share"]'); await sleep(140);
T.snaps.share = {cards: qa('.cs-card').map(function(c){ return [q('.cs-cardT', c) ? q('.cs-cardT', c).textContent : '', q('.cs-cardD', c) ? q('.cs-cardD', c).textContent : '']; }), note: q('#csShareNote') ? q('#csShareNote').textContent : '',
btns: ['#csCardLink', '#csCardExport', '#csResetAll', '#csCopyLink', '#csPreview', '#csShareUrl'].map(function(s){ return (q(s) ? '1' : '0'); })};
/* Esc 关闭 */
key('Escape'); await sleep(120);
T.snaps.escClosed = {console: window.__console.debug(), expanded: q('#btnConsole').getAttribute('aria-expanded'), drawerOn: !!q('#consoleDrawer.on')};
/* 点入口重新打开 */
click('#btnConsole'); await sleep(120);
T.snaps.btnReopen = {open: window.__console.debug().open, tab: q('.cs-tab[aria-selected="true"]').getAttribute('data-tab')};
if(q('.cs-tab[data-tab="content"]')) click('.cs-tab[data-tab="content"]'); await sleep(100);
/* 输入框聚焦时按 E 不应关闭（正常输入 e） */
var to = q('#cs-to'); to.focus(); to.dispatchEvent(new KeyboardEvent('keydown', {key: 'e', bubbles:true, cancelable:true})); await sleep(60);
T.snaps.eInInput = {open: window.__console.debug().open, val: to.value};
/* 点遮罩关闭，不丢草稿 */
setVal(q('#cs-from'), '临时落款'); await sleep(260);
click('#consoleMask'); await sleep(140);
T.snaps.maskClosed = {open: window.__console.debug().open, drawerOn: !!q('#consoleDrawer.on'), draftFrom: window.__console.draft().from, lsFrom: (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').from || '')};
/* 关闭按钮 */
click('#btnConsole'); await sleep(100); click('#csClose'); await sleep(120);
T.snaps.closeBtn = {open: window.__console.debug().open, tabs: window.__console.tabs()};
window.__console.open('theme');
T.snaps.chosenFinish = q('.cs-theme[data-motif="reindeer"] .csThumb').dataset.finish;
click('.cs-theme[data-motif="reindeer"]');

click('#csPreviewStage');
T.snaps.preview = info();
window.__console.open('scene');
click('#csPreviewStage');
T.snaps.home = window.__opening.debug().state;
T.done = true;
}

/* ==================== 场景：?auto=console（自动打开） ==================== */
async function scAutoOpen(){
await waitFor(function(){ return window.__console && window.__opening; }, 'boot');
await waitFor(function(){ var d = window.__console.debug(); return d.open && d.tab === 'scene'; }, 'autoopen', 4000);
await sleep(200);
T.snaps.auto = {console: window.__console.debug(), expanded: q('#btnConsole').getAttribute('aria-expanded'), drawerOn: !!q('#consoleDrawer.on')};
T.done = true;
}

/* ==================== 场景链：编辑 → 主题 → 语录 → reload 保留 → ?reset=1 → URL 显式写回 ==================== */
async function scEdit(){
await waitFor(function(){ return window.__console && window.__opening && window.__console.debug().open; }, 'boot-open');
await sleep(1800);
click('.cs-tab[data-tab="content"]');
T.snaps.reveal0 = {revealed: qa('#cardCopy .pencil-line.revealed').length, total: qa('#cardCopy .pencil-line').length, hint: window.__opening.debug().hintAfterReveal, state: window.__opening.debug().state, toText: (q('#toText') || {}).textContent || ''};
setVal(q('#cs-to'), '小明'); setVal(q('#cs-from'), '小美'); setVal(q('#cs-title'), 'For You');
await sleep(250);
T.snaps.namesOnly = info();
setVal(q('[data-line-input="1"]'), '愿你被世界温柔以待，{to}');
setVal(q('[data-line-input="6"]'), '—— {from} 永远爱你');
await sleep(330);
T.snaps.afterEdit = info();
T.snaps.afterEditCounters = [q('#cs-to').parentNode.querySelector('.cs-c').textContent, q('#cs-title').parentNode.querySelector('.cs-c').textContent, q('[data-line-input="1"]').parentNode.querySelector('.cs-c').textContent];
T.snaps.afterEditReveal = {revealed: qa('#cardCopy .pencil-line.revealed').length, total: qa('#cardCopy .pencil-line').length, hint: window.__opening.debug().hintAfterReveal, state: window.__opening.debug().state, stage: window.__opening.state};
/* 主题 Tab：sakura */
click('.cs-tab[data-tab="theme"]'); await sleep(120);
click('.cs-theme[data-theme="sakura"]'); await sleep(520);
T.snaps.sakura = info();
/* pine + 麋鹿 */
click('.cs-theme[data-theme="pine"]'); await sleep(420);
click('.cs-theme[data-theme="pine"][data-motif="reindeer"]'); await sleep(520);
T.snaps.reindeer = info();
T.snaps.reindeerPills = qa('.cs-theme[data-theme="pine"]').map(function(b){ return b.dataset.design + ':' + b.getAttribute('aria-pressed'); });
/* 回到 sakura（保留 pineMotif=reindeer 在草稿里） */
click('.cs-theme[data-theme="sakura"]'); await sleep(520);
T.snaps.sakura2 = info();
/* 语录 Tab */
click('.cs-tab[data-tab="quotes"]'); await sleep(140);
T.snaps.qDefault = {sum: q('#csQSum').textContent};
setVal(q('[data-qtext="0"]'), '和你一起看的初雪');
var sec = q('[data-qsec="1"]'); sec.focus(); sec.value = '7.5'; sec.dispatchEvent(new Event('input', {bubbles:true}));
await sleep(300);
T.snaps.qEdit = {sum: q('#csQSum') ? q('#csQSum').textContent : '', story: window.__memory.story(), storyEnabled: window.__memory.state().storyEnabled, draft: JSON.parse(localStorage.getItem('xmas-console-v1') || 'null')};
setSel(q('[data-qphoto="0"]'), '2'); await sleep(300);
var dq = JSON.parse(localStorage.getItem('xmas-console-v1') || '{}');
T.snaps.qPhoto = {q0: (dq.quotes || [])[0], q1: (dq.quotes || [])[1]};
/* 故事开关：关 → play 被拒绝；再开 */
click('#csStory'); await sleep(280);
var m = window.__memory, playRet = null;
try{ playRet = m.play({by: 'test'}); }catch(_e){ playRet = 'threw'; }
T.snaps.storyOff = {checked: q('#csStory').getAttribute('aria-checked'), storyEnabled: m.state().storyEnabled, dbgEnabled: m.debug().slideshow.storyEnabled, playRet: playRet, lastReject: m.debug().slideshow.lastReject, state: m.state().slideshow.state, draftStory: (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').settings || {}).story};
click('#csStory'); await sleep(280);
T.snaps.storyOn = {checked: q('#csStory').getAttribute('aria-checked'), storyEnabled: m.state().storyEnabled, draftStory: (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').settings || {}).story};
history.replaceState(null, '', location.pathname + '?test=1&stage=card&auto=console-reloaded');
location.reload();
}
async function scReloaded(){
await waitFor(function(){ return window.__opening && window.__console; }, 'boot');
await sleep(1800);
T.snaps.reloaded = info();
window.__console.open('quotes'); await sleep(160);
T.snaps.reloadedQuoteUI = {photo0: q('[data-qphoto="0"]') ? q('[data-qphoto="0"]').value : null, text0: q('[data-qtext="0"]') ? q('[data-qtext="0"]').value : null, sec1: q('[data-qsec="1"]') ? q('[data-qsec="1"]').value : null, sum: q('#csQSum') ? q('#csQSum').textContent : null, open: window.__console.debug().open, addDisabled: q('#csAddQuote') ? q('#csAddQuote').disabled : null};
await window.__console.reset({photos: false});
await sleep(80);
T.snaps.afterResetApi = info();
T.snaps.afterResetApiLs = localStorage.getItem('xmas-console-v1');
history.replaceState(null, '', location.pathname + '?test=1&stage=card&reset=1&auto=console-after-reset');
location.reload();
}
async function scAfterReset(){
await waitFor(function(){ return window.__opening && window.__console; }, 'boot');
await sleep(1000);
T.snaps.afterReset = info();
T.snaps.afterResetLs = localStorage.getItem('xmas-console-v1');
history.replaceState(null, '', location.pathname + '?test=1&stage=card&to=' + encodeURIComponent('URL小明') + '&from=' + encodeURIComponent('URL小美') + '&theme=lavender&auto=console-url');
location.reload();
}
async function scUrl(){
await waitFor(function(){ return window.__opening && window.__console; }, 'boot');
await sleep(1000);
T.snaps.urlCfg = info();
window.__console.open('theme');
click('.cs-theme[data-theme="frost"]');
await sleep(722);
T.snaps.studioPick = info();
window.__console.open('theme'); await sleep(200);
T.snaps.openedAfterPick = {console: window.__console.debug(), draftTheme: window.__console.draft().theme, draftTo: window.__console.draft().to, selCard: qa('.cs-theme.sel').map(function(c){ return c.getAttribute('data-theme'); })};
window.__console.close();
T.done = true;
}

/* ==================== 场景：照片（注入 3 张 → 排序 → 删除 → 清空二次确认 → 7 张超限 → 非图片 → 拖拽） ==================== */
async function scPhotos(){
await waitFor(function(){ return window.__console && window.__memory && window.__memory.state().ready; }, 'boot');
await sleep(300);
window.__console.open('photos'); await sleep(180);
T.snaps.init = {ui: photoUI(), net: net()};
var fs = [await mkFile('red.jpg', 640, 420, ['#ff8a65', '#5c6bc0', '#ffd54f']), await mkFile('blue.jpg', 480, 640, ['#4fc3f7', '#1a237e', '#b3e5fc']), await mkFile('green.jpg', 720, 360, ['#aed581', '#33691e', '#fff59d'])];
addViaInput(fs);
await waitFor(function(){ return window.__memory.photos().length === 3 && qa('.cs-photo').length === 3; }, 'add3', 25000);
await sleep(250);
var ids = window.__memory.photos().map(function(p){ return p.id; });
T.snaps.added3 = {ui: photoUI(), photos: window.__memory.photos().map(function(p){ return {id: p.id, w: p.w, h: p.h, bytes: p.bytes}; }), net: net(), dbg: window.__memory.debug().memory};
click(q('[data-photo-id="' + ids[0] + '"] [data-move="down"]')); await sleep(350);
T.snaps.moveDown = {order: window.__memory.photos().map(function(p){ return p.id; }), expect: [ids[1], ids[0], ids[2]], uiOrder: qa('.cs-photo').map(function(c){ return c.getAttribute('data-photo-id'); }), seqs: window.__memory.photos().map(function(p){ return p.seq; }), idx: qa('.cs-pidx').map(function(e){ return e.textContent; }), msg: q('#csPhotoMsg') ? q('#csPhotoMsg').textContent : ''};
var dnBtn = q('[data-photo-id="' + ids[0] + '"] [data-move="down"]'); if(dnBtn) T.notes.push('dnDisabledAtLast:' + dnBtn.disabled);
click(q('[data-photo-id="' + ids[0] + '"] [data-move="up"]')); await sleep(350);
T.snaps.moveUp = {order: window.__memory.photos().map(function(p){ return p.id; }), expect: ids};
var id2 = window.__memory.photos()[1].id;
click(q('[data-photo-id="' + id2 + '"] [data-remove]'));
await waitFor(function(){ return window.__memory.photos().length === 2 && qa('.cs-photo').length === 2; }, 'deleted', 12000);
await sleep(200);
T.snaps.deleted = {order: window.__memory.photos().map(function(p){ return p.id; }), count: qa('.cs-photo').length, summary: q('.cs-sum span') ? q('.cs-sum span').textContent : null};
click('#csClearPhotos'); await sleep(100);
T.snaps.clearPrompt = {confirm: !!q('#csClearYes'), countStill: window.__memory.photos().length, text: q('.cs-confirm p') ? q('.cs-confirm p').textContent : ''};
click('#csClearNo'); await sleep(100);
T.snaps.clearCancel = {confirm: !!q('#csClearYes'), count: window.__memory.photos().length};
click('#csClearPhotos'); await sleep(100); click('#csClearYes');
await waitFor(function(){ return window.__memory.photos().length === 0 && q('#csPhotosEmpty'); }, 'cleared', 12000);
await sleep(150);
T.snaps.cleared = {ui: photoUI(), count: window.__memory.photos().length};
var many = [];
for(var i = 0; i < 7; i++) many.push(await mkFile('m' + i + '.jpg', 320 + i * 24, 240 + i * 12, ['#ff7043', i % 2 ? '#26a69a' : '#5c6bc0']));
addViaInput(many);
await waitFor(function(){ return window.__memory.photos().length === 6 && qa('.cs-photo').length === 6; }, 'seven', 30000);
await sleep(300);
T.snaps.seven = {count: window.__memory.photos().length, ui: photoUI()};
addViaInput([new File(['not an image'], 'note.txt', {type: 'text/plain'})]);
await waitFor(function(){ var m = q('#csPhotoMsg'); return m && m.textContent && m.textContent.length > 0; }, 'badmsg', 8000);
await sleep(300);
T.snaps.badFile = {count: window.__memory.photos().length, msg: q('#csPhotoMsg') ? q('#csPhotoMsg').textContent : ''};
var delId = window.__memory.photos()[1].id;
click(q('[data-photo-id="' + delId + '"] [data-remove]')); await sleep(420);
var dropped = await mkFile('drop.jpg', 520, 380, ['#ba68c8', '#ffd54f']);
var dt = new DataTransfer(); dt.items.add(dropped);
var dEl = q('#csDrop');
try{ var dev = new Event('drop', {bubbles:true, cancelable:true}); Object.defineProperty(dev, 'dataTransfer', {value: dt}); dEl.dispatchEvent(dev); }catch(e){ T.notes.push('drag:' + e.message); }
await waitFor(function(){ return window.__memory.photos().length === 6 && qa('.cs-photo').length === 6; }, 'dropadd', 25000);
await sleep(260);
T.snaps.drop = {count: window.__memory.photos().length, uiCount: qa('.cs-photo').length, msg: q('#csPhotoMsg') ? q('#csPhotoMsg').textContent : '', net: net(), lastNames: window.__memory.photos().map(function(p){ return p.name; })};
T.done = true;
}

/* ==================== 场景：分享（链接 / 长链接警告 / 自定义配置再生成 / 导出 HTML） ==================== */
async function buildLongUI(){
window.__console.open('content'); await sleep(160);
var ls = qa('[data-line-input]');
for(var i = 0; i < ls.length; i++) setVal(ls[i], longText(i + 1, 40));
await sleep(60);
for(var k = 0; k < 2; k++){
click('#csAddLine'); await sleep(90);
var ls2 = qa('[data-line-input]'); setVal(ls2[ls2.length - 1], longText(k + 21, 40)); await sleep(60);
}
window.__console.open('quotes'); await sleep(160);
for(var j = 0; j < 6; j++) setVal(qa('[data-qtext]')[j], longText(j + 31, 36));
await sleep(80);
for(var a = 0; a < 6; a++){
var add = q('#csAddQuote'); if(!add || add.disabled) break;
add.click(); await sleep(100);
var qs = qa('[data-qtext]'); setVal(qs[qs.length - 1], longText(a + 41, 36)); await sleep(60);
}
await sleep(280);
T.notes.push('longMeta:lines=' + (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').lines || []).length + ',quotes=' + (JSON.parse(localStorage.getItem('xmas-console-v1') || '{}').quotes || []).length);
}
async function scShare(){
await waitFor(function(){ return window.__console && window.__memory && window.__console.debug().open; }, 'boot-open');
window.__console.open('share'); await sleep(220);
T.snaps.shareInit = {cards: qa('.cs-card').map(function(c){ return [q('.cs-cardT', c) ? q('.cs-cardT', c).textContent : '', q('.cs-cardD', c) ? q('.cs-cardD', c).textContent : '']; }), note: q('#csShareNote') ? q('#csShareNote').textContent : '',
btns: ['#csCardLink', '#csCardExport', '#csResetAll', '#csCopyLink', '#csPreview', '#csShareUrl'].map(function(s){ return (q(s) ? '1' : '0'); })};
/* 长链接：9 行 × 40 字 + 12 句 × 36 字 → 压缩后仍 > 1800 字符，仍允许生成但提示改用导出 HTML */
await buildLongUI();
T.snaps.longDraftMeta = (function(){ var d = JSON.parse(localStorage.getItem('xmas-console-v1') || '{}'); return {lines: (d.lines || []).length, quotes: (d.quotes || []).length}; })();
window.__console.open('share'); await sleep(180);
click('#csCardLink');
await waitFor(function(){ return q('#csShareUrl') && q('#csShareUrl').value.indexOf('#gift=') > 0; }, 'longlink', 10000);
await sleep(320);
var longUrl = q('#csShareUrl').value;
T.snaps.longLink = {len: longUrl.length, base: longUrl.split('#')[0], originBase: location.origin + location.pathname, warn: q('#csShareWarn') ? q('#csShareWarn').textContent : '', msg: q('#csShareMsg') ? q('#csShareMsg').textContent : ''};
/* 重置全部（带二次确认 UI，不勾选照片） */
click('#csResetAll'); await sleep(120);
T.snaps.resetPrompt = {yes: !!q('#csResetYes'), no: !!q('#csResetNo'), photosChk: !!q('#csResetPhotos'), photosChecked: q('#csResetPhotos') ? q('#csResetPhotos').checked : null, text: q('.cs-reset p') ? q('.cs-reset p').textContent : ''};
click('#csResetNo'); await sleep(120);
T.snaps.resetCancel = {prompt: !!q('#csResetYes'), consoleOpen: window.__console.debug().open};
click('#csResetAll'); await sleep(100); click('#csResetYes'); await sleep(300);
T.snaps.resetDone = {open: window.__console.debug().open, draft: window.__console.draft(), info: info(), ls: localStorage.getItem('xmas-console-v1')};
/* 自定义一份小配置（链接测试用）：小明 / 小美 / For You / 第 2 行改写 / sakura / 首句语录改写 */
window.__console.open('content'); await sleep(160);
setVal(q('#cs-to'), '小明'); setVal(q('#cs-from'), '小美'); setVal(q('#cs-title'), 'For You'); setVal(q('[data-line-input="1"]'), '愿你被世界温柔以待，{to}');
await sleep(280);
window.__console.open('theme'); await sleep(140);
click('.cs-theme[data-theme="santa"]');
T.snaps.waxSanta = q('.wax-photo').getAttribute('href');
click('.cs-theme[data-theme="noel"]');
T.snaps.waxNoel = q('.wax-photo').getAttribute('href');
click('.cs-theme[data-theme="sakura"]');

window.__console.open('scene');
click('.cs-bg[data-bg="landing-03"]');
await sleep(520);
window.__console.open('quotes'); await sleep(160); setVal(q('[data-qtext="0"]'), '和你一起看的初雪'); await sleep(320);
window.__console.open('share'); await sleep(160);
click('#csCardLink');
await waitFor(function(){ return q('#csShareUrl') && q('#csShareUrl').value.indexOf('#gift=') > 0; }, 'link', 10000);
await sleep(360);
var link = q('#csShareUrl').value;
T.link = link;
T.snaps.link = {url: link, len: link.length, exactBase: link.indexOf(location.origin + location.pathname + '#gift=') === 0, hasQuery: link.indexOf('?') >= 0, warn: !!q('#csShareWarn'), msg: q('#csShareMsg') ? q('#csShareMsg').textContent : '',
selected: (function(){ var i = q('#csShareUrl'); try{ return i.selectionStart === 0 && i.selectionEnd === i.value.length; }catch(_e){ return false; } })()};
/* 预览只读效果按钮会 window.open（无头下打开新窗口）；只验证存在，不点击以免干扰本页 */
var res2 = await window.__console.shareLink({copy: false});
T.snaps.linkApi = {ok: res2.ok, length: res2.length, long: res2.long, compressed: res2.compressed, sameUrl: res2.url === link, hasGiftPrefix: res2.url.indexOf('#gift=') > 0};
/* 加 2 张照片 → 导出赠送版 HTML */
var f1 = await mkFile('p1.jpg', 900, 600, ['#ffb74d', '#5c6bc0', '#ff7043']);
var f2 = await mkFile('p2.jpg', 600, 900, ['#4db6ac', '#9575cd', '#f06292']);
await window.__memory.addFiles([f1, f2]);
await waitFor(function(){ return window.__memory.photos().length === 2; }, 'add2', 25000);
await sleep(300);
window.__console.open('share'); await sleep(160);
T.snaps.netBeforeExport = net();
var expRet = await window.__console.exportHTML();
await sleep(360);
var le = window.__console.lastExport;
T.exp = le ? {ok: true, filename: le.filename, bytes: le.bytes, photos: le.photos, quality: le.quality, lowered: le.lowered, photoBytes: le.photoBytes, html: le.html} : {ok: false};
T.snaps.export = {ret: {ok: expRet.ok, filename: expRet.filename, bytes: expRet.bytes, photos: expRet.photos, quality: expRet.quality, lowered: expRet.lowered}, msg: q('#csExportMsg') ? q('#csExportMsg').textContent : '', previewBtn: !!q('#csPreviewExport'), open: window.__console.debug().open, tab: window.__console.debug().tab};
T.snaps.finalErr = window.__opening.debug().errors;
T.snaps.net = net();
T.done = true;
}

/* ==================== 截图辅助场景 ==================== */
async function scShotPhotos(){
await waitFor(function(){ return window.__console && window.__memory && window.__memory.state().ready; }, 'boot');
await sleep(500);
var fs = [await mkFile('winter-1.jpg', 720, 480, ['#ff8a65', '#5c6bc0', '#ffd54f']), await mkFile('winter-2.jpg', 480, 640, ['#4fc3f7', '#1a237e', '#b3e5fc']), await mkFile('winter-3.jpg', 720, 420, ['#aed581', '#33691e', '#fff59d'])];
await window.__memory.addFiles(fs);
await waitFor(function(){ return window.__memory.photos().length === 3 && qa('.cs-photo').length === 3; }, 'shot3', 25000);
await sleep(300);
T.done = true;
}
async function scShotShare(){
await waitFor(function(){ return window.__console && window.__console.debug().open; }, 'boot-open');
await sleep(500);
click('#csCardLink');
await waitFor(function(){ return q('#csShareUrl') && q('#csShareUrl').value.indexOf('#gift=') > 0; }, 'shotlink', 10000);
await sleep(500);
T.done = true;
}

/* ==================== 只读场景（#gift= 链接 / ?mode=readonly） ==================== */
async function scRO(){
await waitFor(function(){ return window.__opening && window.__memory; }, 'boot');
await waitFor(function(){ var t = qa('#cardCopy .pencil-line').length; return t > 0 && qa('#cardCopy .pencil-line.revealed').length === t; }, 'roReveal', 12000);
await sleep(450);
var out = {snap: info(), btnConsole: !!q('#btnConsole'), consoleDrawer: !!q('#consoleDrawer'), consoleMask: !!q('#consoleMask'), consoleGlobal: typeof window.__console,
consoleLibTag: (function(){ var s = q('#console-lib'); return !!(s && s.hasAttribute('data-console')); })(), readonlyBar: !!q('#readonlyBar'), bodyClass: document.body.className,
cardActionsDisplay: !!q('#cardActions'), chipsVisible: qa('#cardActions .theme-chip').filter(function(c){ return c.getClientRects().length > 0; }).length,
memPhotosBtnDisplay: getComputedStyle(q('#btnMemoryPhotos')).display, emptyAddDisplay: getComputedStyle(q('#memoryEmptyAdd')).display,
scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth, cardActive: !!(q('#cardStage') && q('#cardStage').classList.contains('active'))};
document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'e', bubbles:true, cancelable:true}));
await sleep(100);
out.afterE = {consoleGlobal: typeof window.__console, drawer: !!q('#consoleDrawer'), btn: !!q('#btnConsole')};
var mb = q('#muteBtn'); if(mb){ mb.click(); out.mutePressed1 = mb.getAttribute('aria-pressed'); mb.click(); out.mutePressed2 = mb.getAttribute('aria-pressed'); out.muteText = mb.textContent; }
var m = window.__memory; out.memBefore = m.state().slideshow.state;
var pr = null; try{ pr = m.play({by: 'test'}); }catch(e){ pr = 'threw'; }
await sleep(500);
out.playRet = pr; out.memAfter = m.state().slideshow.state; out.emptyOn = m.debug().slideshow.emptyOn; out.emptyAddRect = m.debug().slideshow.emptyAddRect;
try{ m.stop(); }catch(e){}
await sleep(120);
out.afterStop = m.state().slideshow.state;
T.ro = out; T.done = true;
}
async function scROMode(){
await waitFor(function(){ return window.__opening && window.__memory; }, 'boot');
await sleep(800);
var bar = q('#readonlyBar');
var out = {snap: info(), barText: bar ? bar.textContent : '', barRole: bar ? bar.getAttribute('role') : null, barCloseBtn: !!(bar && bar.querySelector('button')),
btnConsole: !!q('#btnConsole'), consoleDrawer: !!q('#consoleDrawer'), consoleGlobal: typeof window.__console,
cardActionsDisplay: !!q('#cardActions'), memPhotosBtnDisplay: getComputedStyle(q('#btnMemoryPhotos')).display, emptyAddDisplay: getComputedStyle(q('#memoryEmptyAdd')).display,
cardActive: !!(q('#cardStage') && q('#cardStage').classList.contains('active')), cardReady: !!(q('#cardStage') && q('#cardStage').classList.contains('ready')), cardOpacity: getComputedStyle(q('#cardStage')).opacity,
scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth, bodyClass: document.body.className};
if(bar && bar.querySelector('button')){ bar.querySelector('button').click(); await sleep(60); out.barAfterClose = !!q('#readonlyBar'); }
document.body.dispatchEvent(new KeyboardEvent('keydown', {key: 'e', bubbles:true, cancelable:true}));
await sleep(80);
out.afterE = {consoleGlobal: typeof window.__console, drawer: !!q('#consoleDrawer'), btn: !!q('#btnConsole')};
T.roMode = out; T.done = true;
}

/* ==================== 调度 ==================== */
(async function(){
var auto = '';
try{ auto = new URLSearchParams(location.search).get('auto') || ''; }catch(_e){}
var sc = auto.indexOf('console') === 0 ? auto.slice(7).replace(/^-/, '') : '';
T.scenario = auto;
var map = {'': null, autoopen: scAutoOpen, defaults: scDefaults, edit: scEdit, reloaded: scReloaded, 'after-reset': scAfterReset, url: scUrl, photos: scPhotos, share: scShare,
'shot-photos': scShotPhotos, 'shot-share': scShotShare, ro: scRO, 'ro-mode': scROMode};
if(auto === 'console'){ try{ await scAutoOpen(); }catch(e){ T.errs.push('run:' + String(e && e.stack || e)); } persist(); return; }
var fn = map[sc];
if(!fn){ T.notes.push('unknown-scenario:' + sc); return; }
try{ await fn(); }catch(e){ T.errs.push('run:' + String(e && e.stack || e)); }
persist();
})();
})();
