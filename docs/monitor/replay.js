// Every readout comes from the same time-stamped table as the two charts.
(() => {
  'use strict';
  const root=document.querySelector('.trace');
  const $=selector=>root.querySelector(selector);
  const rows=Array.from(root.querySelectorAll('tbody tr'));
  const frames=rows.map(row=>Array.from(row.cells,cell=>Number(cell.textContent)));
  const last=frames.length-1;
  const move=frames.findIndex(sample=>sample[1]!==frames[0][1]);
  const seek=$('#seek'), play=$('#play'), rate=$('#rate');
  const units=[' °C','%'];
  const x=seconds=>seconds/frames[last][0]*600;
  let channel=0, index=move, timer=0, speed=1, position=0, started=0, resume=false;
  const y=value=>channel ? 168*(1-value/100) : (62-value)*12;
  const format=value=>value.toFixed(channel?0:1)+units[channel];

  function plot() {
    for (const [prefix,col] of [['source',2],['dest',3]]) {
      const path=frames.map((f,i)=>(i?'L':'M')+x(f[0]).toFixed(2)+' '+y(f[col+channel*2]).toFixed(2)).join(' ');
      $('#'+prefix+'-line').setAttribute('d',path);
      $('#'+prefix+'-area').setAttribute('d',path+' L600 168H0Z');
    }
    const labels=channel ? ['100%','50%','0%'] : ['62 °C','55 °C','48 °C'];
    $('.ticks').querySelectorAll('span').forEach((el,i)=>el.textContent=labels[i]);
    $('#temperature').setAttribute('aria-pressed',String(!channel));
    $('#load').setAttribute('aria-pressed',String(!!channel));
  }
  function show(i) {
    rows[index].removeAttribute('aria-current');
    rows[i].setAttribute('aria-current','true');
    index=i;
    const sample=frames[i];
    const [time,cpu]=sample;
    const first=sample[2+channel*2], second=sample[3+channel*2];
    seek.value=i;
    $('#elapsed').textContent=time.toFixed(2)+' s';
    $('#first').textContent=format(first);
    $('#second').textContent=format(second);
    const status=(i===move?'Moved to CPU ':'Running on CPU ')+cpu;
    if ($('#status').textContent!==status) $('#status').textContent=status;
    seek.setAttribute('aria-valuetext',time.toFixed(2)+' seconds. '+status+
      '. CPU 2 at '+format(first)+'. CPU 4 at '+format(second)+'.');
    $('#time-marker').setAttribute('transform','translate('+x(time)+' 0)');
    for (const [name,value] of [['hot',first],['cool',second]]) {
      const dot=$('.plot-area i.'+name);
      dot.style.left=x(time)/6+'%';
      dot.style.top=y(value)/1.68+'%';
    }
  }
  function control(label,running) {
    root.classList.toggle('running',running);
    play.setAttribute('aria-label',label);
    play.title=label;
    play.querySelector('path').setAttribute('d',running?'M4 3h4v14H4zM12 3h4v14h-4z':'M5 2v16l12-8Z');
  }
  function freeze() {
    if (timer) position=Math.min(frames[last][0],position+(performance.now()-started)*speed/1000);
    clearTimeout(timer);
    timer=0;
    resume=index<last;
    control(resume?'Continue':'Play again',false);
  }
  function tick() {
    const elapsed=position+(performance.now()-started)*speed/1000;
    let i=index;
    while (i<last && frames[i+1][0]<=elapsed+.001) i++;
    if (i!==index) show(i);
    if (i===last) return freeze();
    timer=setTimeout(tick,Math.max(1,1000*(frames[i+1][0]-elapsed)/speed));
  }
  function run() {
    started=performance.now();
    control('Pause',true);
    tick();
  }
  function jump(i) {
    freeze();
    position=frames[i][0];
    show(i);
    resume=i<last;
    control(resume?'Continue':'Play again',false);
  }
  play.addEventListener('click',()=>{
    if (timer) return freeze();
    if (!resume) jump(0);
    run();
  });
  seek.addEventListener('input',()=>jump(Number(seek.value)));
  $('#handoff').addEventListener('click',()=>jump(move));
  for (const [i,id] of ['#temperature','#load'].entries()) {
    $(id).addEventListener('click',()=>{
      if (i===channel) return;
      channel=i;
      plot();
      show(index);
    });
  }
  rate.addEventListener('click',()=>{
    const playing=!!timer;
    if (playing) freeze();
    speed=speed===1 ? 2 : speed===2 ? .5 : 1;
    rate.textContent=speed+'×';
    rate.setAttribute('aria-label','Playback speed, '+speed+' times');
    if (playing) run();
  });
  document.addEventListener('visibilitychange',()=>{if (document.hidden && timer) freeze();});
  const watch=document.querySelector('.watch');
  // On phones the introduction and graph stack. Bring the controls into view on play.
  const compact=matchMedia('(max-width: 840px)');
  const target=()=>{ watch.hash=compact.matches?'replay':'recording'; };
  compact.addEventListener('change',target);
  target();
  watch.addEventListener('click',e=>{
    if (e.ctrlKey||e.metaKey||e.shiftKey||e.altKey) return;
    jump(0);
    run();
  });
  seek.max=last;
  plot();
  show(move);
  control('Play recording',false);
  for (const el of root.querySelectorAll('.chart,.playback,.metrics,#handoff')) el.hidden=false;
})();
