// Run after python3 scripts/pack_studio.py, with Playwright and its WebKit installed.
// Use test-only data and isolated browser profiles. Never activate a real camera.
const {chromium,webkit,devices}=require('playwright');
const {pathToFileURL}=require('node:url');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const out=path.join(root,'tests/out');
const temp=fs.mkdtempSync(path.join(os.tmpdir(),'paper-card-'));
const studio=path.join(temp,'studio.html');
fs.copyFileSync(path.join(root,'Christmas-Card-Studio.html'),studio);

async function test(target,website){
 const apple=target==='webkit';
 const browser=apple?await webkit.launch():await chromium.launch({channel:'chrome'});
 try{
 const p=await browser.newPage({...devices[apple?'iPhone 14':'Pixel 7'],deviceScaleFactor:1,acceptDownloads:true});
 p.setDefaultTimeout(18000);
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message.slice(0,220)));
 await p.addInitScript(()=>{
   window.requestCount=0;
   Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>{
      window.requestCount++;throw new DOMException('test','NotAllowedError');
   }}});
 });
 const shot=label=>p.screenshot({path:path.join(out,target+'-'+label+'.png')});
 const tap=async s=>{
   if(s!=='#waxSeal')return p.locator(s).tap();
   // The envelope bobs continuously, so sample its actual hit point.
   const r=await p.locator(s).boundingBox();
   await p.touchscreen.tap(r.x+r.width/2,r.y+r.height/2);
 };
 const wait=fn=>p.waitForFunction(fn);
 const file=pathToFileURL(studio).href;
 const url=website||file;
 if(!website){
   await p.route('https://**',r=>r.abort());
   await p.goto(url);
   await tap('#btnConsole');
   await tap('#cs-step-theme');
   assert.equal(await p.locator('.cs-theme').count(),10);
   await tap('.cs-theme[data-design=sakura]');
   await tap('#cs-step-share');
   const dl=p.waitForEvent('download');
   await tap('#csCardExport');
   const gift=path.join(temp,target+'-gift.html');
   await (await dl).saveAs(gift);
   console.log(target,'Gift downloaded',fs.statSync(gift).size);
   await p.goto(pathToFileURL(gift).href);
   await tap('#btnOpen');await p.waitForTimeout(1400);await tap('#waxSeal');
   await wait(()=>__opening.state==='card');
   await p.waitForTimeout(1600);
   assert(await p.evaluate(()=>__opening.readonly&&!document.getElementById('popArt').hidden));
   await shot('gift');
   await tap('#cardStage');
   await p.waitForTimeout(900);
   const text=await p.locator('#cardCopy').boundingBox();
   assert(text.y>=0&&text.y+text.height<=p.viewportSize().height);
   console.log(target,'Offline gift opens and zooms',text);
   await p.unroute('https://**');
 }
 await p.goto(url+'?design=aurora&stage=envelope',{waitUntil:'domcontentloaded',timeout:55000});
 await p.waitForTimeout(1400);await tap('#waxSeal');
 await wait(()=>__opening.state==='card');
 await p.waitForTimeout(1100);
 await shot('fir');
 await tap('#cardStage');await p.waitForTimeout(900);
 await shot('read');await tap('#cardStage');
 await p.waitForTimeout(1750);await shot('fold');
 await p.waitForTimeout(2000);await shot('arrival');
 await wait(()=>__opening.state==='tree');
 console.log(target,'Tree',await p.evaluate(()=>({ready:window.__treeReady,canRender:!!document.createElement('canvas').getContext('webgl2'),errors:__opening.debug().errors})),errors);
 await p.locator('#camPermAllow').waitFor({state:'visible'});
 assert.equal(await p.evaluate(()=>window.requestCount),0);
 await p.waitForTimeout(750);
 await shot('permission');
 await tap('#camPermAllow');
 await p.locator('#camPerm').waitFor({state:'hidden'});
 assert.equal(await p.evaluate(()=>window.requestCount),1);
 await p.touchscreen.tap(Math.floor(p.viewportSize().width/2),Math.floor(p.viewportSize().height/2));
 await wait(()=>__treeFinale.state().replay==='playing');
 await shot('touch');
 console.log(target,'Touch playback starts after denial',await p.evaluate(()=>__treeFinale.state()));
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
}
(async()=>{
 try{for(const engine of process.argv[2]?[process.argv[2]]:['webkit','chrome'])await test(engine,process.argv[3]);}
 finally{fs.rmSync(temp,{recursive:true,force:true});}
})().catch(err=>{console.error(err);process.exitCode=1;});
