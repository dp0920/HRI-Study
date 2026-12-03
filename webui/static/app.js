import { displayToFrame } from "./coords.js";
import { drawOverlay, drawMinimap } from "./overlay.js";
import { headTransform } from "./head.js";
import { SEND_EVERY_MS, beep, canVibrate, firstPad, leftStick, padName, rumble } from "./gamepad.js";

const KEYS = {
  w: "tilt_up", s: "tilt_down", "=": "cell_bigger", "+": "cell_bigger", "-": "cell_smaller",
  n: "new_maze", c: "recalibrate", p: "screenshot", f: "save_frame",
};
const SPHERO_LABELS = {
  disconnected: "disconnected", connecting: "connecting…", connected: "connected",
  rolling: "rolling…", error: "couldn't connect",
};
const $ = (id) => document.getElementById(id);
let state = null;
let socket = null;
let sizeFilled = false; // fill the size inputs from the server once, then leave them to the user
let track = null;       // the tracked Sphero and the trial clock, ~15 times a second
let audio = null;       // Web Audio for the beep, started by the first click or key press

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onopen = () => {
    $("conn").textContent = "connected";
    $("log").replaceChildren(); // the server re-sends recent log lines
  };
  socket.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "state") render(msg.state);
    if (msg.type === "log") addLog(msg);
    if (msg.type === "track") onTrack(msg);
    if (msg.type === "signal") onSignal(msg);
  };
  socket.onclose = () => {
    $("conn").textContent = "disconnected, retrying…";
    $("banner").className = "offline";
    $("banner").textContent = "Lost connection to the server. Is python -m webui still running?";
    setTimeout(connect, 1000);
  };
}

function send(msg) {
  if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(msg));
}

function command(name, args = {}) {
  send({ type: "command", name, ...args });
  if (name === "tilt_up" || name === "tilt_down") flashArrow(name === "tilt_up");
}

function render(s) {
  state = s;
  document.body.classList.toggle("has-head", s.has_head);
  $("video-box").style.aspectRatio = `${s.frame.width} / ${s.frame.height}`;

  $("banner").textContent = (s.step <= 4 ? `Step ${s.step} of 4: ` : "") + s.prompt;
  $("banner").className = s.phase === "DONE" ? "done" : "";
  renderSetup(s);
  renderSphero(s.sphero);
  renderStudy(s.study);
  renderSession(s.survey, s);

  drawOverlay($("overlay"), s, track);
  drawMinimap($("minimap"), s);
  $("minimap-caption").textContent = s.maze
    ? `${s.maze.cols} × ${s.maze.rows} · cells ${(s.maze.cell_mm / 10).toFixed(1)} cm (${s.k} Spheros)`
    : "No maze yet";
  $("head-shape").style.transform = headTransform({ pitch: s.pitch }).css;
  $("pitch").textContent = `pitch ${s.pitch}° (${s.backend})`;
}

function renderSetup(s) {
  document.querySelectorAll("#steps li").forEach((li) => {
    const n = Number(li.dataset.step);
    li.className = n < s.step ? "done" : n === s.step ? "current" : "";
  });
  document.querySelectorAll(".panel").forEach((p) => { p.hidden = p.dataset.phase !== s.phase; });

  $("aim-text").textContent = s.has_head
    ? "Tilt the head until the floor, the Sphero and your rectangle are all in view."
    : "Point the camera at the floor so the Sphero and your rectangle are both in view.";

  if (!sizeFilled || s.phase !== "SIZE") {
    $("rect-w").value = s.rect_mm[0];
    $("rect-d").value = s.rect_mm[1];
    sizeFilled = s.phase === "SIZE";
  }
  if (!$("presets").children.length) {
    for (const [name, [w, d]] of Object.entries(s.rect_presets)) {
      const b = document.createElement("button");
      b.textContent = name;
      b.onclick = () => { $("rect-w").value = w; $("rect-d").value = d; };
      $("presets").append(b);
    }
  }

  $("corner-list").replaceChildren(...s.corner_names.map((name, i) => {
    const li = document.createElement("li");
    li.textContent = name;
    li.className = i < s.clicks.length ? "done" : i === s.clicks.length ? "current" : "";
    return li;
  }));

  const cm = s.maze ? (s.maze.cell_mm / 10).toFixed(1) : null;
  $("check-text").textContent = s.maze
    ? `Put the Sphero inside one of the green cells. Each cell should be about ${s.k} Spheros wide (${cm} cm), and the maze should look like it lies flat on the floor.`
    : "No maze fits on the visible floor. Try smaller cells, or aim the camera lower and click the corners again.";
  $("accept").disabled = !s.maze;
  $("done-text").textContent = s.maze
    ? `Ready: ${s.maze.cols} × ${s.maze.rows} maze, cells ${cm} cm. The entrance is far-left, the exit near-right.`
    : "No maze fits. Use smaller cells or clear the floor end.";
  $("clear-end").hidden = !s.floor_end;
}

