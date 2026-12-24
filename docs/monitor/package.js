// A small orthographic renderer. The package is illustrative, not a specific CPU.
(() => {
  'use strict';
  const stage = document.querySelector('.assembly');
  const canvas = stage.querySelector('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const button = document.querySelector('#explode');
  const figure = stage.closest('.drawing');
  const explanation = document.querySelector('.explain');
  const clamp = x => Math.min(1, Math.max(0, x));
  const mix = (a, b, t) => a + (b-a)*t;
  const tau = Math.PI * 2;
  let seed = 39712;
  function random() {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  function gradient(c, x, y, u, v, stops) {
    const paint = c.createLinearGradient(x,y,u,v);
    stops.forEach((color,i) => paint.addColorStop(i/(stops.length-1), color));
    return paint;
  }
  function rect(c, x,y,w,h, color) {
    c.fillStyle = color;
    c.fillRect(x,y,w,h);
  }
  function outline(c, x,y,w,h, color, size = 1) {
    c.lineWidth = size;
    c.strokeStyle = color;
    c.strokeRect(x,y,w,h);
  }
  function path(c, polygon) {
    c.beginPath();
    polygon.forEach(([x,y],i) => i ? c.lineTo(x,y) : c.moveTo(x,y));
    c.closePath();
  }

  // Bake microscopic detail once. Only the camera, light and geometry move.
  function texture(width, height, draw) {
    const surface = document.createElement('canvas');
    surface.width = width * 3;
    surface.height = height * 3;
    const c = surface.getContext('2d');
    c.scale(3,3);
    draw(c, width, height);
    return surface;
  }

  function brushedMetal(c,w,h) {
    rect(c,0,0,w,h,gradient(c,0,0,w,h*.64,
      ['#85888b','#e9ebea','#bbbdbd','#d8d9d7','#9fa4a8','#c6c9c9','#f4f5f3']));
    for (let i=0; i<7500; i++) {
      rect(c,random()*w*1.3-w*.3,random()*h,random()*w*.48,.32,
        random()>.46 ? '#ffffff22' : '#1c1d2021');
    }
    const pixels = c.getImageData(0,0,w*3,h*3);
    const d = pixels.data;
    for (let i=0;i<d.length;i+=4) {
      const n = 17*(random()-.5);
      d[i]+=n; d[i+1]+=n; d[i+2]+=n;
    }
    c.putImageData(pixels,0,0);
    c.fillStyle = '#323639';
    c.font = 'bold 32px Geist, sans-serif';
    c.fillText('ThermalCore', 35, 115);
    c.font = '12px Consolas, monospace';
    c.fillText('TC   /   X64', 37, 144);
    c.font = '10px Consolas, monospace';
    c.fillText('16C    32T', 37, 187);
    c.fillText('TC-16   04', 37, 200);
    c.fillText('ASSY   001', 37, 213);
    for (let y=0;y<18;y++) for (let x=0;x<18;x++) {
      if (x===0 || y===17 || random()>.51) rect(c,188+x*2.25,175+y*2.25,2.2,2.2,'#303437');
    }
    path(c,[[22,22],[38,22],[22,38]]);
    c.fillStyle = '#777c7c';
    c.fill();
  }

  function silicon(c,w,h) {
    rect(c,0,0,w,h,gradient(c,0,h,w,0,
      ['#050b1a','#324655','#8a664e','#1d2638','#2d5261','#0c1720']));
    // The four-by-four layout mirrors the temperature map above.
    for (let row=0;row<4;row++) for (let col=0;col<4;col++) {
      const x=5+col*55, y=5+row*41;
      const hot = (row===1 && col===1) || (row===2 && col===0);
      const tint = hot ? '#ff7a32' : '#ddbb85';
      rect(c,x,y,53,39, hot ? '#ab3f0ccc' : '#05071888');
      outline(c,x,y,53,39,tint,.8);
      for (let k=0;k<5;k++) {
        for (let j=0;j<3;j++) {
          const u=x+2+k*10, v=y+2+j*11.6;
          rect(c,u,v,9.2,10.2,random()>.42 ? '#c196673d' : '#74a4b95e');
          for (let t=0;t<7;t++) rect(c,u+1,v+t*1.5,7,.54,random()>.5 ? tint : '#101c27');
        }
      }
      rect(c,x+32,y+1,1,37,tint);
      outline(c,x+1,y+1,29,24,tint,.45);
    }
    for (let j=0;j<8;j++) {
      rect(c,3+j*.65,3, .3,h-6,'#efbc7b');
      rect(c,w-3-j*.65,3, .3,h-6,'#efbc7b');
    }
  }

  function board(c,w,h) {
    rect(c,0,0,w,h,gradient(c,0,0,w,h,['#0c3b3a','#246451','#07423b','#1d5147']));
    outline(c,5,5,w-10,h-10,'#92ba9655');
    c.translate(w/2,h/2);
    for (let side=0;side<4;side++) {
      for (let i=0;i<92;i++) {
        const x = (i-45.5)*3.65;
        const start = -166+random()*17;
        const y = -120+random()*30;
        c.beginPath();
        c.moveTo(x,start);
        c.lineTo(x,y-24);
        c.lineTo(x-Math.sign(x)*24,y);
        c.lineTo(x-Math.sign(x)*24,-74);
        c.strokeStyle = i%4 ? '#bce8a837' : '#98ca825e';
        c.lineWidth = .85;
        c.stroke();
        rect(c,x,start,1.8,1.8,'#b5b87e');
        if (i%5===0) rect(c,x,-179,6,3,'#f5cf78');
      }
      for (let j=0;j<6;j++) {
        const a = -154+j*55;
        for (let i=0;i<5;i++) {
          const x = a+i*7;
          rect(c,x+1,-169,5.5,12,'#061a18');
          rect(c,x,-171,5.5,12,'#a5a7a0');
          rect(c,x,-169,5.5,8,i===2 ? '#c9ab7a' : '#332e2b');
          rect(c,x,-171,5.5,1,'#fff9de');
          rect(c,x,-162,5.5,1,'#dcd9ca');
        }
      }
      c.rotate(Math.PI/2);
    }
    rect(c,-116,-88,232,176,'#092822');
    for (let x=-111;x<=111;x+=4) for (let y=-83;y<=83;y+=4) {
      rect(c,x,y,2.2,2.2,'#d6b372');
    }
    outline(c,-121,-93,242,186,'#98b992',1.3);
    path(c,[[-174,-174],[-155,-174],[-174,-155]]);
    c.fillStyle='#ffd176';
    c.fill();
  }

  function socket(c,w,h) {
    rect(c,0,0,w,h,gradient(c,0,0,w,h,['#191e20','#444648','#121618','#2c2f31']));
    outline(c,10,10,w-20,h-20,'#111415',6);
    outline(c,23,23,w-46,h-46,'#686a68',1.4);
    rect(c,29,29,w-58,h-58,'#17191c');
    for (let row=0;row<52;row++) for (let col=0;col<52;col++) {
      if (row>=17 && row<35 && col>=17 && col<35) continue;
      const x = 34+col*6.5, y = 34+row*6.5;
      rect(c,x-1,y-1,6,6,'#080a0c');
      rect(c,x,y,4.2,4.2,'#ae722f');
      rect(c,x+1,y,3,2,random()>.3 ? '#ffda79' : '#ffeeae');
      rect(c,x+2,y-1.3,1.8,2,'#fff4c9');
    }
    outline(c,149,149,106,106,'#474846',3);
    for(let x=0;x<6;x++) for(let y=0;y<7;y++) {
      const u=157+x*15, v=156+y*13;
      rect(c,u,v,13,9,'#73736c');
      rect(c,u+2,v,9,9,'#191a1b');
    }
    for(let side=0;side<4;side++) {
      for(let i=0;i<4;i++) {
        const x=41+96*i;
        rect(c,x,4,32,13,'#141619');
        rect(c,x,4,32,1,'#9c9b96');
      }
      c.translate(w,0);
      c.rotate(Math.PI/2);
    }
  }

  // Contours are in object coordinates, clockwise as seen from above.
  function plate(w,h,cut) {
    const x=w/2, y=h/2;
    return [[-x+cut,-y],[x-cut,-y],[x,-y+cut],[x,y-cut],
      [x-cut,y],[-x+cut,y],[-x,y-cut],[-x,-y+cut]];
  }
  const socketEdge=plate(404,404,14);
  const pcbEdge=plate(366,366,5);
  const chipEdge=plate(228,172,2);
  const flange=plate(308,300,12);
  const lidEdge=[[-119,-136],[119,-136],[136,-119],[136,-86],
    [128,-78],[128,-58],[136,-50],[136,50],[128,58],[128,78],[136,86],
    [136,119],[119,136],[-119,136],[-136,119],[-136,86],[-128,78],[-128,58],
    [-136,50],[-136,-50],[-128,-58],[-128,-78],[-136,-86],[-136,-119]];

  let materials;
  function render(amount, tilt) {
    if (!materials) {
      materials = {
        grid:texture(404,404,socket), substrate:texture(366,366,board),
        core:texture(228,172,silicon), cap:texture(272,272,brushedMetal)
      };
    }
    const scale = mix(1.06,.915,amount);
    const yaw = .51 + amount*.21 + tilt*.11;
    const elevation = mix(.605,.318,amount) + tilt*.066;
    const a = scale*Math.cos(yaw), b = -scale*Math.sin(yaw);
    const u = -b*Math.sin(elevation), v = a*Math.sin(elevation);
    const depth = scale*Math.cos(elevation);
    const center = mix(320,309,amount);
    const sub = 29+amount*138;
    const die = 42+amount*261;
    const lid = 56+amount*386;
    const y0 = center + (lid+30)*depth*.5;
    const point = (x,y,z) => [340+a*x+b*y, y0+u*x+v*y-z*depth];
    const size = canvas.width/680;
    ctx.setTransform(size,0,0,size,0,0);
    ctx.clearRect(0,0,680,668);
    ctx.imageSmoothingQuality = 'medium';

    function plane(z) {
      ctx.transform(a,u,b,v,340,y0-z*depth);
    }
    function shade(z,shape,opacity,softness,dx,dy) {
      ctx.save();
      plane(z);
      ctx.translate(dx,dy);
      ctx.fillStyle = 'rgba(13,16,18,'+opacity+')';
      ctx.filter = 'blur(' + (softness*size) + 'px)';
      path(ctx,shape);
      ctx.fill();
      ctx.restore();
    }
    // Extrude each edge along the package normal. A narrow bevel reflects the key light.
    function solid(shape,z,h,face,material,bevel=1) {
      const rim = shape.map(([x,y])=>point(x,y,z+h));
      const foot = shape.map(([x,y])=>point(x,y,z));
      const light = .12 + .33*amount + .37*tilt;
      for (let i=0;i<shape.length;i++) {
        const j=(i+1)%shape.length;
        const [x,y]=rim[i], [x2,y2]=rim[j];
        if (x2>=x) continue;
        const phi=Math.atan2(shape[j][1]-shape[i][1], shape[j][0]-shape[i][0]) + yaw;
        const diffuse=.5+.5*Math.cos(phi-3.8);
        const specular=Math.pow(Math.max(0,Math.cos(phi-3.2-light)),10);
        const lum = Math.min(252, 28+105*diffuse+112*specular);
        const metal = 'rgb('+lum+','+(lum+3)+','+(lum+6)+')';
        const edge = {metal,pcb:'#12443b',silicon:'#313b49',socket:'#292b2d',rubber:'#151618'}[material];
        path(ctx,[rim[i],rim[j],foot[j],foot[i]]);
        ctx.fillStyle=edge;
        ctx.fill();
        ctx.lineWidth=.65;
        ctx.strokeStyle=edge;
        ctx.stroke();
        ctx.save();
        ctx.clip();
        ctx.fillStyle=gradient(ctx,x,y,x,y+h*depth,['#ffffff35','#ffffff00','#0c0c0c12','#00000069']);
        ctx.fill();
        ctx.restore();
        ctx.beginPath();
        ctx.moveTo(x,y);
        ctx.lineTo(x2,y2);
        ctx.strokeStyle=material==='metal' ? '#fbfbfabc' : '#ffffff52';
        ctx.lineWidth=bevel*1.7;
        ctx.stroke();
      }
      ctx.save();
      plane(z+h);
      path(ctx,shape);
      ctx.clip();
      if (!(face instanceof HTMLCanvasElement)) {
        ctx.fillStyle=face;
        ctx.fill();
      } else {
        const w=face.width/3, h=face.height/3;
        ctx.drawImage(face,-w/2,-h/2,w,h);
      }
      if (material==='metal' || material==='silicon') {
        const x=-171+amount*124+tilt*86;
        rect(ctx,-180,-180,360,360,gradient(ctx,x,-40,x+225,60,
          ['#000a191a','#d3ecff08','#ffffff61','#fffbea11','#44200216']));
      }
      ctx.lineWidth=bevel*2;
      ctx.strokeStyle=gradient(ctx,-155,-120,152,90,
        ['#ffffffb0','#ffffff0c','#ffffffb0','#10131a61','#ffffff99']);
      ctx.stroke();
      ctx.restore();
    }

    // Connect matching mounting points across the gaps, behind the upper layer.
    function guides(x,y,z1,z2) {
      if (amount<.26) return;
      ctx.save();
      ctx.globalAlpha=.42*clamp((amount-.26)/.52);
      ctx.lineWidth=1.1;
      ctx.setLineDash([4,5]);
      ctx.strokeStyle='#5c6062';
      ctx.beginPath();
      for (const sign of [-1,1]) {
        ctx.moveTo(...point(sign*x,-sign*y,z1));
        ctx.lineTo(...point(sign*x,-sign*y,z2));
      }
      ctx.stroke();
      ctx.restore();
    }
    shade(0,socketEdge,.28,18,21,13);
    shade(0,socketEdge,.46,4,5,5);
    solid(socketEdge,0,4,'#15181c','rubber');
    solid(socketEdge,4,19,materials.grid,'socket',2.1);
    shade(23,pcbEdge,.73-amount*.55,2+amount*10,3+amount*8,5);
    guides(157,157,23,sub);
    solid(pcbEdge,sub,3,'#825c26','pcb');
    solid(pcbEdge,sub+3,1,'#9b7137','metal');
    solid(pcbEdge,sub+4,7,materials.substrate,'pcb',1.1);
    shade(sub+11,chipEdge,.65-amount*.36,2+amount*10,6,7);
    guides(96,67,sub+11,die);
    solid(chipEdge,die,3,'#ac8556','metal',.85);
    solid(chipEdge,die+3,9,materials.core,'silicon',1.4);
    shade(die+12,flange,.47*(1-amount)**3,4+amount*10,2,3);
    guides(96,67,die+12,lid);
    solid(flange,lid,3,'#37363a','rubber');
    const metal=gradient(ctx,-145,-50,145,80,['#656a70','#cccece','#83878a','#f1f1eb','#989da3']);
    solid(flange,lid+3,6,metal,'metal',1.5);
    shade(lid+9,lidEdge,.41,3,3,2);
    solid(lidEdge,lid+9,20,materials.cap,'metal',2.3);
    if (amount>.66) {
      ctx.save();
      ctx.globalAlpha=clamp((amount-.66)/.25);
      const textSize=Math.min(26,Math.max(15,7800/stage.clientWidth));
      ctx.font = '500 '+textSize+'px Arial, sans-serif';
      function label(text,x,y,z,side,offset) {
        const [sx,sy]=point(x,y,z);
        const end=side===1?660:20;
        const lineY=sy+offset;
        ctx.strokeStyle='#696d72';
        ctx.lineWidth=1;
        ctx.beginPath();
        ctx.moveTo(sx,sy);
        ctx.lineTo(sx+side*24,lineY);
        ctx.lineTo(end,lineY);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(sx,sy,4.3,0,tau);
        ctx.fillStyle='#fc6525';
        ctx.fill();
        ctx.strokeStyle='#fff';
        ctx.stroke();
        ctx.fillStyle='#232426';
        ctx.textAlign=side===1?'right':'left';
        ctx.fillText(text,end,lineY-7);
      }
      label('Heat spreader',110,-110,lid+29,1,-36);
      label('Silicon die',-96,62,die+12,-1,-17);
      label('Substrate',145,-128,sub+11,1,-29);
      label('Socket',-172,153,23,-1,-41);
      ctx.restore();
    }
  }

  // The frame is a function of page position. Never consume wheel or touch events.
  const reduced = () => document.body.classList.contains('still');
  const lists=explanation.querySelectorAll('.decisions');
  let top=0, travel=0, current=-1, step=-1;
  function draw(value) {
    const amount = Math.round(value*1000)/1000;
    if (amount===current) return;
    current=amount;
    // A small change in viewing angle follows the lift and settles on the labels.
    render(amount,Math.sin(Math.PI*amount)*.28);
    stage.dataset.separation = Math.round(amount*100);
    const next=Math.min(2, Math.floor(amount*3));
    if (next!==step) {
      for (const list of lists) {
        if (step>=0) list.children[step].classList.remove('current-step');
        list.children[next].classList.add('current-step');
      }
      step=next;
    }
    stage.classList.add('ready');
  }
  function scrub() {
    if (reduced()) return;
    const offset = top-figure.getBoundingClientRect().top;
    // Let the package settle into view, then hold it open for the last fifth.
    const progress=clamp((offset/travel+.10)/.90);
    draw(progress*progress*(3-2*progress));
  }
  function layout() {
    const height=stage.offsetHeight;
    const available=document.documentElement.clientHeight;
    const centre=Math.round((available-height+64)/2);
    top=Math.max(88,innerWidth>840?centre:Math.min(centre,Math.round(available*.24)));
    travel=Math.round(Math.max(220,Math.min(550,available*(innerWidth > 840 ? .47 : .27))));
    figure.style.setProperty('--travel',reduced()?'0px':travel+'px');
    stage.style.top=top+'px';
    const textTop=Math.round((available-explanation.offsetHeight+64)/2);
    explanation.style.top=Math.min(textTop,available-explanation.offsetHeight-24)+'px';
    const density=Math.min(2,devicePixelRatio || 1);
    const w=Math.round(Math.min(1360,Math.max(680,stage.clientWidth*density)));
    if (canvas.width!==w || !materials) {
      canvas.width=w;
      canvas.height=Math.round(w*668/680);
      current=-1;
    }
    if (reduced()) draw(button.getAttribute('aria-pressed')==='true'?1:0);
    else scrub();
  }
  function preference() {
    button.hidden=!reduced();
    button.setAttribute('aria-pressed','false');
    button.textContent='Separate layers';
    figure.classList.toggle('scrub',!reduced());
    layout();
  }
  button.addEventListener('click',()=>{
    const open=current===0;
    button.setAttribute('aria-pressed',String(open));
    button.textContent=open?'Reassemble':'Separate layers';
    draw(open?1:0);
  });
  const resize=new ResizeObserver(layout);
  resize.observe(stage);
  resize.observe(explanation);
  resize.observe(document.body);
  document.addEventListener('motionchange',preference);
  addEventListener('resize',layout);
  addEventListener('pageshow',scrub);
  addEventListener('scroll',scrub,{passive:true});
  preference();
})();
