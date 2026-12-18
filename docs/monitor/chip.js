(() => {
  'use strict';

  // Coordinates are in a 700 × 510 view. Build the package from back to front.
  function makeChip(count) {
    let seed = 317;
    function rand() {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    }
    const points = new Float32Array(150000 * 5);
    let used = 0;
    const steel = [193, 206, 220], silver = [238, 241, 246];
    const graphite = [105, 123, 147], copper = [255, 104, 28];
    const orange = [255, 61, 4], fire = [255, 132, 23], ice = [165, 185, 208];
    const xScale = 3.52, yScale = 2.50;
    function point(x, y, z, rgb, intensity, dust = 0) {
      const light = intensity * (.55 + rand() * .76);
      const r = dust || (rand() < .04 ? 6 * rand() : .38);
      const u = xScale * x - yScale * y, v = 1.39 * x + 1.96 * y - z;
      const perspective = 1 + (v + z) * .00058;
      points[used++] = 350 + u * perspective + (rand() - .5) * r;
      points[used++] = 240 + v * perspective + (rand() - .5) * r;
      points[used++] = rgb[0] * light;
      points[used++] = rgb[1] * light;
      points[used++] = rgb[2] * light;
    }
    function line(x, y, z, dx, dy, dz, color, power, density = 3) {
      const n = Math.ceil((Math.abs(dx) + Math.abs(dy) + Math.abs(dz) * .3) * density);
      for (let i = 0; i < n; i++) {
        const t = (i + rand()) / n;
        point(x + t * dx, y + t * dy, z + t * dz, color, power);
      }
    }
    function rim(x, y, z, w, h, color, power, density) {
      line(x, y, z, w, 0, 0, color, power, density);
      line(x, y + h, z, w, 0, 0, color, power, density);
      line(x, y, z, 0, h, 0, color, power, density);
      line(x + w, y, z, 0, h, 0, color, power, density);
    }
    function sides(x, y, z, w, h, depth, color, power, density = 2) {
      for (let i = 0; i < (w + h) * density * depth; i++) {
        const t = rand() * (w + h), d = rand();
        point(x + Math.min(w,t), y + (t < w ? h : t - w), z - d * depth,
              color, power * (1.1 - .68 * d) * (t < w ? 1 : .58));
      }
    }
    // Contact rows, solder mask and the two exposed edges of the substrate.
    for (let i = -48; i <= 48; i += 1.6) {
      for (let j = 0; j < 4; j++) {
        for (const [x, y] of [[i,48-j*1.6],[48-j*1.6,i]]) {
          line(x, y, -30, 0, 0, 18, j ? graphite : steel, j ? .34 : .86, 2.5);
          point(x, y, -30, copper, 1.3);
        }
      }
    }
    for (const z of [-14, -10, -4, 0]) {
      line(-50, 50, z, 100, 0, 0, steel, z === 0 ? 1.3 : .62);
      line(50, -50, z, 0, 100, 0, steel, z === 0 ? 1 : .5);
    }
    sides(-50,-50,0,100,100,14,graphite,.8,2.6);
    rim(-50,-50,0,100,100,steel,.82);
    rim(-49,-49,0,98,98,graphite,.72);
    for (let i = 0; i < 8500; i++) {
      const x = rand()*100-50, y = rand()*100-50;
      if (Math.max(Math.abs(x), Math.abs(y)) > 37) point(x,y,0,graphite,.64);
    }
    for (let side = 0; side < 4; side++) {
      const swap = side % 2, sign = side < 2 ? 1 : -1;
      for (let i = -45; i <= 45; i += 1.18) {
        const len = rand()*4 + 5, offset = Math.sign(i) * rand()*3;
        const color = rand() < .13 ? copper : steel;
        for (let k = 0; k < 24; k++) {
          const a = i + offset * Math.min(1,k/12), b = sign * (47.5 - k/24*len);
          point(swap ? a : b, swap ? b : a, 0, color, k < 2 ? 1.28 : .54);
        }
        if (Math.round(i) % 7 === 0) {
          const x = swap ? i : 44*sign, y = swap ? 44*sign : i;
          rim(x,y,3,1.9,1.9,silver,1);
        }
      }
    }
    // A polished frame around the exposed silicon.
    for (const [width,z,power] of [[81,4,.6],[79,7,1],[77,9,.65],[76,13,1.1],[74,13,.6]]) {
      rim(-width/2,-width/2,z,width,width,steel,power,3.7);
    }
    sides(-38,-38,13,76,76,10,steel,.52);
    for (let i=0;i<2300;i++) point(72*rand()-36,72*rand()-36,12,graphite,.59);
    // Neighboring cores share a thermal gradient. Fine interconnects catch the light.
    const palette = [graphite,ice,steel,[237,191,160],copper,orange,fire];
    const heat = [1,3,2,0, 5,6,5,2, 5,5,4,1, 4,4,1,0];
    for (let row = 0; row < 4; row++) {
      for (let col = 0; col < 4; col++) {
        const x = -35 + col * 17.8, y = -35 + row * 17.8, w = 15.65;
        const level = heat[4 * row + col], rgb = palette[level], z = 42;
        sides(x,y,z,w,w,27,rgb,.65,1.45);
        rim(x,y,z,w,w,rgb,1.65,5.6);
        rim(x+.64,y+.64,z,w-1.28,w-1.28,rgb,.82,3);
        for (let i = 0; i < 1820; i++) {
          const u = rand(), v = rand();
          const circuit = (Math.floor(u * 25) % 6 === 0 || Math.floor(v * 22) % 7 === 0);
          const intensity = (circuit ? .62 : 1) * (.72 + level * .10);
          const bright = level === 6 && Math.hypot(u-.45,v-.52) < .42;
          point(x+u*w,y+v*w,z,bright ? [255,219,154] : rgb,intensity);
        }
        for (let j = 0; j < 7; j++) {
          line(x+1.2+j*2.3,y+w,z,0,0,-26,rgb,.75,2);
          line(x+w,y+1.2+j*2.3,z,0,0,-26,rgb,.47,2);
        }
      }
    }
    // Loose grains around the silhouette.
    for (let i=0;i<4700;i++) {
      const x = rand()*100-50, y = rand()*100-50;
      point(x,y,rand()*85-22,(x < 0 && y > -15) ? orange : steel,rand()*1.08,15+rand()**2*188);
    }
    // Select the same stratified sample on every visit.
    const sampled = new Float32Array(count * 5);
    const step = used / (5 * count);
    for (let i = 0; i < count; i++) {
      const p = 5 * Math.floor((i + rand()) * step);
      for (let k = 0; k < 5; k++) sampled[i*5+k] = points[p+k];
    }
    return sampled;
  }

  // Four weighted pixels per grain keep the subpixel movement smooth on a CPU canvas.
  function paint(frame, points, offsets) {
    const {data, width, height} = frame;
    const scale = width / 700;
    data.fill(0);
    function blend(i, light, r, g, b) {
      data[i] += r * light * (1 - data[i] / 255);
      data[i+1] += g * light * (1 - data[i+1] / 255);
      data[i+2] += b * light * (1 - data[i+2] / 255);
      data[i+3] = 255;
    }
    for (let i = 0, k = 0; i < points.length; i += 5, k += 4) {
      const x = (points[i] + offsets[k]) * scale;
      const y = (points[i+1] + offsets[k+1]) * scale;
      if (x < 0 || y < 0 || x >= width-1 || y >= height-1) continue;
      const j = ((y|0) * width + (x|0)) * 4;
      const fx = x - (x|0), fy = y - (y|0);
      const r = points[i+2], g = points[i+3], b = points[i+4];
      const intensity = scale * 1.48;
      blend(j, (1-fx) * (1-fy) * intensity, r, g, b);
      blend(j+4, fx * (1-fy) * intensity, r, g, b);
      blend(j+width*4, (1-fx) * fy * intensity, r, g, b);
      blend(j+width*4+4, fx * fy * intensity, r, g, b);
    }
  }

  function mountChip() {
    const canvas = document.querySelector('.board canvas');
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const paused = () => document.body.classList.contains('still');
    const button = document.querySelector('#scatter');
    const board = canvas.parentElement;
    const small = canvas.clientWidth < 480;
    if (small) {
      canvas.width = 700;
      canvas.height = 510;
    }
    const count = small ? 48000 : 90000;
    const points = makeChip(count);
    const offsets = new Float32Array(4 * count);
    const frame = ctx.createImageData(canvas.width, canvas.height);
    let tick = 0, lastTime = 0, lastImpulse = 0;
    let cursor = null, previous = null;

    function draw() {
      paint(frame, points, offsets);
      ctx.putImageData(frame, 0, 0);
    }
    function settle() {
      cancelAnimationFrame(tick);
      tick = 0;
      lastTime = 0;
      cursor = previous = null;
      offsets.fill(0);
      board.classList.remove('disturbed');
      draw();
    }
    function update(now) {
      if (now - lastImpulse > 1450 || paused()) {
        settle();
        return;
      }
      const dt = lastTime ? Math.min(2, (now-lastTime)/16.67) : 1;
      lastTime = now;
      const damping = .84 ** dt;
      const start = previous || cursor;
      const dx = cursor ? cursor.x - start.x : 0;
      const dy = cursor ? cursor.y - start.y : 0;
      const pathLength = dx*dx + dy*dy || 1;
      const radius = cursor?.radius || 0;
      for (let i = 0, k = 0; i < points.length; i += 5, k += 4) {
        let x = offsets[k], y = offsets[k+1], vx = offsets[k+2], vy = offsets[k+3];
        if (cursor) {
          const px = points[i] + x - start.x, py = points[i+1] + y - start.y;
          const t = Math.max(0, Math.min(1, (px*dx + py*dy) / pathLength));
          const rx = px - t*dx, ry = py - t*dy;
          const r2 = rx*rx + ry*ry;
          if (r2 < radius*radius) {
            const r = Math.sqrt(r2) + .01;
            const force = (1-r/radius) * (.55 + (i % 67)/67) * cursor.strength;
            vx += (rx/r - .14*ry/r + Math.tanh(dx/65)*.54) * force;
            vy += (ry/r + .14*rx/r + Math.tanh(dy/65)*.54) * force;
          }
        }
        vx = (vx - x * .033 * dt) * damping;
        vy = (vy - y * .033 * dt) * damping;
        offsets[k] = x + vx * dt;
        offsets[k+1] = y + vy * dt;
        offsets[k+2] = vx;
        offsets[k+3] = vy;
      }
      if (cursor) previous = cursor;
      cursor = null;
      draw();
      tick = requestAnimationFrame(update);
    }
    function blow(x, y, radius, strength) {
      if (paused()) return;
      if (performance.now() - lastImpulse > 90) previous = null;
      lastImpulse = performance.now();
      cursor = {x, y, radius, strength};
      board.classList.add('disturbed');
      if (!tick) tick = requestAnimationFrame(update);
    }
    function scatter(event) {
      const rect = canvas.getBoundingClientRect();
      blow((event.clientX-rect.left)*700/rect.width, (event.clientY-rect.top)*510/rect.height,
           92, event.type === 'pointerdown' ? 38 : 14);
    }
    function preference() {
      button.hidden = paused();
      canvas.classList.toggle('active', !paused());
      settle();
    }
    canvas.addEventListener('pointermove', scatter);
    canvas.addEventListener('pointerdown', scatter);
    canvas.addEventListener('pointerleave', () => { previous = null; });
    button.addEventListener('click', () => {
      previous = null;
      blow(340, 201, 267, 64);
    });
    document.addEventListener('motionchange', preference);
    new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting && tick) settle();
    }).observe(canvas);
    preference();
    board.classList.add('painted');
  }

  mountChip();
})();