function renderSphero(sp) {
  $("sphero").hidden = !sp;
  if (!sp) return;
  $("sphero-status").textContent = SPHERO_LABELS[sp.status] + (sp.battery != null ? ` · ${sp.battery}%` : "");
  $("sphero-status").className = `pill ${sp.status}`;
  const linked = sp.status === "connected" || sp.status === "rolling";
  const busy = sp.status === "connecting" || sp.status === "rolling";
  if (document.activeElement !== $("sphero-name") && !$("sphero-name").value) $("sphero-name").value = sp.name;
  $("sphero-name").disabled = linked || busy;
  $("sphero-connect").hidden = linked;
  $("sphero-connect").disabled = busy;
  $("sphero-connected").hidden = !linked;
  $("sphero-roll-hint").hidden = !linked;
  document.querySelectorAll("#sphero-connected button").forEach((b) => { b.disabled = busy; });
}

function renderStudy(st) {
  $("study").hidden = !st;
  if (!st) return;
  if (!$("condition").children.length) {
    for (const c of st.conditions) {
      const option = document.createElement("option");
      option.value = option.textContent = c;
      $("condition").append(option);
    }
  }
  if (document.activeElement !== $("participant") && !$("participant").value) $("participant").value = st.participant;
  if (st.running) $("condition").value = st.condition;
  renderTrial(st);
}

function renderTrial(t) {
  $("trial-status").textContent = t.running ? `trial ${t.trial} · ${t.seconds_left} s left`
    : t.trial ? `trial ${t.trial} done` : "no trial";
  $("trial-status").className = `pill ${t.running ? "running" : ""}`;
  $("trial-start").disabled = t.running;
  $("trial-end").disabled = !t.running;
  $("participant").disabled = $("condition").disabled = t.running;
  $("trial-stats").textContent = t.trial ? `${t.condition}: ${t.warnings} warnings, ${t.bumps} bumps` : "";
}

// ---- session & surveys: the participant's order, which feedback each round uses, the forms ----
let surveyDefs = null;        // orders and conditions, from /api/survey
let surveyDefsLoad = null;    // the one fetch of them
let currentRound = null;      // the round the researcher last set up

async function renderSession(sv, s) {
  $("session").hidden = !sv;
  if (!sv) return;
  surveyDefsLoad ||= fetch("/api/survey").then((r) => r.json()).then((defs) => {
    for (const [n, letters] of Object.entries(defs.orders)) {
      const names = letters.map((l) => defs.conditions[l].name);
      $("order").append(new Option(`${n}: ${names.join(" → ")}`, n));
    }
    surveyDefs = defs;
  });
  await surveyDefsLoad;
  if (sv !== state.survey) return;  // a newer state arrived while loading
  const sheet = sv.sheet;
  $("sheet-status").textContent = !sheet.configured ? "CSV only"
    : sheet.unsent ? `${sheet.unsent} waiting for Google Sheet` : "Google Sheet ✓";
  $("sheet-status").className = `pill ${!sheet.configured ? "" : sheet.unsent ? "sheet-wait" : "sheet-ok"}`;
  $("sheet-status").title = sheet.error || (sheet.configured ? "" : "Answers are saved to results/. Set up google_sheet.json to send them to a Google Sheet.");

  const started = Boolean(sv.participant);
  $("session-body").hidden = !started;
  $("session-hint").textContent = started
    ? `Session: ${sv.participant}, order ${sv.order}. Start session again to switch participant.`
    : "Type the participant ID in the Study panel, pick the next order, then start.";
  if (started && document.activeElement !== $("order")) $("order").value = String(sv.order);
  $("study-k-row").hidden = s.k === surveyDefs.study_k;
  $("study-k-text").textContent = `Cells are ${s.k} Spheros; the study uses ${surveyDefs.study_k}.`;

  const done = new Set(sv.done);
  document.querySelectorAll(".survey-btn").forEach((b) => b.classList.toggle("submitted", done.has(b.dataset.part)));
  $("plan").tBodies[0].replaceChildren(...sv.plan.map((r) => {
    const tr = document.createElement("tr");
    tr.className = r.round === currentRound ? "current" : "";
    const label = r.round === "practice" ? "Practice" : `${r.round}`;
    const setUp = button("Set up", () => setUpRound(r));
    setUp.title = "Pick this feedback in the Study panel, make a new maze, and show what to read aloud";
    const buttons = [setUp];
    if (r.round !== "practice") buttons.push(surveyButton("Part B", "B", r.round, done));
    buttons.push(surveyButton("Log", "log", r.round, done));
    tr.append(cell(label), cell(`${r.letter}: ${r.name}`), cell(...buttons));
    return tr;
  }));
  const current = sv.plan.find((r) => r.round === currentRound);
  $("read-aloud").hidden = !current;
  if (current) $("read-aloud").textContent = `Read aloud: "${current.read_aloud}"`;
}

function cell(...children) {
  const td = document.createElement("td");
  td.append(...children);
  return td;
}

