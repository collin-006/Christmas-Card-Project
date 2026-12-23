"""End-to-end smoke tests. Run pack_studio.py first. The tree case uses Three.js."""
from pathlib import Path
import html
import json
import re
import tempfile
import unittest
from verify_opening import ROOT, OFFLINE_CHROME_FLAGS, Page, _invoke_chrome

SCRIPT = r"""
const $=s=>document.querySelector(s), wait=ms=>new Promise(r=>setTimeout(r,ms));
const probe={errors:[]};
const save=()=>{document.getElementById('result5').textContent=JSON.stringify(probe)};
window.addEventListener('error',e=>{probe.errors.push(e.message);save()});
// Drive IndexedDB and asynchronous image decoding between virtual ticks.
const pump = document.createElement('canvas');
pump.width=pump.height=200;
const until=async fn=>{for(let i=0;i<1400;i++){if(fn())return;if(!window.__treeReady)pump.toDataURL();await wait(60)}throw Error('timeout '+fn)};
window.addEventListener('load',async()=>{
try{
await wait(400);
const op=window.__opening, studio=window.__console, mem=window.__memory;
const book=$('#cardBook');
const click=s=>$(s).click();
const rect=s=>$(s).getBoundingClientRect();
__TEST_BODY__
probe.done=true;
}catch(e){probe.errors.push(e.stack||String(e))}
finally{save()}
});
"""


def sample(body, query='', *, online=False, ms=12000, screenshot=None, source=None, size=(1024, 850)):
    doc = source or (ROOT / 'index.html').read_text()
    # Give CSS animations and rAF a shared deterministic clock in Chrome virtual time.
    head = """<script>const raf=window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame=cb=>['step','animate'].includes(cb.name)
      ?setTimeout(()=>cb(performance.now()),45):raf(cb);
    </script>"""
    doc = doc.replace('<head>', '<head>'+head,1)
    script = '<pre id="result5" data-console hidden></pre><script data-console>' + SCRIPT.replace('__TEST_BODY__',body) + '</script>'
    doc = doc.replace('</body>',script+'</body>')
    with tempfile.TemporaryDirectory() as folder, Page(folder) as server:
        p = Path(folder) / 'index.html'
        p.write_text(doc)
        if not source:
            (p.parent / 'assets').symlink_to(ROOT / 'assets',target_is_directory=True)
        url = (server.url(query) if online and not source else p.as_uri() + '?' + query)
        flags = ['--screenshot='+str(ROOT/'tests/out'/screenshot)] if screenshot else ['--dump-dom']
        r = _invoke_chrome(url,mode_flags=flags,width=size[0],height=size[1],budget_ms=ms,
                           extra_flags=() if online else OFFLINE_CHROME_FLAGS)
        if screenshot:
            return
        hit=re.search(r'<pre id="result5"[^>]*>(.*?)</pre>',r.stdout.decode(),re.S)
        if not hit or not hit[1]:
            raise AssertionError(r.stderr.decode()[-350:])
        result=json.loads(html.unescape(hit[1]))
        if not result.get('done') or result['errors']:
            raise AssertionError(str(result)[:570])
        return result


