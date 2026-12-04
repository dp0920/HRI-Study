import { displayToFrame } from "./coords.js";
import { drawOverlay, drawMinimap } from "./overlay.js";
import { headTransform } from "./head.js";
import { SEND_EVERY_MS, canVibrate, firstPad, leftStick, padName, rumble } from "./gamepad.js";

const KEYS = {
  w: "tilt_up", s: "tilt_down",
  n: "new_maze", c: "recalibrate", p: "screenshot", f: "save_frame",
};
const SPHERO_LABELS = {
  disconnected: "disconnected", connecting: "connecting…", connected: "connected",
  rolling: "rolling…", error: "couldn't connect",
};
const $ = (id) => document.getElementById(id);
let state = null;
let socket = null;
let track = null;       // the tracked Sphero and the trial clock, ~15 times a second
let replayUntil = 0;    // log lines re-sent when the page connects are not shown as warnings
let toastTimer = null;

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.onopen = () => {
    $("conn").textContent = "connected";
    $("log").replaceChildren(); // the server re-sends recent log lines
    replayUntil = Date.now() + 1500;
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

  $("banner").textContent = (s.step <= 3 ? `Step ${s.step} of 3: ` : "") + s.prompt;
  $("banner").className = s.phase === "DONE" ? "done" : "";
  renderSetup(s);
  renderSphero(s.sphero);
  renderStudy(s.study);
  renderSession(s.survey);

  drawOverlay($("overlay"), s, track);
  drawMinimap($("minimap"), s);
  $("minimap-caption").textContent = s.maze
    ? `Maze ${s.maze.id} · ${s.maze.cols} × ${s.maze.rows} · cells ${(s.maze.cell_mm / 10).toFixed(1)} cm`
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
    ? "Tilt the head until the floor, the Sphero and the marker are all in view."
    : "Point the camera at the floor so the Sphero and the marker are both in view.";

  $("corner-list").replaceChildren(...s.corner_names.map((name, i) => {
    const li = document.createElement("li");
    li.textContent = name;
    li.className = i < s.clicks.length ? "done" : i === s.clicks.length ? "current" : "";
    return li;
  }));

  const cm = s.maze ? (s.maze.cell_mm / 10).toFixed(1) : null;
  $("check-text").textContent = s.maze
    ? `Maze ${s.maze.id}: ${s.maze.cols} × ${s.maze.rows}, cells ${cm} cm, lying just beyond the marker. It should look like it lies flat on the floor. Put the Sphero on the gap in the far wall for the first trial; after that, each trial starts where the last one finished (trials alternate direction).`
    : `Maze ${s.bank.id} doesn't fit in view beyond the marker. Move the marker nearer the camera, or aim the camera so more floor is in view, then detect again.`;
  $("accept").disabled = !s.maze;
  $("done-text").textContent = s.maze
    ? `Ready: maze ${s.maze.id}, ${s.maze.cols} × ${s.maze.rows}, cells ${cm} cm. Each trial runs from the gap the Sphero is at to the other one (far-left or near-right), so it starts the next trial where the last one ended.`
    : "The maze doesn't fit. Clear the floor end or move the marker nearer the camera.";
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
  $("aim-status").hidden = !linked;
  $("aim-status").textContent = sp.aim_offset
    ? `Aimed: headings turned by ${sp.aim_offset}° so up on the stick is away from the camera.`
    : "Not aimed: click Aim (it rolls forward a moment, once the camera sees its light) so the stick is camera-centric.";
  document.querySelectorAll("#sphero-connected button").forEach((b) => { b.disabled = busy; });
}

function renderStudy(st) {
  $("study").hidden = !st;
  if (!st) return;
  if (!$("condition").children.length) {
    $("condition").append(new Option("Planned (random order, its own maze)", "auto"));
    for (const c of st.conditions) $("condition").append(new Option(c, c));
  }
  renderMazePicker(state.bank, st.running);
  if (document.activeElement !== $("participant") && !$("participant").value) $("participant").value = st.participant;
  renderTrial(st);
}