function button(text, onclick) {
  const b = document.createElement("button");
  b.textContent = text;
  b.onclick = onclick;
  return b;
}

function surveyButton(text, part, round, done) {
  const b = button(text, () => openSurvey(part, round));
  b.classList.toggle("submitted", done.has(`${part}:${round}`));
  return b;
}

function openSurvey(part, round) {
  const query = new URLSearchParams({ part, ...(round ? { round } : {}) });
  window.open(`/survey?${query}`, "_blank");
}

function setUpRound(r) {
  currentRound = r.round;
  $("condition").value = r.study;
  command("new_maze");
}

$("session-start").onclick = () => command("session_start", { participant: $("participant").value, order: $("order").value });
document.querySelectorAll(".survey-btn").forEach((b) => { b.onclick = () => openSurvey(b.dataset.part); });

// ~15 times a second: where the camera sees the Sphero, and the trial clock.
function onTrack(msg) {
  track = msg;
  if (!state) return;
  drawOverlay($("overlay"), state, track);
  if (state.study) renderTrial({ ...state.study, ...msg.study });
}

// A predicted wall hit: give the warning and tell the server whether it played (it is logged).
async function onSignal(msg) {
  const result = msg.kind === "haptic" ? await rumble(firstPad(navigator.getGamepads()), msg) : beep(audio, msg);
  send({ type: "command", name: "signal_result", id: msg.id, kind: msg.kind, ...result });
}

// The controller: send the left stick 10 times a second while one is connected, and a centred
// stick when it goes away. Browsers pause this loop in a hidden tab; the server then stops the Sphero.
let lastSent = 0;
let padWasThere = false;
let padText = null;
function pollPad(now) {
  const pad = firstPad(navigator.getGamepads ? navigator.getGamepads() : []);
  const text = pad ? `Controller: ${padName(pad)}${canVibrate(pad) ? "" : " (this browser can't vibrate it)"}`
    : "No controller: connect it, then press any button on it";
  if (text !== padText) $("pad-status").textContent = padText = text;
  if (pad && now - lastSent >= SEND_EVERY_MS) {
    send({ type: "command", name: "drive", ...leftStick(pad) });
    lastSent = now;
  } else if (!pad && padWasThere) {
    send({ type: "command", name: "drive", x: 0, y: 0 });
  }
  padWasThere = Boolean(pad);
  requestAnimationFrame(pollPad);
}

function startAudio() {
  if (!audio) audio = new AudioContext();
  if (audio.state === "suspended") audio.resume();
}

function addLog(record) {
  const log = $("log");
  const li = document.createElement("li");
  const time = document.createElement("time");
  time.textContent = record.time;
  li.className = record.level;
  li.append(time, record.text);
  log.append(li);
  if (log.children.length > 200) log.firstChild.remove();
  log.scrollTop = log.scrollHeight;
}

// Small arrows next to the head; red if the head is already at its limit.
let arrowTimer;
function flashArrow(up) {
  const atLimit = state && (up ? state.pitch <= -state.pitch_limit : state.pitch >= state.pitch_limit);
  $("arrow").textContent = up ? "▲" : "▼";
  $("arrow").className = atLimit ? "limit" : "";
  clearTimeout(arrowTimer);
  arrowTimer = setTimeout(() => { $("arrow").textContent = ""; }, 500);
}

// Clicks on the video: corners while calibrating, the floor's end afterwards.
$("video-box").onclick = (event) => {
  if (!state) return;
  const r = $("video").getBoundingClientRect();
  const p = displayToFrame(event.clientX - r.left, event.clientY - r.top, r, state.frame);
  if (p) send({ type: "click", x: p.x, y: p.y });
};

// If the video stream drops, try again in a second.
$("video").onerror = () => setTimeout(() => { $("video").src = `/video.mjpg?${Date.now()}`; }, 1000);

new ResizeObserver(() => { if (state) drawOverlay($("overlay"), state, track); }).observe($("video-box"));

document.querySelectorAll("[data-cmd]").forEach((button) => {
  button.onclick = () => command(button.dataset.cmd);
});
$("size-next").onclick = () => command("next", { w: $("rect-w").value, d: $("rect-d").value });
$("sphero-connect").onclick = () => command("sphero_connect", { toy: $("sphero-name").value });
$("trial-start").onclick = () => command("trial_start", { participant: $("participant").value, condition: $("condition").value });
document.addEventListener("pointerdown", startAudio);
document.addEventListener("keydown", startAudio);

document.onkeydown = (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return; // leave browser shortcuts alone
  if (event.target.matches("input, textarea, select")) {
    if (event.key === "Enter" && event.target.id.startsWith("rect-")) $("size-next").click();
    if (event.key === "Enter" && event.target.id === "sphero-name") $("sphero-connect").click();
    return;
  }
  const name = KEYS[event.key.toLowerCase()];
  if (name) {
    event.preventDefault();
    command(name);
  }
};

connect();
requestAnimationFrame(pollPad);
