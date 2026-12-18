(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const enable = $('#enable-motion');
  const toggle = $('#motion-toggle');
  const still = () => document.body.classList.contains('still');
  function setMotion(off) {
    document.body.classList.toggle('still', off);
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

  // A foreground reflection and a slower background plane follow real movement.
  // Keep text links, focus targets and the native pointer in their usual positions.
  const hero = $('.hero');
  const light = $('.reflection');
  const cards = document.querySelectorAll('.steps article');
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
    for (const card of cards) {
      if (!card.matches(':hover')) continue;
      const r = card.getBoundingClientRect();
      card.style.setProperty('--cx', (x-r.left)+'px');
      card.style.setProperty('--cy', (y-r.top)+'px');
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
  const trace = $('.trace');
  const play = $('#play');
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
    bend.setAttribute('scale',Math.min(.15,Math.max(-.15,warp/240)));
    raf=requestAnimationFrame(animate);
  }
  addEventListener('scroll', () => {
    const delta=scrollY-lastScroll;
    lastScroll=scrollY;
    if (!delta || still()) return;
    const rect=steps.getBoundingClientRect();
    if (rect.top>=innerHeight || rect.bottom<=0) return;
    velocity=Math.max(-15,Math.min(15,velocity+delta*.105));
    if (!raf) raf=requestAnimationFrame(animate);
  },{passive:true});

  // The player uses a fixed example. No sample comes from the visitor's machine.
  play.hidden = false;
  play.addEventListener('click', () => {
    play.disabled = true;
    trace.classList.add('running');
    const status = $('#status');
    status.textContent = 'Core 04 stays above 85 °C';
    setTimeout(() => { status.textContent = 'Requesting Core 07…'; }, 2000);
    setTimeout(() => { status.textContent = 'Trace confirms Core 07'; }, 3300);
    setTimeout(() => {
      trace.classList.remove('running');
      play.disabled = false;
      play.setAttribute('aria-label', 'Replay example handoff');
    }, 4600);
  });
})();
