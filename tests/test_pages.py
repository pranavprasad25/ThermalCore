"""Run the GitHub Pages examples in a real browser without fetching dependencies."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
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
    for (const width of [320,375,414,768,860,1024,1366,1550]) {
      frame.width = width;
      await wait(90);
      const viewport = d.documentElement.clientWidth;
      assert(d.documentElement.scrollWidth <= viewport + 1, 'Overflow '+width);
      for (const sel of ['.probe','.primary','.filemeta','.plot.cool','.wordmark']) {
        const b = $(sel).getBoundingClientRect();
        assert(b.right <= viewport + 1 && b.left>=0, sel+' out of bounds at '+width);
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
    stage.scrollIntoView({block:'center'});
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
    assert($('.running'), 'Player');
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


# Review the two endpoint renders at the same viewing angle on the preview branch.
@pytest.mark.skipif(not CHROME, reason="Requires Chrome or Edge")
def test_visual_review(tmp_path, capsys):
    import sys
    import base64
    from io import BytesIO
    from PIL import Image
    if sys.version_info.minor != 13:
        return
    source = (PAGES / "monitor/package.js").read_text(encoding="utf-8")
    scene = source.split("// Hold the last requested pose.")[0]
    page = tmp_path / "view.html"
    page.write_text("""<!DOCTYPE html><meta charset="utf-8">
    <style>body{margin:0;background:#f2f2ef;display:flex}.assembly{width:680px}</style>
    <div class="assembly"><canvas width="680" height="668"></canvas></div>
    <script>""" + scene + """
    render(0,0);
    const other = canvas.cloneNode();
    other.getContext('2d').drawImage(canvas,0,0);
    document.body.prepend(other);
    render(1,0);
    })();</script>""", encoding="utf-8")
    path = tmp_path / "poses.png"
    subprocess.run([CHROME, "--headless", "--no-first-run", "--disable-background-networking",
                    "--hide-scrollbars", "--window-size=1360,668", "--force-device-scale-factor=1",
                    f"--user-data-dir={tmp_path / 'snapshot'}", f"--screenshot={path}", page.as_uri()],
                   check=True, timeout=40, capture_output=True)
    buf = BytesIO()
    with Image.open(path) as pic:
        assert pic.crop((680, 0, 1360, 668)).getextrema()[0][0] < 90
        pic.convert("RGB").save(buf, format="JPEG", quality=87)
    data = base64.b64encode(buf.getvalue()).decode("ascii")
    with capsys.disabled():
        for i in range(0, len(data), 4096):
            print("TC_FRAME " + data[i:i+4096])
