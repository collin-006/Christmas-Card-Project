/* 第二季 Phase 5 回忆功能测试驱动（由 index.html 的 test-probe 在 ?test=1 且 auto 以 memory 开头时加载；其他情况与生产运行都不会请求本文件）。
   仅当 ?auto=memory* 时生效：
   - 示例照片：跳过专业生图，改用页面 Canvas 程序化生成（渐变 + 几何 + 文字图案的 JPEG/PNG，含竖图 / 超宽 / 大图 / 透明 PNG / 带 EXIF Orientation=6 的 JPEG），
     经隐藏 <input type="file"> 的 DataTransfer 注入，走真实 change → __memory.addFiles 链路；
   - 按 auto 剧本执行并写入 window.__memTest；?memAt=phase:frac[:index] 冻结关键帧，?memDo=ops 跑交互脚本（点击放大 1.25× 并查看完整比例，再点还原 / 下一张 / 空格 / 握拳 / 张手停留 / 冷却 / 返回）；
   ?memDo=zoomtall|zoomwide 定格至放大态（完整比例 fit）供截图 v2-memory-zoom-tall/wide.png；
   ?memSet=side6&memDo=zoomside&memIdx=2 用 6 张布局侧列 16:9 横图放大态截图 v2-memory-zoom-side-wide.png（偏置展位放大不越界）；
   ?memSet=side6&memDo=sideops 依次验证偏置展位放大（6 张侧列 16:9 / 全景、2 张左右列全景 / 16:9、1 张偏右全景）不越出安全区且还原回原位。 */
  (function(){
    const q = new URLSearchParams(location.search);
    const auto = q.get('auto') || '';
    if(auto.indexOf('memory') !== 0) return;
    const MT = window.__memTest = {auto: auto};
    MT.errs = [];
    window.addEventListener('error', function(e){ MT.errs.push(String((e && (e.message || (e.error && e.error.message))) || 'err') + ' @' + ((e && e.lineno) || 0)); });
    window.addEventListener('unhandledrejection', function(e){ MT.errs.push('rej:' + String((e && e.reason && e.reason.message) || (e && e.reason) || '')); });
    let rafN = 0, rafLast = 0, rafGap = 0;   // 诊断：虚拟时间预算下 rAF 实际触发次数 / 最大间隔（毫秒）
    (function(){ const o = window.requestAnimationFrame.bind(window); window.requestAnimationFrame = function(cb){ return o(function(ts){ rafN++; if(rafLast) rafGap = Math.max(rafGap, ts - rafLast); rafLast = ts; return cb(ts); }); }; })();
    const rep = function(k, v){ MT[k] = v; };
    const sleep = function(ms){ return new Promise(function(r){ setTimeout(r, ms); }); };
    /* 等待条件成立；timeout 为「无进展」上限：传入 progress() 时，每次 progress 取值变化都会重置计时（高负载下逐张导入
       可持续进行而不被固定虚拟时间误判超时），真正卡死（无任何进展）才会记入 MT.timeouts。 */
    async function waitFor(fn, timeout, label, progress){
      const lim = timeout || 8000;
      let t0 = performance.now(), last = progress ? String(progress()) : null;
      while(performance.now() - t0 < lim){
        try{ const v = fn(); if(v) return v; }catch(_e){}
        if(progress){
          let pv; try{ pv = String(progress()); }catch(_e){ pv = last; }
          if(pv !== last){ last = pv; t0 = performance.now(); }
        }
        await sleep(60);
      }
      (MT.timeouts = MT.timeouts || []).push(String(label || 'wait'));
      return null;
    }
    function mulberry32(seed){
      let a = seed >>> 0;
      return function(){ a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
    }
    /* 程序化照片：渐变 + 色盘 + 噪声纹理 + 文字。style='large' 叠加密颗粒噪声，保证 0.82 质量压缩后 > 600KB，触发 0.78 重试。 */
    function paint(w, h, style){
      const c = document.createElement('canvas'); c.width = w; c.height = h;
      const x = c.getContext('2d');
      if(style === 'transparent'){
        x.clearRect(0, 0, w, h);
        const g = x.createRadialGradient(w * 0.5, h * 0.45, 10, w * 0.5, h * 0.5, w * 0.5);
        g.addColorStop(0, 'rgba(255,210,122,0.95)'); g.addColorStop(0.55, 'rgba(226,74,74,0.85)'); g.addColorStop(1, 'rgba(31,107,67,0.10)');
        x.fillStyle = g; x.beginPath(); x.arc(w * 0.5, h * 0.5, w * 0.42, 0, Math.PI * 2); x.fill();
        x.fillStyle = 'rgba(255,255,255,0.92)'; x.textAlign = 'center'; x.textBaseline = 'middle';
        x.font = 'bold ' + Math.round(w * 0.12) + 'px "Songti SC",serif'; x.fillText('透明', w * 0.5, h * 0.55);
        return c;
      }
      const hue = ({portrait: 205, wide: 160, large: 280, exif: 30, normal: 345, extra: 95, land: 60})[style] || 20;
      const g = x.createLinearGradient(0, 0, w, h);
      g.addColorStop(0, 'hsl(' + hue + ',62%,24%)'); g.addColorStop(0.5, 'hsl(' + ((hue + 40) % 360) + ',58%,52%)'); g.addColorStop(1, 'hsl(' + ((hue + 80) % 360) + ',64%,30%)');
      x.fillStyle = g; x.fillRect(0, 0, w, h);
      const r = mulberry32(0xC0FFEE + hue);
      for(let i = 0; i < 26; i++){
        x.fillStyle = 'hsla(' + Math.round(r() * 360) + ',' + Math.round(55 + r() * 35) + '%,' + Math.round(40 + r() * 45) + '%,' + (0.35 + r() * 0.5).toFixed(2) + ')';
        const cx = r() * w, cy = r() * h, rad = (0.03 + r() * 0.16) * Math.min(w, h);
        x.beginPath(); x.arc(cx, cy, rad, 0, Math.PI * 2); x.fill();
      }
      if(style === 'large'){           // 高频噪声贴图（256 平铺）：JPEG 0.82 仍 >600KB
        const tile = document.createElement('canvas'); tile.width = tile.height = 256;
        const tx = tile.getContext('2d');
        const img = tx.createImageData(256, 256);
        const rn = mulberry32(0x5EED01);
        for(let i = 0; i < img.data.length; i += 4){
          img.data[i] = Math.floor(rn() * 256); img.data[i + 1] = Math.floor(rn() * 256); img.data[i + 2] = Math.floor(rn() * 256); img.data[i + 3] = 255;
        }
        tx.putImageData(img, 0, 0);
        x.save();
        x.globalAlpha = 0.9;
        x.fillStyle = x.createPattern(tile, 'repeat');
        x.fillRect(0, 0, w, h);
        x.restore();
      }
      x.fillStyle = 'rgba(255,248,230,0.92)'; x.textAlign = 'center'; x.textBaseline = 'middle';
      x.font = 'bold ' + Math.round(Math.min(w, h) * 0.14) + 'px "Songti SC",serif';
      x.fillText(style.toUpperCase(), w * 0.5, h * 0.5);
      x.font = 'bold ' + Math.round(Math.min(w, h) * 0.06) + 'px serif';
      x.fillText(w + '×' + h, w * 0.5, h * 0.5 + Math.min(w, h) * 0.11);
      return c;
    }
    function toBlob(c, type, qual){ return new Promise(function(res){ c.toBlob(function(b){ res(b); }, type, qual); }); }
    /* 在 SOI 后插入 APP1 Exif（Orientation=6：顺时针 90° 校正） */
    async function exifOrientation6(blob){
      const buf = new Uint8Array(await blob.arrayBuffer());
      const tiff = [0x49,0x49,0x2A,0x00, 0x08,0x00,0x00,0x00, 0x01,0x00, 0x12,0x01, 0x03,0x00, 0x01,0x00,0x00,0x00, 0x06,0x00,0x00,0x00, 0x00,0x00,0x00,0x00];
      const exif = [0x45,0x78,0x69,0x66,0x00,0x00].concat(tiff);
      const len = exif.length + 2;
      const app1 = [0xFF,0xE1,(len >> 8) & 0xff,len & 0xff].concat(exif);
      const out = new Uint8Array(2 + app1.length + (buf.length - 2));
      out.set(buf.subarray(0, 2), 0); out.set(app1, 2); out.set(buf.subarray(2), 2 + app1.length);
      return new Blob([out], {type: 'image/jpeg'});
    }
    async function fixtures(){
      const out = {};
      let b = await toBlob(paint(900, 1600, 'portrait'), 'image/jpeg', 0.9);
      out.portrait = new File([b], 'portrait-900x1600.jpg', {type: 'image/jpeg'});
      b = await toBlob(paint(3000, 800, 'wide'), 'image/jpeg', 0.9);
      out.wide = new File([b], 'wide-3000x800.jpg', {type: 'image/jpeg'});
      b = await toBlob(paint(4000, 3000, 'large'), 'image/jpeg', 0.92);
      out.large = new File([b], 'large-4000x3000.jpg', {type: 'image/jpeg'});
      b = await toBlob(paint(600, 600, 'transparent'), 'image/png');
      out.png = new File([b], 'transparent-600.png', {type: 'image/png'});
      b = await toBlob(paint(1600, 900, 'exif'), 'image/jpeg', 0.9);
      b = await exifOrientation6(b);
      out.exif = new File([b], 'exif-orientation-6.jpg', {type: 'image/jpeg'});
      b = await toBlob(paint(1200, 900, 'normal'), 'image/jpeg', 0.9);
      out.normal = new File([b], 'normal-1200x900.jpg', {type: 'image/jpeg'});
      b = await toBlob(paint(1600, 900, 'land'), 'image/jpeg', 0.9);
      out.land16 = new File([b], 'land-1600x900.jpg', {type: 'image/jpeg'});
      out.txt = new File(['not an image'], 'note.txt', {type: 'text/plain'});
      return out;
    }
    async function extraSeventh(){
      const b = await toBlob(paint(640, 480, 'extra'), 'image/jpeg', 0.9);
      return new File([b], 'seventh-640x480.jpg', {type: 'image/jpeg'});
    }
    function inject(files){
      const input = document.getElementById('memoryFile');
      const dt = new DataTransfer();
      for(const f of files) dt.items.add(f);
      input.files = dt.files;
      input.dispatchEvent(new Event('change', {bubbles: true}));
      MT.injected = (MT.injected || 0) + files.length;
    }
    function dbg(){ try{ return window.__memory.debug(); }catch(_e){ return null; } }
    function mem(){ const d = dbg(); return d ? d.memory : {}; }
    function ss(){ const d = dbg(); return d ? d.slideshow : {}; }
    function items(){ return (mem().items || []).map(function(i){ return {id:i.id,w:i.w,h:i.h,aspect:i.aspect,bytes:i.bytes,thumbBytes:i.thumbBytes,hasThumb:i.hasThumb,thumbW:i.thumbW,thumbH:i.thumbH,srcW:i.srcW,srcH:i.srcH,quality:i.quality,retried:i.retried,type:i.type,name:i.name}; }); }
    function snap(){ return {count: mem().count, items: items(), lastMessage: mem().lastMessage, lastMessages: mem().lastMessages || [], net: mem().net, state: window.__memory.state(), story: window.__memory.story()}; }
    /* 字体探针：document.fonts.check + 计算字体 + 生僻字回退渲染（与楷体/宋体回退栈逐像素一致、与黑体 sans 不同） */
    function fontProbe(){
      const pick = function(sel){
        const el = document.querySelector(sel);
        if(!el) return null;
        const cs = getComputedStyle(el);
        return {ff: cs.fontFamily, fs: cs.fontSize, weight: cs.fontWeight, text: String(el.textContent || '').slice(0, 24), cls: el.className};
      };
      const JOY = '"Christmas Joy"';
      const FALL = '"Kaiti SC","STKaiti","KaiTi","Songti SC",serif';
      const SANS = '"PingFang SC","Microsoft YaHei",sans-serif';
      const glyph = function(font, ch){
        const c = document.createElement('canvas'); c.width = 64; c.height = 64;
        const cx = c.getContext('2d', {willReadFrequently: true});
        cx.font = '40px ' + font; cx.fillStyle = '#fff'; cx.textAlign = 'center'; cx.textBaseline = 'middle';
        cx.fillText(ch, 32, 32);
        return cx.getImageData(0, 0, 64, 64).data;
      };
      const diff = function(a, b){ let s = 0, ink = 0; for(let i = 0; i < a.length; i += 4){ s += Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]) + Math.abs(a[i + 3] - b[i + 3]); ink += a[i + 3]; } return {d: s, ink: ink}; };
      const stack = JOY + ',' + FALL;
      const rareJoy = glyph(stack, '龘'), rareFall = glyph(FALL, '龘'), rareSans = glyph(SANS, '龘');
      const covJoy = glyph(stack, '圣'), covFall = glyph(FALL, '圣');
      const joyVar = getComputedStyle(document.documentElement).getPropertyValue('--joy').trim();
      const faces = [];
      try{ document.fonts.forEach(function(f){ faces.push({family: String(f.family || '').replace(/^["']|["']$/g, ''), status: f.status}); }); }catch(_e){}
      return {
        checkJoy: !!(document.fonts && document.fonts.check && document.fonts.check('20px "Christmas Joy"')),
        checkFlow: !!(document.fonts && document.fonts.check && document.fonts.check('20px "Christmas Flow"')),
        joyVar: joyVar,
        rareJoyVsFallback: diff(rareJoy, rareFall),
        rareJoyVsSans: diff(rareJoy, rareSans),
        coveredJoyVsFallback: diff(covJoy, covFall),
        coveredJoyVsSans: diff(covJoy, glyph(SANS, '圣')),
        faces: faces,
        el: {
          wishZh: pick('#wishZh'),
          tl1: pick('#tl1'),
          tl3: pick('#tl3'),
          tl4: pick('#tl4'),
          tl5: pick('#tl5'),
          memLabel: pick('#memLabel'),
          memCap: pick('#memCaptionInner'),
          memKicker: pick('#memKicker'),
          status: pick('#status')
        }
      };
    }
    /* 播放用照片集：默认 6 张（与 importSix 相同）；?memSet=side6 为「侧列 16:9 + 侧列全景」的 6 张排布
       [竖图, 4:3, 16:9, 1:1, EXIF 竖图, 超宽全景]（index2=右上 16:9、index5=右下全景），?memSet=side2 为 [超宽全景, 16:9]（左右列）。 */
    async function importPlaySet(){
      const sid = q.get('memSet') || '';
      if(!sid){ await importSix(); return; }      /* 默认路径与旧行为完全一致（只生成一次 fixtures） */
      const fx = await fixtures();
      let files;
      if(sid === 'side6') files = [fx.portrait, fx.normal, fx.land16, fx.png, fx.exif, fx.wide];
      else if(sid === 'side2') files = [fx.wide, fx.land16];
      else throw new Error('unknown memSet:' + sid);
      inject(files);
      await waitFor(function(){ return mem().count === files.length && mem().importing === 0; }, 55000, 'importSet', function(){ return mem().count + '|' + mem().importing; });
    }
    function stageReady(){ try{ return !!(window.__memStage && window.__memStage.ready); }catch(_e){ return false; } }
    async function importSix(){
      const fx = await fixtures();
      inject([fx.portrait, fx.wide, fx.large, fx.png, fx.exif, fx.normal, fx.txt]);
      await waitFor(function(){ return mem().count === 6 && mem().importing === 0; }, 45000, 'import6', function(){ return mem().count + '|' + mem().importing; });
      return fx;
    }
    async function playWithFreeze(){
      await waitFor(function(){ return mem().count > 0; }, 20000, 'prePlay', function(){ return mem().count + '|' + mem().importing; });
      /* 先等 3D 舞台就绪（__memStage.ready）再 play：重负载下 Three.js 模块 / WebGL 初始化可能晚于照片导入，
         若此时 play() 会在 5s（或 treeReady+600ms）后落到 domCards 回退，定格帧就不是 3D 舞台了（高压下偶发） */
      await waitFor(function(){ return !!(window.__memStage && window.__memStage.ready); }, 45000, 'stageReady', function(){ return 'tree:' + (!!window.__treeReady) + '|stage:' + (!!window.__memStage); });
      const ok = window.__memory.play({by: 'driver'});
      rep('playOk', ok);
      const ma = q.get('memAt');
      if(ma === 'done'){
        await waitFor(function(){ const s = ss(); return s.state === 'IDLE' && (s.trace || []).filter(function(t){ return t.s === 'EXHIBIT'; }).length >= 6; }, 120000, 'done');
        rep('done', true);
        return;
      }
      if(ma){
        const p = ma.split(':');
        window.__memory.freezeAt(p[0], parseFloat(p[1] || '0.5'), p.length > 2 ? parseInt(p[2], 10) : -1);
      }
      /* 让虚拟时间以 16ms 步进（与 rAF 同节拍），避免待机快进导致 3D 舞台的逐帧 dt 累积落后于状态机 */
      setInterval(function(){ MT.rafN = rafN; MT.rafGap = Math.round(rafGap); }, 16);
      const ops = q.get('memDo');
      if(ops) await opsScript();
    }
    async function opsScript(){
      /* 交互脚本：全部用「条件等待」而不是固定 sleep —— 无头 Chrome 虚拟时间下 rAF 稀疏（约每 100–300ms 一帧），
         固定 sleep 可能在两帧之间就结束；条件等待跨帧读取真实状态，结论稳定。 */
      const L = function(){ const s = ss(), g = (dbg() || {}).stage || {}; return {state: s.state, index: s.index, zoom: !!s.zoom, zoomFit: s.zoomFit || '', entityZoom: s.entityZoom, progress: s.progress, capShown: (s.caption || {}).shown, label: s.label, total: s.total, hotspot: s.hotspot, caption: (s.caption || {}).rect, stage: {entityFit: g.entityFit, entityAspect: g.entityAspect, entityRect: g.entityRect, texCrop: g.texCrop, frameScale: g.frameScale, frameVisible: g.frameVisible, shadowVisible: g.shadowVisible, slot: g.slot}}; };
      const waitState = function(st, idx, timeout){ return waitFor(function(){ const s = ss(); return s.state === st && s.index === idx; }, timeout || 12000, 'state:' + st + ':' + idx); };
      const hit = document.getElementById('memHit');
      const gx = function(){ return ((dbg() || {}).stage) || {}; };
      const zIn = function(idx){ return function(){ const s = ss(), g = gx(); return s.zoom === true && s.zoomFit === 'full' && s.entityZoom >= 1.24 && (g.entityFit || 0) >= 0.995 && s.index === idx; }; };
      const zOut = function(){ return function(){ const s = ss(), g = gx(); return s.entityZoom <= 1.01 && !s.zoom && s.zoomFit === 'cover' && (g.entityFit || 0) <= 0.02; }; };
      const zMode = q.get('memDo');
      const zoomCycle = async function(tag, idx){
        /* 一次完整「停留 → 点击放大（完整比例）→ 再点还原（cover）」并记录三段快照 */
        await waitFor(function(){ const s = ss(), g = gx(); return s.state === 'EXHIBIT' && s.index === idx && s.hotspot && g.frameVisible === true && g.shadowVisible === true && (g.entityFit || 0) <= 0.02 && (g.entityAspect || 0) > 0.3; }, 8000, tag + 'Ready');
        await sleep(140);
        rep(tag + 'Before', L());
        hit.click();
        await waitFor(zIn(idx), 8000, tag + 'In');
        await sleep(90);
        rep(tag + 'In', L());
        hit.click();
        await waitFor(zOut(), 8000, tag + 'Out');
        await sleep(80);
        rep(tag + 'Out', L());
        await sleep(90);
      };
      if(zMode === 'zoomtall' || zMode === 'zoomwide' || zMode === 'zoomside'){
        /* 放大态截图：真实时间下进入停留 → 点击放大 → 等完整比例 fit 收敛 → freezeAt 定格（wt() 在 frozen 下保持 1.25） */
        const idx = zMode === 'zoomwide' ? 1 : zMode === 'zoomside' ? parseInt(q.get('memIdx') || '2', 10) : 0;
        await waitState('EXHIBIT', idx, 60000); await sleep(120);
        hit.click();
        const ok = await waitFor(zIn(idx), 12000, 'zoomShotIn');
        window.__memory.freezeAt('dwell', 0.6, idx);
        await waitFor(function(){ return ss().frozen === true; }, 20000, 'zoomShotFreeze');
        await sleep(160);
        rep('zoomShot', L()); rep('zoomShotOk', !!ok);
        return;
      }
      if(zMode === 'sideops'){
        /* 偏置展位放大不越界：6 张侧列（index2 右上 16:9、index5 右下全景）→ 2 张左右列（全景 / 16:9）→ 1 张偏右全景 */
        const goTo = async function(idx){
          const t0 = performance.now();
          while(performance.now() - t0 < 30000){
            const s = ss();
            if(s.state === 'EXHIBIT' && s.index === idx) return true;
            if(s.state === 'IDLE') return false;
            if(s.state === 'EXHIBIT' && s.index < idx) document.getElementById('memNext').click();
            await sleep(70);
          }
          return false;
        };
        const stopBack = async function(tag){
          document.getElementById('memBack').click();
          const bk = await waitFor(function(){ return ss().state === 'IDLE'; }, 6000, tag + 'Back');
          rep(tag + 'BackOk', !!bk);
          await waitFor(function(){ return ss().cooldownRemaining === 0; }, 9000, tag + 'Cool');
        };
        await waitState('EXHIBIT', 0, 16000);
        for(const k of [2, 5]){
          const okGo = await goTo(k); rep('side6Go' + k, okGo);
          await zoomCycle('side6i' + k, k);
        }
        await stopBack('side6');
        await window.__memory.clear(); await sleep(350);
        const fx = await fixtures();
        inject([fx.wide, fx.land16]);
        await waitFor(function(){ return mem().count === 2 && mem().importing === 0; }, 25000, 'side2Import', function(){ return mem().count + '|' + mem().importing; });
        rep('side2Play', window.__memory.play({by: 'side'}));
        await waitState('EXHIBIT', 0, 20000);
        await zoomCycle('side2i0', 0);
        await goTo(1); await zoomCycle('side2i1', 1);
        await stopBack('side2');
        await window.__memory.clear(); await sleep(350);
        inject([fx.wide]);
        await waitFor(function(){ return mem().count === 1 && mem().importing === 0; }, 25000, 'oneWideImport', function(){ return mem().count + '|' + mem().importing; });
        rep('oneWidePlay', window.__memory.play({by: 'side'}));
        await waitState('EXHIBIT', 0, 20000);
        await zoomCycle('oneWide', 0);
        await stopBack('oneWide');
        return;
      }
      await waitState('EXHIBIT', 0, 14000);
      /* 等这一帧的舞台实体真的显示（cover 态：entityAspect>0、金框/投影可见、UV 已裁切）再记录基准，避免取到切帧首帧的空态 */
      await waitFor(function(){ const s = ss(), g = gx(); return s.state === 'EXHIBIT' && s.index === 0 && s.hotspot && (g.entityAspect || 0) > 0.3 && g.frameVisible === true && g.shadowVisible === true && g.texCrop && g.texCrop.ry < 0.9; }, 6000, 'exhibit0Ready');
      await sleep(120);
      rep('zoomBefore', L());
      hit.click();
      await waitFor(zIn(0), 8000, 'zoomIn');
      await sleep(90);
      rep('zoomIn', L());
      hit.click();
      await waitFor(zOut(), 8000, 'zoomOut');
      await sleep(60);
      rep('zoomOut', L());
      await sleep(90);
      document.getElementById('memNext').click();
      await waitFor(function(){ return ss().state === 'RETURNING'; }, 4000, 'nextBtn');
      rep('afterNextBtn', L());
      await waitState('EXHIBIT', 1, 12000);
      await waitFor(function(){ const s = ss(), g = gx(); return s.state === 'EXHIBIT' && s.index === 1 && s.hotspot && (g.entityAspect || 0) > 0.95 && g.frameVisible === true && g.shadowVisible === true && g.texCrop && g.texCrop.rx < 0.5; }, 6000, 'exhibit1Ready');
      await sleep(120);
      rep('zoomWideBefore', L());
      hit.click();
      await waitFor(zIn(1), 8000, 'zoomWideIn');
      await sleep(90);
      rep('zoomWideIn', L());
      hit.click();
      await waitFor(zOut(), 8000, 'zoomWideOut');
      await sleep(60);
      rep('zoomWideOut', L());
      await sleep(90);
      window.dispatchEvent(new KeyboardEvent('keydown', {key: ' ', code: 'Space', bubbles: true}));
      await sleep(120); rep('afterSpace', L());
      await waitState('EXHIBIT', 2, 12000); await sleep(260);
      rep('label3of6', ss().label); rep('labelEl', document.getElementById('memLabel').textContent);
      rep('caption', ss().caption); rep('hotspot', ss().hotspot);
      window.__memStage.testGesture('fist');
      const fistOk = await waitFor(function(){ return ss().state === 'IDLE'; }, 5000, 'fistStop');
      rep('fistStopped', !!fistOk); rep('afterFist', L());
      window.__memStage.testGesture(null); await sleep(150);
      const r1 = window.__memory.play({by: 'ops'}); rep('replayRejected', r1); rep('replayRejectedState', ss().state); rep('replayRejectedReason', ss().lastReject);
      await waitFor(function(){ return ss().cooldownRemaining === 0; }, 7000, 'cool');
      window.__memStage.testGesture('open');
      await waitFor(function(){ return (ss().ops || []).indexOf('open:start') >= 0; }, 3000, 'openSeen');
      rep('holdEarly', ss().state); rep('holdEarlyCool', ss().cooldownRemaining);
      const hs = await waitFor(function(){ const s = ss().state; return s === 'RELEASING' || s === 'EXHIBIT'; }, 6000, 'holdStart');
      rep('holdStarted', !!hs); rep('afterHold', L());
      window.__memStage.testGesture(null);
      await waitState('EXHIBIT', 0, 16000); await sleep(200);
      document.getElementById('memBack').click();
      const bk = await waitFor(function(){ return ss().state === 'IDLE'; }, 4000, 'back');
      rep('backOk', !!bk); rep('afterBack', L()); rep('cooldown', ss().cooldownRemaining);
      const r2 = window.__memory.play({by: 'ops'}); rep('cooldownRejected', r2); rep('cooldownRejectReason', ss().lastReject); rep('cooldownRejectState', ss().state);
    }
    /* 拖拽模拟：DataTransfer + DragEvent（dragenter 高亮 → drop 仅接受 image/*） */
    async function dragTest(){
      const d = {};
      const fx = await fixtures();
      const mk = function(files){ const dt = new DataTransfer(); for(const f of files) dt.items.add(f); return dt; };
      const fire = function(type, dt){ const ev = new DragEvent(type, {bubbles: true, cancelable: true, dataTransfer: dt}); window.dispatchEvent(ev); return ev; };
      d.enter = (function(){ fire('dragenter', mk([fx.normal])); return document.body.classList.contains('mem-drag'); })();
      const before = mem().count;
      fire('drop', mk([fx.txt]));
      await sleep(400);
      d.dropTxtCount = mem().count; d.dropTxtRejected = mem().count === before; d.dropTxtMsg = mem().lastMessage; d.dropTxtDragCleared = !document.body.classList.contains('mem-drag');
      fire('drop', mk([fx.normal]));
      await waitFor(function(){ return mem().count === before + 1 && mem().importing === 0; }, 12000, 'dropImg');
      d.dropImgCount = mem().count;
      await window.__memory.clear();
      await waitFor(function(){ return mem().count === 0 && mem().importing === 0; }, 4000, 'dropClear');
      d.afterClear = mem().count;
      return d;
    }
    if(q.get('memHud') === '1'){        // 调试 HUD（仅 ?memHud=1）：把状态机/舞台时钟画在页面上，便于对照截图排查
      const hud = document.createElement('pre');
      hud.style.cssText = 'position:fixed;left:8px;top:8px;z-index:99;margin:0;padding:6px 8px;background:rgba(0,0,0,.72);color:#ffe9b0;font:14px/1.35 monospace;white-space:pre;pointer-events:none';
      document.body.appendChild(hud);
      setInterval(function(){
        const d = dbg(); if(!d) return; const s = d.slideshow, g = d.stage || {};
        hud.textContent = JSON.stringify({s: s.state, i: s.index, pr: s.progress, frz: s.frozen, m: g.mode, el: g.el, tau: g.tau, extT: g.extT, cv: g.cloudVisible, ev: g.entityVisible, eo: g.entityOpacity});
      }, 80);
    }
    /* 0 张照片空态：?auto=memory 由页面真实入口自行触发；轮询抓「空态放映中」的证据点（纸签可见 / 逐句显现 / 无粒子聚合）。
       必须在 await document.fonts.ready 之前启动：高负载下字体就绪可能晚于 500ms 的自动放映起点，晚启动会错过证据窗口。 */
    async function emptyPoll(){
      const seen = {mid: null, polls: 0, startAt: Math.round(performance.now())};
      const empty = document.getElementById('memoryEmpty');
      const t0 = performance.now();
      while(performance.now() - t0 < 12000){
        const s = ss(); seen.polls++;
        const lines = Array.prototype.slice.call(document.querySelectorAll('#memLines .mem-line'));
        const lit = lines.filter(function(l){ return l.classList.contains('on'); }).length;
        if(s.state === 'EXHIBIT' && s.mode === 'empty' && s.emptyOn && lit >= 2){
          const d = dbg() || {}, st = d.stage || {};
          seen.mid = {
            state: s.state, index: s.index, total: s.total, mode: s.mode, emptyOn: !!s.emptyOn, emptyAddRect: s.emptyAddRect,
            label: s.label, particles: s.particles, domCards: !!s.domCards, reduced: !!s.reduced, cloudVisible: !!st.cloudVisible,
            entityVisible: !!st.entityVisible, trace: (s.trace || []).slice(), ops: (s.ops || []).slice(),
            paperOn: !!(empty && empty.classList.contains('on')), lineCount: lines.length,
            shownLines: lines.filter(function(l){ return l.classList.contains('on'); }).length,
            curLines: lines.filter(function(l){ return l.classList.contains('cur'); }).length,
            lineTexts: lines.map(function(l){ return String(l.textContent || ''); }),
            paperFont: lines[0] ? getComputedStyle(lines[0]).fontFamily : '',
            kicker: String((document.getElementById('memKicker') || {}).textContent || ''),
            addText: String((document.getElementById('memoryEmptyAdd') || {}).textContent || ''),
            storyCount: (d.story || []).length
          };
          break;
        }
        await sleep(40);
      }
      seen.endAt = Math.round(performance.now());
      rep('emptySeen', seen);
    }
    (async function run(){
      try{
        if(auto === 'memory') await emptyPoll();
        try{ if(document.fonts && document.fonts.ready) await document.fonts.ready; }catch(_e){}
        rep('font', fontProbe());
        if(auto === 'memory-facts'){
          await importSix();
          rep('afterSix', snap());
          inject([await extraSeventh()]);
          await sleep(900);
          rep('afterSeventh', snap());
          const huge = new File([new Uint8Array(16777217)], 'huge-17mb.jpg', {type: 'image/jpeg'});
          inject([huge]);
          await sleep(600);
          rep('afterHuge', snap());
          await window.__memory.clear();
          await sleep(350);
          rep('afterClear', snap());
          rep('drop', await dragTest());
          rep('final', snap());
        } else if(auto === 'memory-reload-import'){
          await importSix();
          rep('afterSix', snap());
          rep('beforeReload', mem().count);
          try{ sessionStorage.setItem('__memBeforeReload', JSON.stringify({count: mem().count, items: items()})); }catch(_e){}
          history.replaceState(null, '', location.pathname + '?stage=tree&test=1&auto=memory-reloaded');
          location.reload();
        } else if(auto === 'memory-reloaded'){
          try{ rep('beforeReload', JSON.parse(sessionStorage.getItem('__memBeforeReload') || 'null')); }catch(_e){}
          await waitFor(function(){ const m = mem(); return m.ready && m.restored && m.count === 6; }, 12000, 'restored');
          rep('reloaded', snap());
          const ids = mem().items.map(function(i){ return i.id; });
          await window.__memory.remove(ids[1]);
          await sleep(350);
          rep('afterRemove', snap());
          await window.__memory.clear();
          await sleep(350);
          rep('afterClear', snap());
          rep('drop', await dragTest());
          rep('final', snap());
        } else if(auto === 'memory-fixtures'){
          await importSix();
          await waitFor(function(){ return mem().importing === 0; }, 5000, 'imp0');
          rep('afterSix', mem().count);
          inject([await extraSeventh()]);
          await sleep(900);
          rep('afterSeventh', mem().count); rep('afterSeventhMsg', mem().lastMessage);
          const ids = mem().items.map(function(i){ return i.id; });
          await window.__memory.remove(ids[1]);
          await sleep(350); rep('afterRemove', mem().count);
          await window.__memory.clear();
          await sleep(350); rep('afterClear', mem().count);
        } else if(auto === 'memory-fixtures-reload'){
          await importSix();
          await sleep(500);
          rep('beforeReload', mem().count);
          history.replaceState(null, '', location.pathname + '?stage=tree&test=1');
          location.reload();
        } else if(auto === 'memory-fixtures-play'){
          await importPlaySet();
          await playWithFreeze();
        } else if(auto === 'memory-one-play'){
          const fx = await fixtures();
          inject([fx.portrait]);
          await waitFor(function(){ return mem().count === 1 && mem().importing === 0; }, 15000, 'import1');
          await playWithFreeze();
        } else if(auto === 'memory-reduced-play'){
          const fx = await fixtures();
          inject([fx.portrait, fx.normal]);
          await waitFor(function(){ return mem().count === 2 && mem().importing === 0; }, 15000, 'import2');
          rep('playOk', window.__memory.play({by: 'driver'}));
          { const maR = q.get('memAt'); if(maR){ const pr = maR.split(':'); window.__memory.freezeAt(pr[0], parseFloat(pr[1] || '0.5'), pr.length > 2 ? parseInt(pr[2], 10) : -1); } }
          /* 降级 DOM 卡片路径按真实虚拟时间推进（rAF 稀疏时墙钟快慢不定），用条件轮询抓「首张 EXHIBIT 中段」与「第二张 EXHIBIT」两个证据点：
             卡片是否可见（#memCard.on）、图片 blob、配文文本/字体、粒子数 0、无 3D 云/实体。 */
          const seen = {first: null, second: null, domBase: null, domZoomIn: null, domZoomOut: null, polls: 0};
          const card = document.getElementById('memCard'), img = document.getElementById('memRImg'), cap = document.getElementById('memRCap'), rcard = document.getElementById('memRCard');
          const rectOf = function(el){ if(!el) return null; try{ const r = el.getBoundingClientRect(); return {x: Math.round(r.left * 10) / 10, y: Math.round(r.top * 10) / 10, w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10}; }catch(_e){ return null; } };
          const domShot = function(s){ return {state: s.state, index: s.index, zoom: !!s.zoom, zoomFit: s.zoomFit || '', entityZoom: s.entityZoom, domCards: !!s.domCards, cardOn: !!(card && card.classList.contains('on')), cardZoom: !!(rcard && rcard.classList.contains('zoom')), imgRect: rectOf(img), cardRect: rectOf(rcard), imgW: img ? img.width : 0, imgH: img ? img.height : 0, natW: img ? img.naturalWidth : 0, natH: img ? img.naturalHeight : 0, fit: img ? getComputedStyle(img).objectFit : '', cursor: rcard ? getComputedStyle(rcard).cursor : ''}; };
          const t0 = performance.now();
          while(performance.now() - t0 < 40000){
            const s = ss(); seen.polls++;
            if(!seen.first && s.state === 'EXHIBIT' && s.index === 0){
              const st = (dbg() || {}).stage || {};
              seen.first = {
                state: s.state, index: s.index, total: s.total, progress: s.progress, domCards: s.domCards, reduced: s.reduced,
                particles: s.particles, label: s.label, mode: s.mode, cloudVisible: !!st.cloudVisible, entityVisible: !!st.entityVisible,
                cardOn: !!(card && card.classList.contains('on')), cardDisplay: card ? getComputedStyle(card).display : '',
                capText: cap ? String(cap.textContent || '') : '', capFont: cap ? getComputedStyle(cap).fontFamily : '',
                imgSrc: img ? String(img.getAttribute('src') || '').slice(0, 5) : '', imgW: img ? img.width : 0, imgH: img ? img.height : 0,
                imgRect: rectOf(img), cardRect: rectOf(rcard), cardZoom: !!(rcard && rcard.classList.contains('zoom')),
                trace: (s.trace || []).slice()
              };
              /* DOM 卡片路径点击放大：完整比例（object-fit contain 无裁切）放大 ~1.25×，再点还原 */
              seen.domBase = domShot(ss());
              if(rcard) rcard.click();
              let tz = performance.now();
              while(performance.now() - tz < 4000 && !(ss().zoom === true && ss().zoomFit === 'full')) await sleep(30);
              await sleep(120);
              seen.domZoomIn = domShot(ss());
              if(rcard) rcard.click();
              tz = performance.now();
              while(performance.now() - tz < 4000 && ss().zoom !== false) await sleep(30);
              await sleep(120);
              seen.domZoomOut = domShot(ss());
            }
            if(seen.first && !seen.second && s.state === 'EXHIBIT' && s.index === 1){
              seen.second = {state: s.state, index: s.index, total: s.total, label: s.label, progress: s.progress,
                capText: cap ? String(cap.textContent || '') : '', cardOn: !!(card && card.classList.contains('on')), particles: s.particles, domCards: s.domCards};
              break;
            }
            await sleep(50);
          }
          rep('reducedSeen', seen);
        } else if(auto === 'memory-seconds'){
          /* ?storySeconds= 覆盖每张停留秒数（3–8 夹取）；setSeconds() 覆盖与复位 */
          const b = await toBlob(paint(900, 1600, 'portrait'), 'image/jpeg', 0.9);
          inject([new File([b], 'portrait-900x1600.jpg', {type: 'image/jpeg'})]);
          await waitFor(function(){ return mem().count === 1 && mem().importing === 0; }, 45000, 'importSec', function(){ return mem().count + '|' + mem().importing; });
          rep('story', window.__memory.story());
          window.__memory.setSeconds(7); rep('story7', window.__memory.story());
          window.__memory.setSeconds(2); rep('story2', window.__memory.story());
          window.__memory.setSeconds(null); rep('storyReset', window.__memory.story());
        } else if(auto === 'memory-concurrent'){
          /* 并发导入：同一时刻两路真实 change（各 4 张）+ 未串行 await 的两路 addFiles（各 2 张）；若无名额预留会突破 6 张上限 */
          const fx = await fixtures();
          inject([fx.portrait, fx.wide, fx.large, fx.normal]);
          inject([fx.portrait, fx.normal, fx.exif, fx.png]);
          const p2 = Promise.all([window.__memory.addFiles([fx.exif, fx.wide]), window.__memory.addFiles([fx.png, fx.normal])]);
          rep('injected0', MT.injected || 0);
          const r2 = await p2;
          await waitFor(function(){ return mem().importing === 0; }, 25000, 'concImport');
          await sleep(900);
          /* 并发收尾后再顺序追加第 7 张：不依赖并发完成顺序，确定性地断言「已满」中文提示；allMessages 为 4 路消息的累计，不会被最后完成者覆盖 */
          const f7 = await window.__memory.addFiles([fx.exif]);
          rep('conc', {count: mem().count, items: items(), lastMessage: mem().lastMessage, lastMessages: mem().lastMessages || [], allMessages: (mem().allMessages || []).slice(), net: mem().net, state: window.__memory.state(),
            fullTry: {count: mem().count, added: ((f7 && f7.added) || []).length, rejected: ((f7 && f7.rejected) || []).map(function(t){ return {name: t.name, code: t.code, message: t.message}; }), messages: (f7 && f7.messages) || []},
            extra: {added: (r2[0].added || []).length + (r2[1].added || []).length, rejected: (r2[0].rejected || []).length + (r2[1].rejected || []).length, messages: (r2[0].messages || []).concat(r2[1].messages || [])}});
        } else if(auto === 'memory-nogpu'){
          /* 无 WebGL / Three 离线（主树模块未运行、__memStage 不存在）：回忆仍须能播放 —— 由 memory-lib 自持驱动，
             约 5s 后切 DOM 静态卡片（拍立得 + 配文）走到 EXHIBIT 并最终回到 IDLE */
          const b = await toBlob(paint(900, 1600, 'portrait'), 'image/jpeg', 0.9);
          inject([new File([b], 'portrait-900x1600.jpg', {type: 'image/jpeg'})]);
          await waitFor(function(){ return mem().count === 1 && mem().importing === 0; }, 45000, 'importGpu', function(){ return mem().count + '|' + mem().importing; });
          rep('playAt', Math.round(performance.now()));
          rep('playOk', window.__memory.play({by: 'driver'}));
          const ma = q.get('memAt');
          if(ma){ const pp = ma.split(':'); window.__memory.freezeAt(pp[0], parseFloat(pp[1] || '0.5'), pp.length > 2 ? parseInt(pp[2], 10) : -1); }
          const seen = {first: null, done: null, polls: 0, playAt: Math.round(performance.now())};
          const card = document.getElementById('memCard'), img = document.getElementById('memRImg'), cap = document.getElementById('memRCap'), lab = document.getElementById('memLabel');
          const rectOf = function(el){ if(!el) return null; try{ const r = el.getBoundingClientRect(); return {x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height)}; }catch(_e){ return null; } };
          const t0 = performance.now();
          const capture = function(s){
            return {
              state: s.state, index: s.index, total: s.total, mode: s.mode, domCards: !!s.domCards, reduced: !!s.reduced,
              particles: s.particles, label: s.label, selfDriven: s.selfDriven, hasStage: null != s.stage, frozen: !!s.frozen, progress: s.progress,
              stageReady: !!(window.__memStage && window.__memStage.ready),
              cardOn: card.classList.contains('on'), cardDisplay: getComputedStyle(card).display, cardRect: rectOf(card),
              imgSrc: img ? String(img.getAttribute('src') || '').slice(0, 5) : '', imgW: img ? img.width : 0, imgH: img ? img.height : 0,
              imgAspect: img && img.height ? Math.round(1e3 * img.width / img.height) / 1e3 : 0, imgRect: rectOf(img),
              capText: cap ? String(cap.textContent || '') : '', capFont: cap ? getComputedStyle(cap).fontFamily : '',
              capOn: !!(cap && cap.classList.contains('on')), capRect: rectOf(cap), labelEl: lab ? String(lab.textContent || '') : '',
              playing: document.body.classList.contains('mem-playing'),
              fallbackHidden: !(function(){ var el = document.getElementById('treeFallback'); if(!el) return true; var cs = getComputedStyle(el); return cs.display !== 'none' && cs.visibility !== 'hidden' && cs.opacity !== '0'; })(),
              at: Math.round(performance.now()), trace: (s.trace || []).slice()
            };
          };
          while(performance.now() - t0 < 45000){
            const s = ss(); seen.polls++;
            if(s.state === 'EXHIBIT' && s.index === 0 && card && card.classList.contains('on')){
              /* 定格模式：首次命中往往早于 freezeAt 生效（frozen=false/progress=1），待定格生效后再覆写为定格证据帧 */
              if(!seen.first || (s.frozen && !seen.first.frozen)) seen.first = capture(s);
            }
            if(seen.first && s.state === 'IDLE'){
              seen.done = {state: s.state, index: s.index, total: s.total, label: s.label, cardOn: !!(card && card.classList.contains('on')),
                selfDriven: s.selfDriven, at: Math.round(performance.now()),
                trace: (s.trace || []).map(function(e){ return e.s + ':' + e.i; })};
              break;
            }
            if(seen.first && s.frozen) break;      /* 定格截图模式：证据已取到即可结束，不必等回 IDLE */
            await sleep(60);
          }
          rep('nogpuSeen', seen);
        }
      }catch(err){ MT.error = String((err && err.stack) || err); }
    })();
  })();
