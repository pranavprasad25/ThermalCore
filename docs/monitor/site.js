(() => {
  'use strict';
  const $ = selector => document.querySelector(selector);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const enable = $('#enable-motion');
  const toggle = $('#motion-toggle');
  function setMotion(still) {
    document.body.classList.toggle('still', still);
    enable.hidden = !still;
    toggle.hidden = false;
    toggle.textContent = still ? 'Enable motion' : 'Reduce motion';
    document.dispatchEvent(new Event('motionchange'));
  }
  reduced.addEventListener('change', () => setMotion(reduced.matches));
  toggle.addEventListener('click', () => setMotion(!document.body.classList.contains('still')));
  enable.addEventListener('click', () => {
    setMotion(false);
    $('#gravity').focus({preventScroll:true});
  });
  setMotion(reduced.matches);

  const assembly = $('.assembly');
  const wipe = $('.wipe');
  const range = $('.wipe input');
  const explode = $('#explode');
  const steps = $('.steps');
  const bend = $('#bend feDisplacementMap');
  const trace = $('.trace');
  const play = $('#play');
  let manual = false, progress = 0, spread = 0, target = 0;
  let lastScroll = scrollY, lastTime = 0, raf = 0;
  let warp = 0, velocity = 0;

  function reveal() {
    $('#reveal rect').setAttribute('width', range.value * 6);
    assembly.style.setProperty('--split', range.value + '%');
    range.setAttribute('aria-valuetext', range.value + '% revealed');
  }
  range.addEventListener('input', reveal);
  wipe.hidden = false;
  reveal();

  // Scroll apart on entry and reassemble on exit. Manual control wins until exit.
  function updateTarget() {
    const box = assembly.getBoundingClientRect();
    const travel = (innerHeight - box.top) / (innerHeight + box.height);
    if (travel < 0 || travel > 1) manual = false;
    if (!manual) {
      const phase = Math.min(1, Math.max(0, (Math.min(travel, 1-travel) - .14) / .30));
      target = document.body.classList.contains('still') ? 0 : phase * phase * (3 - 2 * phase);
    }
    const open = target > .5;
    if (explode.getAttribute('aria-pressed') !== String(open)) {
      explode.textContent = open ? 'Reassemble' : 'Separate layers';
      explode.setAttribute('aria-pressed', String(open));
    }
  }
  function animate(now) {
    raf = 0;
    const dt = Math.min(2, (now - lastTime) / 16.67 || 1);
    lastTime = now;
    spread += (target - spread) * (document.body.classList.contains('still') ? 1 : 1 - .81 ** dt);
    if (Math.abs(target - spread) < .001) spread = target;
    if (progress !== spread) {
      progress = spread;
      assembly.style.setProperty('--spread', (spread * 97).toFixed(2) + 'px');
    }
    velocity = (velocity - warp * .105 * dt) * .75 ** dt;
    warp += velocity * dt;
    if (document.body.classList.contains('still') || Math.abs(warp) + Math.abs(velocity) < .06) {
      velocity = warp = 0;
      steps.classList.remove('bending');
    } else {
      steps.classList.add('bending');
      bend.setAttribute('scale', Math.min(.15, Math.max(-.15, warp / 240)));
    }
    if (spread !== target || warp || velocity) requestFrame();
  }
  function requestFrame() {
    if (!raf) raf = requestAnimationFrame(animate);
  }
  function scrollMotion() {
    const delta = scrollY - lastScroll;
    lastScroll = scrollY;
    if (!document.body.classList.contains('still') && delta) {
      const rect = steps.getBoundingClientRect();
      if (rect.top < innerHeight && rect.bottom > 0) {
        velocity = Math.max(-15, Math.min(15, velocity + delta * .105));
      }
    }
    updateTarget();
    requestFrame();
  }
  explode.hidden = false;
  explode.addEventListener('click', () => {
    manual = true;
    target = target > .5 ? 0 : 1;
    updateTarget();
    requestFrame();
  });
  addEventListener('scroll', scrollMotion, {passive:true});
  addEventListener('resize', scrollMotion);
  document.addEventListener('motionchange', scrollMotion);
  new ResizeObserver(scrollMotion).observe(document.body);
  scrollMotion();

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
