(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const enable = $('#enable-motion');
  const toggle = $('#motion-toggle');
  const still = () => document.body.classList.contains('still');
  function setMotion(off) {
    document.body.classList.toggle('still', off);
    document.documentElement.classList.toggle('smooth', !off);
    enable.hidden = !off;
    toggle.hidden = false;
    toggle.textContent = off ? 'Enable motion' : 'Reduce motion';
    document.dispatchEvent(new Event('motionchange'));
  }
  reduced.addEventListener('change', () => setMotion(reduced.matches));
  toggle.addEventListener('click', () => setMotion(!still()));
  enable.addEventListener('click', () => {
    setMotion(false);
    $('.tools a').focus({preventScroll:true});
  });
  setMotion(reduced.matches);

  const sensors=$('.sensors');
  const modes=Array.from(sensors.querySelectorAll('button'));
  sensors.hidden=false;
  for (const choice of modes) {
    choice.addEventListener('click',()=>{
      for (const button of modes) {
        button.setAttribute('aria-pressed',String(button===choice));
        document.getElementById(button.getAttribute('aria-controls')).hidden=button!==choice;
      }
    });
  }

  // Compare the selected file in memory. Only the packaged release writes the expected digest.
  const verify=$('.verify');
  const expected=verify.querySelector('.digest').textContent.trim().toLowerCase();
  if (window.crypto?.subtle && /^[a-f0-9]{64}$/.test(expected)) {
    const manual=document.createElement('details');
    manual.innerHTML='<summary>Compare with PowerShell</summary>';
    manual.append(...Array.from(verify.children).slice(1,-1));
    const panel=document.createElement('div');
    panel.className='file-check';
    panel.innerHTML='<p>Select the downloaded ZIP to compare its SHA-256 checksum here. The file stays on your device.</p>'+
      '<label>Choose ZIP<input type="file" accept=".zip,application/zip" aria-label="Choose ZIP to verify"></label>'+
      '<output role="status"></output>';
    verify.querySelector('summary').after(panel,manual);
    const picker=panel.querySelector('input');
    const output=panel.querySelector('output');
    const limit=32*1024*1024;
    let request=0;
    picker.addEventListener('change',async()=>{
      const id=++request;
      const file=picker.files[0];
      delete panel.dataset.result;
      output.textContent='';
      if (!file) return;
      if (file.size>limit) {
        output.textContent='This file exceeds 32 MB. Use the PowerShell instructions below.';
        return;
      }
      output.textContent='Checking '+file.name+'…';
      try {
        const digest=await crypto.subtle.digest('SHA-256',await file.arrayBuffer());
        const hex=Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');
        if (id!==request) return;
        const match=hex===expected;
        panel.dataset.result=match?'match':'mismatch';
        output.textContent=match?file.name+' matches the current ZIP.':
          file.name+' differs from the current ZIP. Download the latest pack before installing.';
      } catch {
        if (id===request) output.textContent='Unable to read the file. Use the PowerShell instructions below.';
      }
    });
  }

  // A foreground reflection and a slower background plane follow real movement.
  // Keep text links, focus targets and the native pointer in their usual positions.
  const hero = $('.hero');
  const light = $('.reflection');
  let cursorFrame = 0, x = 0, y = 0;

  function illuminate() {
    cursorFrame = 0;
    light.style.transform = 'translate3d('+x+'px,'+y+'px,0)';
    light.classList.add('on');
    const dx = 2*x/innerWidth-1, dy = 2*y/innerHeight-1;
    if (hero.getBoundingClientRect().bottom > 0) {
      hero.style.setProperty('--px', dx.toFixed(3));
      hero.style.setProperty('--py', dy.toFixed(3));
    }
  }
  function reset() {
    cancelAnimationFrame(cursorFrame);
    cursorFrame = 0;
    light.classList.remove('on');
    hero.style.removeProperty('--px');
    hero.style.removeProperty('--py');
  }
  addEventListener('pointermove', e => {
    if (still() || e.pointerType==='touch') return;
    x=e.clientX;
    y=e.clientY;
    if (!cursorFrame) cursorFrame=requestAnimationFrame(illuminate);
  },{passive:true});
  document.documentElement.addEventListener('pointerleave',reset);
  document.addEventListener('motionchange', reset);
  addEventListener('blur',reset);

  const steps = $('.steps');
  const bend = $('#bend feDisplacementMap');
  let lastScroll = scrollY, lastTime = 0, raf = 0;
  let warp = 0, velocity = 0;
  function animate(now) {
    raf=0;
    const dt=Math.min(2,(now-lastTime)/16.67 || 1);
    lastTime=now;
    velocity=(velocity-warp*.105*dt)*.75**dt;
    warp+=velocity*dt;
    if (still() || Math.abs(warp)+Math.abs(velocity)<.06) {
      velocity=warp=0;
      steps.classList.remove('bending');
      return;
    }
    steps.classList.add('bending');
    bend.setAttribute('scale',Math.min(.105,Math.max(-.105,warp/280)));
    raf=requestAnimationFrame(animate);
  }
  // Run once per frame, even with high frequency trackpads.
  let queued = false;
  function onScroll() {
    queued = false;
    const delta = scrollY-lastScroll;
    lastScroll = scrollY;
    if (!delta || still()) return;
    const rect = steps.getBoundingClientRect();
    if (rect.top >= innerHeight || rect.bottom <= 0) return;
    velocity = Math.max(-12,Math.min(12,velocity+delta*.085));
    if (!raf) raf = requestAnimationFrame(animate);
  }
  addEventListener('scroll', () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(onScroll);
  }, {passive:true});

})();
