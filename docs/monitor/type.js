(() => {
  'use strict';
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const motionOff = () => document.querySelector('#motion-toggle') ?
    document.body.classList.contains('still') : reduce.matches;
  const clamp = n => Math.min(1,Math.max(0,n));

  // Keep ordinary whitespace and inline links. Screen readers and copy/paste
  // get complete phrases, while the visual words can move independently.
  const blocks = new Map();
  const active = new Set();
  const selectors = [
    'main h1','main h2','main h3','.lede','.lead-in','.coverage p','.method','.prose',
    '.decisions p','.steps p','.faq summary','.faq p','.closing p',
    '.trust p:not(.label)','.trust li'
  ];
  function split(el) {
    if (el.matches('summary')) {
      const label = document.createElement('span');
      label.append(...el.childNodes);
      el.append(label);
    }
    const words = [];
    function visit(parent) {
      for (const node of Array.from(parent.childNodes)) {
        if (node.nodeType===Node.TEXT_NODE) {
          const fragment = document.createDocumentFragment();
          for (const token of node.textContent.split(/([ \t\n]+)/)) {
            // Leave trailing punctuation next to inline links and emphasized text.
            if (!token.trim() || /^[.,!?…]+$/.test(token)) fragment.append(token);
            else {
              const word = document.createElement('span');
              word.className='word';
              word.textContent=token;
              fragment.append(word);
              words.push(word);
            }
          }
          node.replaceWith(fragment);
        } else if (node.nodeType===Node.ELEMENT_NODE) {
          if (node.matches('em,code')) {
            node.classList.add('word');
            words.push(node);
          } else if (!node.matches('a,svg,br')) visit(node);
        }
      }
    }
    visit(el);
    if (words.length) blocks.set(el,{words,heading:el.matches('h1,h2,h3,summary'),last:-1});
  }
  document.querySelectorAll(selectors.join(',')).forEach(split);

  // Scrub successive words through the bottom of the viewport. Reverse on
  // upward scrolling. The first screen gets one short entrance on page load.
  let raf=0, previous=scrollY, settle=0;
  function track() {
    raf=0;
    const speed=Math.max(-1,Math.min(1,(scrollY-previous)/70));
    previous=scrollY;
    if (motionOff()) return;
    const h=innerHeight;
    const updates=[];
    for (const el of active) {
      const rect=el.getBoundingClientRect();
      const data=blocks.get(el);
      const band=Math.min(210, h*(data.heading ? .26 : .19));
      const progress=clamp((h-rect.top)/band);
      updates.push({data,progress,el});
    }
    for (const {data,progress,el} of updates) {
      if (data.last!==progress) {
        data.last=progress;
        const n=data.words.length;
        data.words.forEach((word,i)=>{
          const phase=clamp(progress*1.72-.72*i/Math.max(1,n-1));
          const distance=(1-phase)**2;
          word.style.transform='translateY('+(distance*(data.heading ? .85 : .52)).toFixed(3)+'em)';
          word.style.opacity=(1-distance*.78).toFixed(3);
        });
      }
      // A slight stagger through the line keeps type responsive within the page.
      if (data.heading && el.tagName!=='SUMMARY' && speed) {
        el.style.setProperty('--drift',(speed*7).toFixed(2)+'px');
      }
    }
    if (speed) {
      clearTimeout(settle);
      settle=setTimeout(()=>{
        for (const el of active) el.style.removeProperty('--drift');
      },80);
    }
  }
  function queue() { if (!raf) raf=requestAnimationFrame(track); }
  if ('IntersectionObserver' in window) {
    const observer=new IntersectionObserver(entries=>{
      for (const entry of entries) {
        const el=entry.target;
        if (entry.isIntersecting) active.add(el);
        else {
          active.delete(el);
          el.style.removeProperty('--drift');
        }
      }
      queue();
    },{rootMargin:'140px 0px'});
    for (const [el,data] of blocks) {
      observer.observe(el);
      if (data.heading) {
        data.words.forEach((word,i)=>word.style.setProperty('--wave',String(Math.sin(i*1.2+.5))));
      }
    }
    addEventListener('scroll',queue,{passive:true});
    addEventListener('resize',queue);
    addEventListener('pageshow',queue);
  }

  // Centre each glyph in a fixed advance measured in the local variable font.
  // Varying the weight never changes the footer's size or moves adjacent links.
  const mark=document.querySelector('.signature');
  const name=mark.textContent;
  let letters=[], cursor=null;
  function weight() {
    const box=mark.getBoundingClientRect();
    const off=motionOff();
    const x=cursor ? (cursor.x-box.left)/box.width : -1;
    const y=cursor ? (cursor.y-box.top)/box.height : -1;
    for (const {glyph,centre} of letters) {
      const distance=Math.hypot((x-centre)*5.1,(y-.5)*.84);
      const near=off?0:clamp(1-distance);
      const level=Math.round(420+480*near*near*(3-2*near));
      if (glyph.style.fontWeight!==String(level)) glyph.style.fontWeight=level;
    }
  }
  function updateMark(event) {
    cursor=event?{x:event.clientX,y:event.clientY}:null;
    weight();
  }
  function signature() {
    const measure=document.createElement('canvas').getContext('2d');
    if (!measure) return;
    measure.font='650 100px Geist, sans-serif';
    const widths=Array.from(name,c=>measure.measureText(c).width-3.2);
    const width=widths.reduce((sum,w)=>sum+w,0)+6;
    const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
    svg.setAttribute('viewBox','0 0 '+width+' 90');
    svg.setAttribute('aria-hidden','true');
    let left=3;
    letters=Array.from(name,(letter,i)=>{
      const mid=left+widths[i]/2;
      const glyph=document.createElementNS(svg.namespaceURI,'text');
      glyph.setAttribute('x',mid);
      glyph.setAttribute('y','81');
      glyph.setAttribute('text-anchor','middle');
      glyph.textContent=letter;
      svg.append(glyph);
      left+=widths[i];
      return {glyph,centre:mid/width};
    });
    mark.replaceChildren(svg);
    weight();
  }
  document.fonts.ready.then(signature);
  mark.addEventListener('pointermove',e=>updateMark(e),{passive:true});
  mark.addEventListener('pointerenter',e=>updateMark(e));
  mark.addEventListener('pointerleave',()=>updateMark(null));
  mark.addEventListener('pointercancel',()=>updateMark(null));
  addEventListener('blur',()=>updateMark(null));
  function preference() {
    if (!document.querySelector('#motion-toggle')) document.body.classList.toggle('still',reduce.matches);
    updateMark(null);
    for (const [el,data] of blocks) {
      data.last=-1;
      el.style.removeProperty('--drift');
      if (motionOff()) {
        for (const word of data.words) {
          word.style.removeProperty('opacity');
          word.style.removeProperty('transform');
        }
      }
    }
    queue();
  }
  document.addEventListener('motionchange',preference);
  reduce.addEventListener('change',preference);
  preference();
})();
