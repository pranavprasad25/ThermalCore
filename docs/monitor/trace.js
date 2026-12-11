// The seven consecutive samples from the same-class Windows handoff recording.
const samples = [
  [64.5, 54.5, "Worker on CPU 6"],
  [62.5, 54.5, "Worker on CPU 6"],
  [62.5, 55.5, "Worker on CPU 6"],
  [65.5, 55.5, "Worker on CPU 6"],
  [66.5, 55.5, "Worker on CPU 6"],
  [67.5, 52.5, "CPU 6 → CPU 10"],
  [62.5, 54.5, "Worker on CPU 10"],
];
const replay = document.getElementById("replay");
let timer;

function showSample(index) {
  const [source, destination, decision] = samples[index];
  document.getElementById("source").textContent = source.toFixed(1);
  document.getElementById("dest").textContent = destination.toFixed(1);
  document.getElementById("decision").textContent = decision;
  const x = Math.round(10 + index * 380 / (samples.length - 1));
  document.getElementById("marker").setAttribute("transform", `translate(${x} 0)`);
  document.getElementById("hot-point").setAttribute("cy", 360 - source * 5);
  document.getElementById("cool-point").setAttribute("cy", 360 - destination * 5);
}

function stopPlayback() {
  clearInterval(timer);
  timer = undefined;
  replay.textContent = "▶  Replay trace";
}

replay.hidden = false;
replay.addEventListener("click", () => {
  if (timer !== undefined) {
    stopPlayback();
    return;
  }
  let index = 0;
  showSample(index);
  replay.textContent = "■  Stop replay";
  timer = setInterval(() => {
    showSample(++index);
    if (index === samples.length - 1) stopPlayback();
  }, 1100);
});