// The maze for the next trial: one of the study's fixed mazes. Locked while a trial runs.
function renderMazePicker(bank, running) {
  const picker = $("maze");
  if (picker.children.length !== bank.ids.length) {
    picker.replaceChildren(...bank.ids.map((id) => new Option(`Maze ${id}`, id)));
    picker.onchange = () => command("maze", { id: Number(picker.value) });
  }
  picker.value = bank.id;
  picker.disabled = running;
}

// The participant's clock: m:ss, red for the last 10 seconds, only while a trial runs.
function renderTimer(t) {
  const left = t.running ? t.seconds_left : null;
  $("timer").hidden = left == null;
  if (left == null) return;
  $("timer").textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  $("timer").classList.toggle("low", left <= 10);
}

function renderTrial(t) {
  renderTimer(t);
  const goal = t.goal === "far" ? "to far-left" : "to near-right";
  $("trial-status").textContent = t.running ? `trial ${t.trial} · maze ${t.maze} · ${goal} · ${t.seconds_left} s left`
    : t.trial ? `trial ${t.trial} done` : "no trial";
  $("trial-status").className = `pill ${t.running ? "running" : ""}`;
  $("trial-start").disabled = t.running;
  $("trial-end").disabled = !t.running;
  $("participant").disabled = $("condition").disabled = t.running;
  $("trial-stats").textContent = t.trial ? `${t.condition}, maze ${t.maze}: ${t.warnings} warnings, ${t.bumps} bumps` : "";
}

let surveyDefs = null;
let surveyDefsLoad = null;
let currentRound = null;

async function renderSession(sv) {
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
  $("results-dir").textContent = sv.results.dir;

  const started = Boolean(sv.participant);
  $("session-body").hidden = !started;
  $("session-hint").textContent = started
    ? `Session: ${sv.participant}, order ${sv.order}. Start session again to switch participant.`
    : "Type the participant ID in the Study panel, pick the next order, then start.";
  if (started && document.activeElement !== $("order")) $("order").value = String(sv.order);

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
  const calibrated = state.phase === "CHECK" || state.phase === "DONE";
  $("track-status").textContent = !calibrated ? ""
    : msg.sphero ? "Tracking the Sphero: its ring is on the video."
      : "Not seeing the Sphero's light (it should glow magenta): no warnings, no slowing, no wall bumps.";
  drawOverlay($("overlay"), state, track);
  if (state.study) renderTrial({ ...state.study, ...msg.study });
}

// A predicted wall hit: give the warning and tell the server whether it played (it is logged).
async function onSignal(msg) {
  const result = await rumble(firstPad(navigator.getGamepads()), msg);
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

// A warning or error from the server, big and at the top for a few seconds: the log is easy to miss.
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 7000);
}

function addLog(record) {
  if ((record.level === "warn" || record.level === "error") && Date.now() > replayUntil) toast(record.text);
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

// Clicks on the video: the marker's corners while calibrating, the floor's end afterwards.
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
$("sphero-connect").onclick = () => command("sphero_connect", { toy: $("sphero-name").value });
// Vibrates the controller now, with no trial, and says in the log whether it worked.
$("test-rumble").onclick = async () => {
  const result = await rumble(firstPad(navigator.getGamepads()), state.study.rumble);
  addLog({ time: new Date().toLocaleTimeString(), level: result.ok ? "info" : "warn", text: result.ok ? "Test vibration: played" : `Test vibration didn't play: ${result.note}` });
};
$("trial-start").onclick = () => command("trial_start", { participant: $("participant").value, condition: $("condition").value });

document.onkeydown = (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return; // leave browser shortcuts alone
  if (event.target.matches("input, textarea, select")) {
    if (event.key === "Enter" && event.target.id === "sphero-name") $("sphero-connect").click();
    return;
  }
  const name = KEYS[event.key.toLowerCase()];
  if (name) {
    event.preventDefault();
    // a held key repeats ~30 times a second; each tilt is a 0.3 s head move, so repeats make the head judder
    if (event.repeat && (name === "tilt_up" || name === "tilt_down")) return;
    command(name);
  }
};

connect();
requestAnimationFrame(pollPad);
