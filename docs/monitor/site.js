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
    bend.setAttribute('scale',Math.min(.15,Math.max(-.15,warp/240)));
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

  // Always keep content visible without JavaScript. Only animate on first entry.
  if (!('IntersectionObserver' in window)) return;
  const title = $('.statement');
  const words = [];
  for (const child of Array.from(title.childNodes)) {
    if (child.nodeType !== Node.TEXT_NODE) continue;
    const row = document.createDocumentFragment();
    for (const part of child.textContent.split(/(\s+)/)) {
      if (!part.trim()) row.append(part);
      else {
        const word = document.createElement('span');
        word.textContent = part;
        words.push(word);
        row.append(word);
      }
    }
    child.replaceWith(row);
  }
  const observer = new IntersectionObserver(entries => {
    for (const {target,isIntersecting} of entries) {
      if (!isIntersecting) continue;
      observer.unobserve(target);
      if (still()) continue;
      if (target === title) {
        words.forEach((word,i) => {
          word.animate([{opacity:.32},{opacity:1}], {
            duration:500, delay:i*60, fill:'backwards', easing:'cubic-bezier(.22,1,.36,1)'
          });
        });
      } else if (!target.contains(document.activeElement)) {
        target.classList.add('enter');
      }
    }
  }, {rootMargin:'0px 0px -6% 0px'});
  document.querySelectorAll('.statement,.trace,.explain,.drawing,.guide h2,.steps article,.faq,.closing')
    .forEach(el => observer.observe(el));
  document.addEventListener('motionchange', () => {
    if (still()) words.forEach(word => word.getAnimations().forEach(a => a.cancel()));
  });
})();