class StudioTest(unittest.TestCase):
    def test_file_tree_with_network(self):
        r=sample("""
await until(()=>window.__treeReady);
probe.visible=op.state==='tree'&&!!$('#app canvas');
probe.cameraOff=!$('#camPerm').hidden&&!window.__treeBridge.state().cameraOn;
""",'stage=tree',online=True,source=(ROOT/'Christmas-Card-Studio.html').read_text(),ms=44000)
        self.assertTrue(r['visible'] and r['cameraOff'])

    def test_standalone_studio(self):
        # A separate file:// directory without an assets folder or network.
        r = sample("""
document.dispatchEvent(new KeyboardEvent('keydown',{key:'E',bubbles:true}));
await until(()=>studio.debug().open);
const photos=[...document.querySelectorAll('.cs-bg img')];
photos.forEach(pic=>pic.loading='eager');
await until(()=>photos.every(pic=>pic.complete&&pic.naturalWidth>0));
studio.setTab('theme');
photos.push(...document.querySelectorAll('.cs-theme img'),$('#santaTeam'));
await until(()=>photos.every(pic=>pic.complete&&pic.naturalWidth>0));
probe.total=photos.length;
click('.cs-theme[data-design="bouquet"]');
probe.shape=book.dataset.shape;
studio.setTab('share');
click('#csCardExport');
await until(()=>studio.lastExport||$('#csShareErr'));
if(!studio.lastExport)throw Error($('#csShareErr').textContent);
probe.gift=studio.lastExport.html;
""",source=(ROOT/'Christmas-Card-Studio.html').read_text(),ms=135000)
        self.assertEqual(r['total'],20)
        self.assertNotIn('window.__localCardArt={',r['gift'])
        card=sample("""
op.go('card');await wait(1200);
probe.shape=book.dataset.shape;
probe.print=getComputedStyle($('#cardSheet')).getPropertyValue('--print').includes('data:image/webp');
probe.sealed=op.readonly;
""",source=r['gift'])
        self.assertEqual(card,dict(done=True,errors=[],shape=r['shape'],print=True,sealed=True))

    def test_alternate_shapes(self):
        result = sample("""
const list=CardLib.studioDesigns({theme:'sakura'},()=>0);
probe.shapes=[];
for(const d of list){
    op.playSample(d);
    const cover=rect('#cardCover');
    if(book.dataset.shape!==d.shape||book.dataset.design!==d.id||cover.width<=0)throw Error(d.id);
    probe.shapes.push(book.dataset.shape);
    op.endSample();
}
probe.original=book.dataset.design;
""")
        self.assertEqual(len(set(result['shapes'])),10)
        self.assertEqual(result['original'],'wreath')

    def test_file_export(self):
        result = sample("""
await until(()=>mem.state().ready);
studio.open('theme');probe.count=document.querySelectorAll('.cs-theme').length;
probe.selector=!!$('.cs-finishes');
const hover=$('[data-design="sakura"].cs-theme');
hover.dispatchEvent(new PointerEvent('pointerenter'));
await wait(350);probe.sample=$('#cardStage').classList.contains('sample');
probe.closed=!book.classList.contains('cover-open');
await wait(1900);probe.open=book.classList.contains('cover-open');
hover.dispatchEvent(new PointerEvent('pointerleave'));
probe.before=studio.draft().design;
click('.cs-theme[data-design="moon"]');studio.setTab('share');
probe.after=studio.draft().design;
probe.nested=!!$('.cs-card button');
click('#csCardLink');await until(()=>$('#csShareUrl'));
probe.link=(await CardLib.decodeGift($('#csShareUrl').value.split('#gift=')[1])).cfg.design;
const im=document.createElement('canvas');im.width=320;im.height=200;
const bytes=await new Promise(r=>im.toBlob(r,'image/jpeg'));
mem.addFiles([new File([bytes],'sample.jpg',{type:'image/jpeg'})]);
await until(()=>mem.photos().length===1);
studio.open('share');click('#csCardExport');
await until(()=>studio.lastExport||$('#csShareErr'));
if(!studio.lastExport)throw Error($('#csShareErr').textContent);
probe.photos=studio.lastExport.photos;
probe.gift=studio.lastExport.html;
""",ms=135000)
        gift = result.pop('gift')
        self.assertEqual({k:result[k] for k in ('count','selector','nested','before','after','link','photos')},
                         dict(count=10,selector=False,nested=False,before='wreath',after='moon',link='moon',photos=1))
        self.assertTrue(result['sample'] and result['closed'] and result['open'])
        result=sample("""
probe.readonly=op.readonly;
op.go('card');await wait(1200);
probe.design=book.dataset.design;
probe.stripe=!!$('#innerRelief i');
probe.loaded=getComputedStyle($('#cardSheet')).getPropertyValue('--print').includes('data:image/webp');
probe.photo=window.__XMAS_GIFT__.photos.length;
probe.errors.push(...op.debug().errors);
""",source=gift)
        self.assertEqual(result,dict(done=True,errors=[],readonly=True,design='moon',stripe=True,loaded=True,photo=1))

    def test_envelope(self):
        for style in ('moon','aurora'):
            r=sample("""
const cover=rect('#cardCover'), env=rect('.envelope');
probe.hidden=getComputedStyle($('.env-clip')).visibility==='hidden';
probe.inside=cover.width>cover.height&&cover.left>=env.left&&cover.right<=env.right&&
    cover.top>=env.top&&cover.bottom<=env.bottom;
click('#waxSeal');await wait(4900);
probe.upright=op.state==='card'&&book.classList.contains('cover-open');
probe.errors.push(...op.debug().errors);
""",'stage=envelope&design='+style)
            self.assertEqual(r,dict(done=True,errors=[],inside=True,hidden=True,upright=True))

    def test_butterfly_leaves_the_cover(self):
        result=sample("""
const butterfly=$('#coverRelief .moth');
probe.wings=butterfly.querySelectorAll('.wing').length;
click('#waxSeal');
await wait(2360);
probe.sameNode=$('#paperFX .moth')===butterfly;
probe.single=document.querySelectorAll('.moth').length===1;
probe.size=butterfly.offsetWidth;
probe.noSweep=getComputedStyle($('#insideRight'),'::after').animationName==='none';
await wait(4100);op.go('envelope');
probe.restored=!!$('#coverRelief .moth');
""",'stage=envelope&design=lavender')
        self.assertGreater(result.pop('size'),55)
        self.assertEqual(result,dict(done=True,errors=[],wings=2,sameNode=True,single=True,noSweep=True,restored=True))

    def test_sleigh_and_cut(self):
        result=sample("""
const el=$('.fly-sleigh'),anim=el.getAnimations()[0];
anim.pause();anim.currentTime=870;
const start=el.getBoundingClientRect().x;
anim.currentTime=2400;
probe.left=el.getBoundingClientRect().x<start;
for(const id of ['moon','lavender','bouquet']){
    const d=CardLib.DESIGNS.find(d=>d.id===id);
    op.cfg.set({theme:d.theme,design:id});
    const path=s=>decodeURIComponent(getComputedStyle($(s)).maskImage).match(/ d="([^"]+)"/)[1];
    if(path('#cardCover')!==path('#insideLeft'))throw Error('die mismatch '+id);
    if(!$('#innerRelief i'))throw Error('missing inside print '+id);
}
""",'stage=card&design=santa')
        self.assertTrue(result['left'])

    def test_popups(self):
        for d in ('sakura','aurora'):
            r=sample("""
probe.leaves=document.querySelectorAll('#popArt .leaf').length;
probe.visibleTree=!$('#popArt').hidden;
click('#cardStage');await wait(900);
probe.reading=book.classList.contains('reading');
probe.visible=rect('#cardCopy').bottom<innerHeight&&rect('#cardCopy').top>=0;
click('#cardStage');await wait(2100);probe.dust=!!$('#paperDust');
await wait(4200);probe.end=op.state;probe.clean=!$('#paperDust');
op.replayCard();probe.back=op.state;probe.errors.push(...op.debug().errors);
""",'stage=card&design='+d)
            self.assertEqual(r,dict(done=True,errors=[],leaves=5,visibleTree=True,reading=True,visible=True,dust=True,end='tree',clean=True,back='card'))

    def test_tree(self):
        r=sample("""
await until(()=>window.__treeReady);
await until(()=>mem.state().ready);
const c=document.createElement('canvas');
const data=await new Promise(r=>c.toBlob(r,'image/jpeg'));
mem.addFiles([new File([data],'tree.jpg',{type:'image/jpeg'})]);
await until(()=>mem.photos().length===1);
probe.initial=document.body.classList.contains('cinema')&&!$('#camPerm').hidden;
click('#app');
probe.blocked=__treeFinale.state().replay==='idle';
click('#camPermSkip');
probe.skipped=$('#camPerm').hidden&&!__treeBridge.state().modelLoading;
probe.shapes=[0];save();
click('#app');click('#app');
await until(()=>{
const s=__treeFinale.state();
if(s.shape!==probe.shapes.at(-1)){probe.shapes.push(s.shape);save()}
return s.shape===3&&s.replay==='idle';
});
probe.auto=mem.isPlaying();
click('#quickPhotos');await until(()=>mem.isPlaying());
for(const gesture of ['open','fist','open','fist']){
__memStage.testGesture(gesture);click('#app');await wait(280);
}
probe.playing=mem.isPlaying()&&mem.state().slideshow.total===1;
probe.hidden=getComputedStyle($('#textLayer')).display==='none';
click('#memBack');
probe.back=!mem.isPlaying();
probe.errors.push(...op.debug().errors);
""",'stage=tree',online=True,ms=41000,size=(680,620))
        self.assertEqual(r,dict(done=True,errors=[],initial=True,blocked=True,skipped=True,shapes=[0,1,2,3],auto=False,playing=True,hidden=True,back=True))

    def test_camera_denied(self):
        r=sample("""
await until(()=>window.__treeReady);
let n=0;
Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>{
    n++;throw new DOMException('test','NotAllowedError');
}}});
click('#camPermAllow');await wait(180);
probe.requests=n;
probe.donePrompt=$('#camPerm').hidden;
probe.noModel=!__treeBridge.state().modelReady&&!__treeBridge.state().modelLoading;
click('#app');
probe.replay=__treeFinale.state().replay;
""",'stage=tree',online=True,ms=7000)
        self.assertEqual(r,dict(done=True,errors=[],requests=1,donePrompt=True,noModel=True,replay='playing'))


if __name__ == '__main__':
    unittest.main()
