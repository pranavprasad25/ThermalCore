(() => {
  'use strict';
  const menu = document.querySelector('#menu');
  const nav = document.querySelector('#navigation');
  const compact = matchMedia('(max-width: 840px)');
  const links = Array.from(nav.querySelectorAll('a'));
  const rest = document.querySelectorAll('main, footer, .skip');
  const sectionLinks = links.filter(link => link.getAttribute('href').startsWith('#'));
  const targets = sectionLinks.map(link => document.querySelector(link.hash));

  function toggle(open) {
    document.body.classList.toggle('nav-open', open);
    menu.setAttribute('aria-expanded', String(open));
    menu.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    for (const part of rest) part.inert = open;
    if (open) links[0].focus({preventScroll:true});
  }
  function layout() {
    toggle(false);
    menu.hidden = !compact.matches;
  }
  document.documentElement.classList.add('with-menu');
  compact.addEventListener('change', layout);
  layout();
  menu.addEventListener('click', () => toggle(menu.getAttribute('aria-expanded') !== 'true'));
  document.addEventListener('keydown', event => {
    if (!document.body.classList.contains('nav-open')) return;
    if (event.key === 'Escape') {
      toggle(false);
      menu.focus({preventScroll:true});
    }
  });
  document.addEventListener('click', event => {
    if (!event.target.closest('a')) return;
    toggle(false);
  });
  addEventListener('pageshow', e => { if (e.persisted) toggle(false); });

  function openTarget(hash) {
    if (!hash) return;
    const target = document.getElementById(hash.slice(1));
    if (target instanceof HTMLDetailsElement) target.open = true;
  }
  openTarget(location.hash);
  addEventListener('hashchange', () => openTarget(location.hash));
  document.addEventListener('click', e => {
    const link = e.target.closest('a[href^="#"]');
    if (link) openTarget(link.hash);
  });

  const lineBar=document.querySelector('.reading-line');
  let pending = false;
  function updateLink() {
    pending = false;
    const distance=document.documentElement.scrollHeight-innerHeight;
    const fraction=distance>0 ? Math.min(1,Math.max(0,scrollY/distance)) : 0;
    lineBar.style.transform='scaleX('+fraction+')';
    let active = -1;
    const line = Math.min(innerHeight * .38, 280);
    targets.forEach((section,i) => {
      const rect = section.getBoundingClientRect();
      if (rect.top <= line && rect.bottom > line) active = i;
    });
    sectionLinks.forEach((link,i) => {
      if (active === i) link.setAttribute('aria-current','location');
      else link.removeAttribute('aria-current');
    });
  }
  function queue() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(updateLink);
  }
  addEventListener('scroll', queue, {passive:true});
  addEventListener('resize', queue);
  if ('ResizeObserver' in window) new ResizeObserver(queue).observe(document.body);
  updateLink();
})();
