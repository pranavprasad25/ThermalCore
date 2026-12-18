(() => {
  'use strict';
  const button = document.querySelector('#gravity');
  const dialog = document.querySelector('#playground');
  const stage = dialog.querySelector('.pieces');
  const reset = dialog.querySelector('button');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const parts = [
    '.mast .wordmark', 'nav a', '.tools > *', '.intro > *',
    '.board', '.map figcaption', '.player', '.plot', '.transfer',
    '.explain > *', '.drawing', '.guide > .label', '.guide > h2', '.steps article',
    '.faq h2', '.faq .label', '.faq details', '.archive > div', '.archive li', 'footer a'
  ];
  if (!dialog.showModal) return;

  let bodies = [], grabbed = null, raf = 0, last = 0, stopAt = 0;
  let width, height, scale, age;
  const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
  function snapshot(node) {
    const rect = node.getBoundingClientRect();
    if (!rect.width || !rect.height || rect.bottom < 0 || rect.top > height) return;
    const el = document.createElement('div');
    el.className = 'piece';
    const ancestor = node.closest('.steps, .inside, .faq, .tools, .archive, .map');
    if (ancestor) {
      el.classList.add(ancestor.classList[0]);
      if (ancestor.classList.contains('inside')) el.classList.add('light');
    }
    const copy = node.cloneNode(true);
    // Inert copies leave the actual links, disclosure state and scroll position intact.
    copy.inert = true;
    copy.removeAttribute('id');
    copy.querySelectorAll('canvas').forEach((canvas, i) => {
      canvas.getContext('2d').drawImage(node.querySelectorAll('canvas')[i], 0, 0);
    });
    const style = getComputedStyle(node);
    for (const key of ['fontSize','lineHeight','color','fontWeight','display','letterSpacing']) {
      copy.style[key] = style[key];
    }
    copy.style.width = rect.width + 'px';
    copy.style.maxWidth = 'none';
    copy.style.margin = '0';
    el.append(copy);
    stage.append(el);
    const w = rect.width, h = rect.height;
    el.style.width = w + 'px';
    el.style.height = h + 'px';
    bodies.push({
      el, w, h, x:rect.x+w/2, y:rect.y+h/2, a:0,
      vx:(Math.random()-.5)*205, vy:-Math.random()*110,
      spin:(Math.random()-.5)*1.7, mass:clamp(w*h/8000, 1, 12)
    });
  }
  function render(b, size) {
    b.el.style.transform = 'translate(' + (b.x-b.w/2) + 'px,' + (b.y-b.h/2) +
      'px) rotate(' + b.a + 'rad) scale(' + size + ')';
  }
  function bounds(b) {
    const c = Math.abs(Math.cos(b.a)), s = Math.abs(Math.sin(b.a));
    b.rx = (b.w*c + b.h*s)*scale/2;
    b.ry = (b.w*s + b.h*c)*scale/2;
  }
  function contain(b) {
    if (grabbed?.body === b) return;
    if (b.x < b.rx || b.x > width-b.rx) {
      b.x = clamp(b.x, b.rx, width-b.rx);
      b.vx *= -.61;
      b.spin *= -.55;
    }
    if (b.y < b.ry) {
      b.y = b.ry;
      b.vy = Math.abs(b.vy) * .42;
    }
    if (b.y > height-b.ry) {
      b.y = height-b.ry;
      b.vy = b.vy > 80 ? -b.vy*.43 : 0;
      b.vx *= .91;
      b.spin *= .8;
    }
  }
  function collide(a,b) {
    const dx = b.x - a.x, dy = b.y - a.y;
    const ox = a.rx + b.rx - Math.abs(dx), oy = a.ry + b.ry - Math.abs(dy);
    if (ox <= 0 || oy <= 0) return;
    const axis = ox < oy ? 'x' : 'y', speed = 'v' + axis;
    const sign = a[axis] < b[axis] ? 1 : -1;
    const ma = grabbed?.body === a ? 0 : 1/a.mass;
    const mb = grabbed?.body === b ? 0 : 1/b.mass;
    const overlap = Math.min(ox,oy) * sign / (ma+mb);
    a[axis] -= ma*overlap;
    b[axis] += mb*overlap;
    const closing = (a[speed]-b[speed])*sign;
    if (closing <= 0) return;
    const impulse = sign * closing * (closing > 85 ? 1.36 : 1) / (ma+mb);
    a[speed] -= impulse*ma;
    b[speed] += impulse*mb;
    if (axis === 'y') {
      a.vx *= .97;
      b.vx *= .97;
    }
    a.spin *= .94;
    b.spin *= .94;
  }
  function step(dt) {
    for (const b of bodies) {
      if (b !== grabbed?.body) {
        b.vy += 1540*dt;
        b.x += b.vx*dt;
        b.y += b.vy*dt;
        b.a += b.spin*dt;
        b.spin *= .993;
      }
      bounds(b);
    }
    for (let n=0;n<4;n++) {
      bodies.forEach((b,i) => {
        for (let j=i+1;j<bodies.length;j++) collide(b,bodies[j]);
        contain(b);
      });
    }
  }
  function frame(now) {
    raf = 0;
    const elapsed = Math.max(0, Math.min(.04, (now-last)/1000));
    age += elapsed;
    last = now;
    const substeps = Math.ceil(elapsed*120);
    for (let n=0;n<substeps;n++) step(elapsed/substeps);
    const zoom = scale + (1-scale) * Math.max(0,1-age*2.7)**2;
    for (const body of bodies) render(body,zoom);
    if (now < stopAt) raf = requestAnimationFrame(frame);
  }
  function wake() {
    stopAt = performance.now() + 6000;
    if (!raf) {
      last = performance.now();
      raf = requestAnimationFrame(frame);
    }
  }
  function drop() {
    width = document.documentElement.clientWidth;
    height = innerHeight;
    document.querySelectorAll(parts.join(',')).forEach(snapshot);
    const area = bodies.reduce((sum,b) => sum + b.w*b.h,0);
    const widest = Math.max(...bodies.map(b => Math.hypot(b.w,b.h)));
    scale = Math.min(.82, Math.sqrt(width*height*.32/area), Math.min(width,height)*.92/widest);
    document.body.classList.add('falling');
    dialog.showModal();
    age = 0;
    bodies.forEach(b => render(b,1));
    wake();
  }
  function restore() {
    if (dialog.open) dialog.close();
  }
  dialog.addEventListener('close', () => {
    cancelAnimationFrame(raf);
    raf = 0;
    grabbed = null;
    bodies = [];
    stage.replaceChildren();
    document.body.classList.remove('falling');
    button.focus({preventScroll:true});
  });
  stage.addEventListener('pointerdown', e => {
    if (grabbed || e.button !== 0) return;
    const body = bodies.find(b => b.el === e.target.closest('.piece'));
    if (!body) return;
    stage.setPointerCapture(e.pointerId);
    grabbed = {body, id:e.pointerId, dx:body.x-e.clientX, dy:body.y-e.clientY, time:e.timeStamp};
    body.spin = body.vx = body.vy = 0;
    stage.append(body.el);
    wake();
  });
  stage.addEventListener('pointermove', e => {
    if (e.pointerId !== grabbed?.id) return;
    const {body:b,dx,dy,time} = grabbed;
    const x = e.clientX+dx, y = e.clientY+dy;
    const dt = Math.max(8,e.timeStamp-time)/1000;
    b.vx = clamp((x-b.x)/dt,-1600,1600);
    b.vy = clamp((y-b.y)/dt,-1600,1600);
    b.x = x;
    b.y = y;
    grabbed.time = e.timeStamp;
    wake();
  });
  stage.addEventListener('lostpointercapture', e => {
    if (e.pointerId !== grabbed?.id) return;
    const b = grabbed.body;
    if (e.timeStamp-grabbed.time > 90) b.vx = b.vy = 0;
    b.spin = b.vx/420;
    grabbed = null;
    wake();
  });
  button.addEventListener('click', drop);
  reset.addEventListener('click', restore);
  addEventListener('resize', restore);
  function preference() {
    button.hidden = reduced.matches;
    if (reduced.matches) restore();
  }
  preference();
  reduced.addEventListener('change', preference);
})();
