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
    for (const width of [320,375,390,414,768,840,860,1024,1181,1366,1550]) {
      frame.width = width;
      await wait(90);
      const viewport = d.documentElement.clientWidth;
      assert(d.documentElement.scrollWidth <= viewport + 1, 'Overflow '+width);
      for (const sel of ['.probe','.primary','.filemeta','.plot.cool','.wordmark','#elapsed','.bar','.closing .primary']) {
        const b = $(sel).getBoundingClientRect();
        assert(b.right <= viewport + 1 && b.left>=0, sel+' out of bounds at '+width);
      }
      const cta = $('.primary');
      assert(cta.getBoundingClientRect().bottom<680 && cta.scrollWidth<=cta.clientWidth+1, 'Download '+width);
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
    const reduce = frame.contentWindow.matchMedia('(prefers-reduced-motion: reduce)').matches;
    assert($('#scatter').hidden===reduce, 'OS motion');
    if (!reduce) $('#motion-toggle').click();
    assert($('#scatter').hidden, 'Reduce motion');
    $('#enable-motion').click();
    const canvas = $('.board canvas');
    const data = canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
    assert(data.filter((v,i)=> i%4===3 && v>0).length > 35000, 'Blank canvas');
    assert(!$('#scatter').hidden, 'Scatter disabled');
    $('#scatter').click();
    assert($('.disturbed'), 'Scatter did not respond');
    const stage = $('.assembly');
    const range = () => Number(stage.getAttribute('aria-valuenow'));
    const move = (x, y, pointerType='mouse') => {
      const rect = stage.getBoundingClientRect();
      stage.dispatchEvent(new PointerEvent('pointermove',{
        bubbles:true, pointerType, clientX:rect.x+x*rect.width, clientY:rect.y+y*rect.height
      }));
    };
    stage.scrollIntoView({block:'center',behavior:'instant'});
    frame.contentWindow.dispatchEvent(new Event('scroll'));
    await wait(180);
    const model = stage.querySelector('canvas');
    const ink = () => model.getContext('2d').getImageData(Math.floor(model.width/2),Math.floor(model.height*.42),1,1).data;
    assert(stage.classList.contains('ready') && ink()[3] === 255 && ink()[0] > 78,'Incomplete lid');
    assert(stage.getAttribute('role')==='slider' && range()===0, 'Wait for cursor');
    move(.5,.6);
    assert(range()>30 && range()<70,'Partial split');
    move(.97,.1);
    assert(range()===100,'Fully open');
    stage.dispatchEvent(new PointerEvent('pointerleave'));
    frame.contentWindow.dispatchEvent(new Event('scroll'));
    await wait(140);
    assert(range()===100, 'Keep pose when idle');
    $('#explode').click();
    assert(range()===0,'Reassembly');
    move(.92,.5,'touch');
    assert(range()===100,'Touch');
    $('#motion-toggle').click();
    move(.1,.5);
    assert(range()===100,'Reduced motion');
    stage.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft'}));
    assert(range()===90,'Arrow key');
    $('#explode').click();
    assert(range()===0,'Control in reduced motion');
    $('#enable-motion').click();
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
    seek(10);
    assert($('#elapsed').textContent==='11.02 s', 'Last reading');
    $('.samples summary').click();
    assert($('.samples').open && d.querySelectorAll('tbody tr').length===11,'Raw data');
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
    (site / "check.html").write_text(CHECK, encoding="utf-8")
    handler = partial(SimpleHTTPRequestHandler, directory=site)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run([
                CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                "--window-size=1800,1100", "--virtual-time-budget=4000",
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
    cols = ('elapsed_s', 'observed_cpu', 'channel_1_C', 'channel_2_C')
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
    page = (site / "index.html").read_text(encoding="utf8")
    brand = re.search(r'<a class="wordmark".*?</a>', page).group(0)
    board = re.search(r'<div class="board">.*?</div>', page, re.S).group(0)
    share = f"""<!doctype html><meta charset="utf-8">
    <link rel="stylesheet" href="monitor/site.css"><style>
    body {{ display:grid;grid-template-columns: 52% 48%;height:630px;align-items:center;padding:0 52px 0 76px; }}
    .board {{width:620px; margin-left:-68px;}}.wordmark {{font-size:30px;gap:12px;text-decoration:none}}
    .wordmark img {{width:44px;height:44px}}h1{{font-size:76px;margin-block:64px 32px;}}
    .label{{font-size:16px;margin:0;}}.probe{{font-size:14px;}}
    </style><section>{brand}<h1>Find the cores<br>running hot<span style="color:#ff702e">.</span></h1>
    <p class="label"><i></i>CPU monitor for Windows x64</p></section><aside>{board}</aside>
    <button id="scatter" hidden></button><script src="monitor/chip.js"></script>"""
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
    (site / 'share.html').write_text(share, encoding='utf8')
    (site / "phone.html").write_text("""<!doctype html>
    <style>body { margin:0; display:flex;background:#444;gap:4px; } iframe { border:none; width:390px;flex:none; }</style>
    <iframe src="index.html" height="844" onload="setTimeout(()=>this.contentDocument.querySelector('#menu').click(),200)"></iframe>
    <iframe src="index.html" height="844" onload="setTimeout(()=>this.contentDocument.querySelector('#enable-motion').click(),200)"></iframe>
    <iframe src="security.html" height="844"></iframe>
    """, encoding="utf8")
    handler = partial(SimpleHTTPRequestHandler, directory=site)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def snap(label, name, w, h, zoom):
            path = tmp_path / (label+'.png')
            subprocess.run([CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                            "--hide-scrollbars", f"--window-size={w},{h}", "--force-device-scale-factor=1",
                            "--virtual-time-budget=1800", f"--user-data-dir={tmp_path / 'snapshot'}",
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
                snap("CHECK", "phone.html", 1178, 844, 1)
        finally:
            server.shutdown()
            thread.join()
