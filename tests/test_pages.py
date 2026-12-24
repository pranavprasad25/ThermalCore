"""Run the GitHub Pages examples in a real browser without fetching dependencies."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import csv
import re
import shutil
import subprocess
import threading
import pytest

PAGES = Path(__file__).resolve().parents[1] / "docs"
CHROME = shutil.which("chrome") or shutil.which("google-chrome")
if not CHROME:
    CHROME = next((str(p) for p in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    ) if p.exists()), None)

CHECK = """
<!doctype html><meta charset="utf-8">
<body><iframe width="1366" height="900" src="index.html"></iframe>
<script>
const frame = document.querySelector('iframe');
frame.onload = async () => {
  const d = frame.contentDocument;
  const $ = s => d.querySelector(s);
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const assert = (pass, what) => { if (!pass) throw Error(what); };
  try {
    await d.fonts.ready;
    assert(d.fonts.check('16px Geist') && [...d.fonts].some(face=>face.status==='loaded'), 'Font loading');
    assert($('.primary').getAttribute('href')===$('.closing .primary').getAttribute('href'),'Same ZIP');
    for(const link of d.querySelectorAll('a[href^="#"]')) {
      assert(d.getElementById(link.hash.slice(1)), 'Anchor '+link.hash);
    }
    for (const width of [320,360,375,390,414,488,489,520,600,768,840,841,860,911,1000,1001,1024,1181,1231,1366,1550]) {
      frame.width = width;
      await wait(90);
      const viewport = d.documentElement.clientWidth;
      assert(d.documentElement.scrollWidth <= viewport + 1, 'Overflow '+width);
      for (const sel of ['.probe','.primary','.filemeta','.plot.cool','.wordmark','#elapsed','.bar','.preview-link','.processors','.tray-panel','.closing .primary','.signature','.trace','#status']) {
        const b = $(sel).getBoundingClientRect();
        assert(b.right <= viewport + 1 && b.left>=0, sel+' out of bounds at '+width);
      }
      const panel=$('.tray-panel');
      const rows=[...panel.querySelectorAll('li')];
      assert(rows.length===16 && rows.every(row=>row.scrollWidth<=row.clientWidth+1),'Core row overflow '+width);
      assert(panel.scrollWidth<=panel.clientWidth+1,'Panel overflow '+width);
      const handoff=$('.try-handoff').getBoundingClientRect();
      assert(handoff.bottom<panel.getBoundingClientRect().top && rows[7].getBoundingClientRect().bottom-handoff.top<500,'Keep the changed cores near the control '+width);
      if(width<=840) {
        assert($('.watch').getBoundingClientRect().top>=panel.getBoundingClientRect().bottom,'Replay after panel '+width);
      }
      for(const mode of [1,0]) {
        d.querySelectorAll('.processors button')[mode].click();
        for(const moved of [true,false]) {
          $('.try-handoff').click();
          assert(Boolean($('.tray-rows .target'))===moved && $('.tctl').hidden===(mode===0),'Sample type '+width);
          assert(rows.every(row=>row.scrollWidth<=row.clientWidth+1) && panel.scrollWidth<=panel.clientWidth+1,'Sample overflow '+width);
        }
      }
      const cta = $('.primary');
      assert(cta.getBoundingClientRect().bottom<680 && cta.scrollWidth<=cta.clientWidth+1, 'Download '+width);
      const watch=$('.watch');
      assert(watch.hash===(width<=840?'#replay':'#recording') && watch.getBoundingClientRect().right<=viewport,'Replay link '+width);
      if (width>840) {
        const menu=$('#navigation').getBoundingClientRect();
        assert(menu.left>$('.wordmark').getBoundingClientRect().right && menu.right<$('.tools').getBoundingClientRect().left,'Header overlap '+width);
      }
      if (width <= 840) {
        $('#menu').click();
        const menuBox = $('#menu').getBoundingClientRect();
        const logo = $('.wordmark').getBoundingClientRect();
        assert(menuBox.top <= logo.bottom && menuBox.bottom >= logo.top, 'Menu alignment '+width);
        assert($('#navigation').getBoundingClientRect().width > viewport * .75, 'Mobile links '+width);
        $('#menu').click();
      }
      if (width===390) {
        $('#menu').click();
        assert($('#menu').getAttribute('aria-expanded')==='true' && $('main').inert, 'Mobile menu');
        assert(d.activeElement===$('#navigation a'), 'Menu focus');
        d.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
        assert(!d.body.classList.contains('nav-open') && d.activeElement===$('#menu'), 'Close menu');
        $('#menu').click();
        $('a[href="#recording"]').click();
        assert(!$('main').inert && $('#menu').getAttribute('aria-expanded')==='false','Navigation');
        frame.contentWindow.scrollTo({top:0,behavior:'instant'});
        $('.verify summary').click();
        assert($('.verify').open && d.documentElement.scrollWidth<=viewport+1, 'Checksum on mobile');
        $('.verify summary').click();
      }
      assert($('h1').offsetHeight < parseFloat(getComputedStyle($('h1')).lineHeight)*2.5, 'Headline wraps '+width);
    }
    const chips=d.querySelectorAll('.processors button');
    assert($('.preview-link').hash==='#preview' && !$('.try-handoff').hidden,'Preview entry');
    assert($('.tray-rows .source').textContent.includes('88.0 °C') && $('.tctl').hidden,'Intel before');
    $('.try-handoff').click();
    assert($('.tray-rows .target').textContent.includes('#7') && $('.handoff-log').textContent.includes('core 5 to core 7'),'Confirmed handoff');
    chips[1].click();
    assert(!$('.tctl').hidden && $('.tray-rows .degrees').hidden && $('.tray-status').textContent.includes('load 42%'),'Ryzen after');
    $('.try-handoff').click();
    assert(!$('.tray-rows .target') && !$('.tray-rows .source') && $('.tray-rows .kind').textContent==='Uniform','Ryzen before');
    chips[0].click();
    assert($('.tray-rows .source .usage').textContent==='89%' && !$('.tray-rows .degrees').hidden && $('.tctl').hidden,'Reset preview');
    const reduce = frame.contentWindow.matchMedia('(prefers-reduced-motion: reduce)').matches;
    assert($('#scatter').hidden===reduce, 'OS motion');
    if (!reduce) $('#motion-toggle').click();
    assert($('#scatter').hidden, 'Reduce motion');
    $('#enable-motion').click();
    const canvas = $('.board canvas');
    const data = canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
    assert(data.filter((v,i)=> i%4===3 && v>0).length > 35000, 'Blank canvas');
    assert(!$('#scatter').hidden, 'Scatter disabled');
    assert(canvas.getAttribute('aria-valuenow')==='5' && $('.probe b').textContent==='88 °C','Hottest core');
    $('#next-core').click();
    assert(canvas.getAttribute('aria-valuenow')==='6' && $('.probe b').textContent==='80 °C','Core advance');
    canvas.dispatchEvent(new KeyboardEvent('keydown',{key:'End'}));
    assert(canvas.getAttribute('aria-valuenow')==='15','Keyboard inspect');
    $('#prev-core').click();
    assert(canvas.getAttribute('aria-valuenow')==='14','Previous core');
    canvas.dispatchEvent(new PointerEvent('pointermove',{clientX:canvas.getBoundingClientRect().left+canvas.clientWidth*.486,
      clientY:canvas.getBoundingClientRect().top+canvas.clientHeight*.327,pointerType:'mouse'}));
    assert(canvas.getAttribute('aria-valuenow')==='5', 'Inspect by coordinates');
    $('#scatter').click();
    assert($('.disturbed'), 'Scatter did not respond');
    const stage = $('.assembly');
    const range = () => Number(stage.dataset.separation);
    const screen = frame.contentWindow;
    const scroll = async (el,y) => {
      const bounds=el.getBoundingClientRect();
      const target=screen.scrollY+bounds.top-y;
      screen.scrollTo({top:target,behavior:'instant'});
      screen.dispatchEvent(new Event('scroll'));
      await wait(120);
    };
    assert(!$('#model-hint') && !stage.hasAttribute('role') && $('#explode').hidden,'No drag UI');
    for (const section of ['.hero','.preview','.record','.inside','.guide','.faq','.closing']) {
      assert($(section+' .word'),'Word motion in '+section);
    }
    assert(!Array.from(d.querySelectorAll('main .word')).some(el=>el.textContent==='.'),'Orphan punctuation');
    const chart=$('.trace');
    const modes=d.querySelectorAll('.sensors button');
    modes[1].click();
    assert($('#per-core').hidden && !$('#whole-cpu').hidden && modes[1].getAttribute('aria-pressed')==='true','CPU sensor');
    modes[0].click();
    assert(!$('#per-core').hidden && $('#whole-cpu').hidden && modes[0].getAttribute('aria-pressed')==='true','Per-core sensors');
    for (const width of [1366,390]) {
      // Flush the resized frame before sampling the new sticky offsets.
      frame.width=width;
      assert(screen.innerWidth === width, 'Frame resize');
      screen.dispatchEvent(new Event('resize'));
      await wait(100);
      const figure=$('.drawing');
      const top=parseFloat(stage.style.top);
      const travel=parseFloat(figure.style.getPropertyValue('--travel'));
      assert(travel>180 && top>70,'Scroll space');
      await scroll(figure,top+travel*.15);
      assert(range()===0 && stage.classList.contains('ready'),'Closed '+width+' pose '+range()+' rect '+figure.getBoundingClientRect().top+' top '+top+'/'+stage.style.top+' travel '+travel+' scroll '+screen.scrollY);
      await scroll(figure,top-travel*.35);
      assert(range()>35 && range()<65,'Midpoint '+width+' at '+range()+' rect '+figure.getBoundingClientRect().top+' top '+stage.style.top+' scroll '+screen.scrollY+' travel '+travel);
      const before=range();
      stage.dispatchEvent(new PointerEvent('pointermove',{bubbles:true,pointerType:'mouse',clientX:1,clientY:1}));
      await wait(70);
      assert(range()===before,'Pointer over assembly changed the pose');
      await scroll(figure,top-travel*.94);
      assert($('#per-core li:last-child.current-step') && $('#whole-cpu li:last-child.current-step'),'Last step '+width);
      assert(range()===100 && Math.abs(stage.getBoundingClientRect().top-top)<3,'Open '+width);
      await scroll(figure,top+travel*.2);
      assert(range()===0,'Reverse '+width);
      assert($('.playback').getBoundingClientRect().right < $('.samples summary').getBoundingClientRect().left,'Player controls overlap');
    }
    $('#motion-toggle').click();
    assert(!$('#explode').hidden && range()===0,'Reduced motion');
    $('#explode').click();
    await scroll($('.drawing'),200);
    assert(range()===100,'Manual control');
    $('#enable-motion').click();
    await scroll($('.signature'),300);
    const mark=$('.signature');
    const glyphs=mark.querySelectorAll('text');
    const bounds=mark.getBoundingClientRect();
    assert(glyphs.length===11 && mark.textContent==='ThermalCore','Footer');
    mark.dispatchEvent(new PointerEvent('pointermove',{
      clientX:bounds.left+bounds.width*.5,clientY:bounds.top+bounds.height*.5
    }));
    await wait(100);
    assert(Number(glyphs[5].style.fontWeight)>730 && Number(glyphs[0].style.fontWeight)<500,'Local boldness '+glyphs[5].style.fontWeight);
    mark.dispatchEvent(new PointerEvent('pointerleave'));
    await wait(100);
    assert(Number(glyphs[5].style.fontWeight)===420,'Reset weight');
    assert(chart.querySelector('#source-area').getAttribute('d').includes('L600'),'Area fill');
    assert(!$('#gravity, #playground, .wipe, .blueprint'),'Retired interactions');
    $('#play').click();
    assert($('.running') && $('#elapsed').textContent==='0.00 s','Player');
    $('#play').click();
    assert(!$('.running'), 'Pause');
    const input = $('#seek');
    const seek = i => { input.value=i; input.dispatchEvent(new Event('input')); };
    seek(5);
    assert($('#status').textContent.includes('Moved to CPU 4') && $('#first').textContent==='57.5 °C', 'Handoff');
    seek(6);
    assert($('#first').textContent==='50.5 °C' && $('#second').textContent==='59.5 °C', 'Sample');
    $('#load').click();
    assert($('#first').textContent==='27%' && $('#second').textContent==='49%', 'Switch measurement');
    $('#handoff').click();
    assert($('#first').textContent==='43%' && $('#second').textContent==='18%', 'Jump to move');
    $('#temperature').click();
    assert($('#elapsed').textContent==='5.51 s' && $('#first').textContent==='57.5 °C', 'Retain timestamp');
    $('#rate').click();
    assert($('#rate').textContent==='2×','Playback speed');
    seek(10);
    assert($('#elapsed').textContent==='11.02 s', 'Last reading');
    $('.samples summary').click();
    assert($('.samples').open && d.querySelectorAll('tbody tr').length===11,'Raw data');
    const picker=$('.file-check input');
    const fileTest=async file=>{
      const transfer=new DataTransfer();
      transfer.items.add(file);
      picker.files=transfer.files;
      picker.dispatchEvent(new Event('change'));
      // Chrome advances timers in virtual time while Web Crypto uses a real worker.
      // Yield actual event-loop turns and wait for the checker to update its result.
      const panel=$('.file-check');
      const turns=new MessageChannel();
      try {
        for (let n=0; n<20000; n++) {
          if (panel.dataset.result) return panel.dataset.result;
          await new Promise(done=>{
            turns.port1.onmessage=done;
            turns.port2.postMessage(null);
          });
        }
        throw Error('File check unfinished: '+panel.querySelector('output').textContent);
      } finally {
        turns.port1.close();
        turns.port2.close();
      }
    };
    assert(await fileTest(new File(['other bytes'],'pack.zip'))==='mismatch','Detect wrong archive');
    const response=await fetch($('.primary').getAttribute('href'));
    assert(response.ok,'Release download '+response.status);
    const dataZip=await response.blob();
    assert(await fileTest(new File([dataZip],'download.zip'))==='match','Verify release');
    $('.more').click();
    assert($('#thresholds').open, 'Deep link');
    assert($('.primary').getAttribute('href').startsWith('packs/'), 'Download link');
    document.body.innerText='Pages smoke passed';
  } catch(e) { document.body.innerText = 'Failed: '+e.stack; }
};
</script>
"""


@pytest.mark.skipif(not CHROME, reason="Requires Chrome or Edge")
def test_pages_in_chrome(tmp_path):
    site = tmp_path / "site"
    site.mkdir()
    shutil.copytree(PAGES / "monitor", site / "monitor")
    shutil.copy(PAGES / "index.html", site)
    (site / "packs").mkdir()
    pack = re.search(r'class="primary" href="(packs/[^"]+)"', (PAGES / "index.html").read_text(encoding="utf8"))[1]
    shutil.copy(PAGES / pack, site / pack)
    (site / "check.html").write_text(CHECK, encoding="utf-8")
    handler = partial(SimpleHTTPRequestHandler, directory=site)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run([
                CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                "--window-size=1800,1100", "--virtual-time-budget=10500",
                f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom",
                f"http://127.0.0.1:{server.server_port}/check.html"
            ], capture_output=True, text=True, encoding="utf8", errors="replace", timeout=60)
            assert result.returncode == 0, result.stderr[-500:]
            assert "<body>Pages smoke passed</body>" in result.stdout, result.stdout[:500]
        finally:
            server.shutdown()
            thread.join()


def test_replay_matches_recording():
    trace = PAGES.parent / "examples/traces/windows-i7-13620h-migration.csv"
    with trace.open(encoding="utf8", newline="") as stream:
        # Use the move event when two readings share a timestamp.
        samples = {row['elapsed_s']: row for row in csv.DictReader(stream)}
    cols = ('elapsed_s', 'observed_cpu', 'channel_1_C', 'channel_2_C', 'channel_1_load_pct', 'channel_2_load_pct')
    expected = [[float(row[key]) for key in cols] for row in samples.values()]
    html = (PAGES / 'index.html').read_text(encoding="utf8")
    rows = html.split('<tbody>')[1].split('</tbody>')[0]
    assert [list(map(float, re.findall(r'<td>(.*?)</td>', row)))
            for row in re.findall(r'<tr>(.*?)</tr>', rows)] == expected


def test_release_refreshes_both_downloads(tmp_path, monkeypatch):
    import importlib.util
    import json

    spec = importlib.util.spec_from_file_location("release_packs", PAGES.parent / 'windows/packs.py')
    packs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packs)
    copies = tmp_path / "docs"
    (copies / "packs").mkdir(parents=True)
    shutil.copy(PAGES / "index.html", copies)
    monkeypatch.setattr(packs, 'ROOT', tmp_path)
    monkeypatch.setattr(packs, 'PACKS', copies / 'packs')
    monkeypatch.setattr(packs, 'CATALOG', copies / 'packs/catalog.json')
    catalog = json.loads((PAGES / 'packs/catalog.json').read_text(encoding='utf8'))
    packs.render(catalog)
    assert (copies / 'index.html').read_text(encoding='utf8') == (PAGES / 'index.html').read_text(encoding='utf8')
    new = dict(catalog['packs'][-1], file='next.zip', number=100, sha256='a'*64)
    catalog['packs'].append(new)
    packs.render(catalog)
    html = (copies / 'index.html').read_text(encoding='utf8')
    assert html.count('class="primary" href="packs/next.zip"') == 2
    assert new['sha256'] in html



@pytest.mark.skipif(not CHROME, reason="Requires Chrome or Edge")
def test_check_screens(tmp_path, capsys):
    import sys

    site = tmp_path / "preview"
    site.mkdir()
    shutil.copytree(PAGES / "monitor", site / "monitor")
    shutil.copy(PAGES / "index.html", site)
    shutil.copy(PAGES / "security.html", site)
    (site / "pack.html").write_text("""<!doctype html><body><img src="review.png">
    <script>const img = document.querySelector('img');
    img.onload = () => {
      const c = document.createElement('canvas');
      const scale = Number(location.search.slice(1));
      c.width = img.width*scale;
      c.height = img.height*scale;
      c.getContext('2d').drawImage(img,0,0,c.width,c.height);
      document.body.innerText = c.toDataURL('image/jpeg',img.width===1200 ? .84 : .78);
    };</script></body>""", encoding="utf8")
    (site / "review.html").write_text("""<!doctype html><style>
    body {margin:0; background:#444}iframe {border:none;display:block} .phone {display:flex;gap:4px;}
    </style><body>
    <script>
    const mobile = location.search.includes('mobile');
    if(mobile) document.body.className='phone';
    for(const id of ['app','ryzen','lab']) {
      const frame=document.createElement('iframe');
      frame.width=mobile?375:1180;
      frame.height=mobile?1300:850;
      frame.src='index.html';
      frame.onload=()=>setTimeout(()=>{
        const d=frame.contentDocument;
        d.querySelector('#enable-motion').click();
        d.activeElement.blur();
        if(id==='ryzen') d.querySelectorAll('.processors button')[1].click();
        if(id==='ryzen'||(mobile && id==='app')) d.querySelector('.try-handoff').click();
        const w=frame.contentWindow;
        const target=d.querySelector(id==='footer'?'footer':id==='hero'?'.hero':id==='lab'?'#recording':'#preview');
        const top=target.getBoundingClientRect().top;
        const position=id==='model'?top-parseFloat(d.querySelector('.assembly').style.top)+parseFloat(target.style.getPropertyValue('--travel'))*.90:top-78;
        w.scrollTo({top:position,behavior:'instant'});
        if(id==='footer'){
          const mark=d.querySelector('.signature');
          const r=mark.getBoundingClientRect();
          mark.dispatchEvent(new PointerEvent('pointermove',{clientX:r.left+r.width*.66,clientY:r.top+r.height/2}));
        }
      },240);
      document.body.append(frame);
    }
    </script></body>""", encoding="utf8")
    handler = partial(SimpleHTTPRequestHandler, directory=site)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def snap(label, name, w, h, zoom):
            path = tmp_path / (label+'.png')
            subprocess.run([CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                            "--hide-scrollbars", f"--window-size={w},{h}", "--force-device-scale-factor=1",
                            "--virtual-time-budget=3200", f"--user-data-dir={tmp_path / 'snapshot'}",
                            f"--screenshot={path}", f"http://127.0.0.1:{server.server_port}/{name}"],
                           check=True, timeout=45, capture_output=True)
            shutil.copy(path, site / "review.png")
            result = subprocess.run([CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                                     "--virtual-time-budget=1500", f"--user-data-dir={tmp_path / label}",
                                     "--dump-dom", f"http://127.0.0.1:{server.server_port}/pack.html?{zoom}"],
                                    check=True, timeout=45, capture_output=True)
            data = result.stdout.decode('utf8').split('data:image/jpeg;base64,')[1].split('<')[0].strip()
            with capsys.disabled():
                for i in range(0, len(data), 4096):
                    print("TC_"+label+" "+data[i:i+4096])
        try:
            if sys.version_info.minor == 13:
                snap("WIDE", "review.html", 1180, 2550, .76)
                snap("PHONE", "review.html?mobile", 1133, 1300, .95)
        finally:
            server.shutdown()
            thread.join()
