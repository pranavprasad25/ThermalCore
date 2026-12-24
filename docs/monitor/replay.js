// The table is also the no-script version. Plot the same recorded samples,
// retaining the first observation on CPU 4 at the instant of the move.
(() => {
  'use strict';
  const root = document.querySelector('.trace');
  const $ = selector => root.querySelector(selector);
  const frames = Array.from(root.querySelectorAll('tbody tr'), row =>
    Array.from(row.cells, cell => Number(cell.textContent)));
  const last = frames.length-1;
  const seek = $('#seek');
  const play = $('#play');
  const chart = $('.chart');
  const x = seconds => seconds/frames[last][0]*600;
  const y = celsius => (62-celsius)*12;
  const line = col => frames.map(([time,...rest],i) =>
    (i ? 'L' : 'M') + x(time).toFixed(2) + ' ' + y(rest[col-1])).join(' ');
  for (const [name,col] of [['source',2],['dest',3]]) {
    const path = line(col);
    $('#'+name+'-line').setAttribute('d',path);
    $('#'+name+'-area').setAttribute('d',path+' L600 168H0Z');
  }
  seek.max = last;
  let index = Number(seek.value);
  let timer = 0;
  let resume = false;

  function show(i) {
    index = i;
    const [time, cpu, first, second] = frames[i];
    seek.value = i;
    const change = i > 0 && frames[i-1][1] !== cpu;
    $('#elapsed').textContent = time.toFixed(2) + ' s';
    $('#first').textContent = first.toFixed(1) + ' °C';
    $('#second').textContent = second.toFixed(1) + ' °C';
    const status = change ? 'Moved to CPU ' : 'Running on CPU ';
    if ($('#status').textContent !== status + cpu) $('#status').textContent = status + cpu;
    seek.setAttribute('aria-valuetext', time.toFixed(2) + ' seconds. ' + status + cpu +
      '. CPU 2 at ' + first + ' degrees Celsius. CPU 4 at ' + second + ' degrees Celsius.');
    $('#time-marker').setAttribute('transform', 'translate('+x(time)+' 0)');
    for (const [name,temp] of [['hot',first],['cool',second]]) {
      const dot = $('.plot-area i.'+name);
      dot.style.left = (x(time)/6)+'%';
      dot.style.top = (y(temp)/1.68)+'%';
    }
  }
  function control(label, running) {
    root.classList.toggle('running',running);
    play.setAttribute('aria-label',label);
    play.title = label;
    play.querySelector('path').setAttribute('d',running?'M4 3h4v14H4zM12 3h4v14h-4z':'M5 2v16l12-8Z');
  }
  function stop() {
    clearTimeout(timer);
    timer = 0;
    resume = index !== last;
    control(resume ? 'Continue' : 'Play again',false);
  }
  function next() {
    if (index === last) {
      stop();
      return;
    }
    const delay = 1000*(frames[index+1][0]-frames[index][0]);
    timer = setTimeout(() => {
      show(index+1);
      next();
    },delay);
  }
  play.addEventListener('click', () => {
    if (timer) return stop();
    if (!resume) show(0);
    control('Pause',true);
    next();
  });
  seek.addEventListener('input', () => {
    show(Number(seek.value));
    stop();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && timer) stop();
  });
  show(index);
  control('Play recording',false);
  chart.hidden = $('.playback').hidden = false;
})();
