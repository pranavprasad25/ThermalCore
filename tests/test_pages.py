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


# An integration check for the public endpoint, only on the Pages preview branch.
def test_public_build():
    import hashlib
    import json
    import os
    import urllib.request

    if os.getenv("GITHUB_REF") != "refs/heads/pages/thermal-interactions":
        pytest.skip("post-deployment verification")
    base = "https://pranavprasad25.github.io/ThermalCore/"
    revision = "29bd44000a24b29f5a48f0fdd7057d207745e58c"
    for name in ("index.html", "security.html", "monitor/site.css", "monitor/chip.js",
                 "monitor/package.js", "monitor/site.js", "monitor/bend.svg",
                 "monitor/download.svg", "packs/catalog.json"):
        url = base + ("" if name == "index.html" else name) + "?v=" + revision
        with urllib.request.urlopen(url, timeout=20) as response:
            assert response.status == 200
            assert response.read().decode("utf8").splitlines() == (PAGES / name).read_text(encoding="utf8").splitlines(), name
    latest = json.loads((PAGES / "packs/catalog.json").read_text(encoding="utf8"))["packs"][-1]
    with urllib.request.urlopen(base + "packs/" + latest["file"], timeout=30) as response:
        assert hashlib.sha256(response.read()).hexdigest() == latest["sha256"]
