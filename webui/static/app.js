import { drawOverlay } from "./overlay.js";
import { SEND_EVERY_MS, firstPad, leftStick, rumble } from "./gamepad.js";
import { beep, unlockSound } from "./sound.js";
import { guide, roundLabel } from "./guide.js";

// Browsers allow sound only after a click or key press on the page.
for (const ev of ["pointerdown", "keydown"]) document.addEventListener(ev, unlockSound);

const KEYS = { w: "tilt_up", s: "tilt_down", c: "recalibrate", f: "save_frame" };
const SPHERO_LABELS = {
  disconnected: "disconnected", connecting: "connecting…", connected: "connected",
  rolling: "rolling…", error: "couldn't connect",
};
const ENDINGS = { exit: "reached the exit", timeout: "time ran out", ended: "ended by you" };
const $ = (id) => document.getElementById(id);
let state = null;
let socket = null;
let track = null;       // the latest tracked position and trial clock
let replayUntil = 0;    // log lines replayed on connect aren't shown as warnings
let toastTimer = null;

// connect to web socket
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
}

let awaitingSession = false;  // Start session was clicked

function render(s) {
  state = s;
  if (awaitingSession) awaitingSession = newSession = false;
  document.body.classList.toggle("has-head", s.has_head);
  $("video-box").style.aspectRatio = `${s.frame.width} / ${s.frame.height}`;
  $("banner").textContent = (s.step <= 2 ? `Step ${s.step} of 2: ` : "") + s.prompt;
  $("banner").className = s.phase === "DONE" ? "done" : "";
  renderSetup(s);
  renderSphero(s.sphero);
  // start the study
  if (s.study) renderTimer(s.study);
  if (s.survey) loadSurveyDefs();
  renderGuide();
  drawOverlay($("overlay"), s, track);
}

function renderSetup(s) {
  document.querySelectorAll("#steps li").forEach((li) => {
    const n = Number(li.dataset.step);
    li.className = n < s.step ? "done" : n === s.step ? "current" : "";
  });
  document.querySelectorAll(".panel").forEach((p) => { p.hidden = p.dataset.phase !== s.phase; });
  $("accept").disabled = !s.maze;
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
  $("aim-status").hidden = !linked;
  $("aim-status").textContent = sp.aim_offset
    ? `Aimed: headings turned by ${sp.aim_offset}° so up on the stick is away from the camera.`
    : "Not aimed: click Aim once the camera sees its light, so up on the stick is away from the camera.";
  document.querySelectorAll("#sphero-connected button").forEach((b) => { b.disabled = busy; });
}

// The participant's clock on the video, red for the last 10 seconds.
function renderTimer(t) {
  const left = t.running ? t.seconds_left : null;
  $("timer").hidden = left == null;
  if (left == null) return;
  $("timer").textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
  $("timer").classList.toggle("low", left <= 10);
}

// The survey definitions
let surveyDefs = null;
let surveyDefsLoad = null;
function loadSurveyDefs() {
  surveyDefsLoad ||= fetch("/api/survey").then((r) => r.json()).then((defs) => {
    surveyDefs = defs;
    fillOrders();
  });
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

// 15ish times a second: where the camera sees the Sphero, and the trial clock.
function onTrack(msg) {
  track = msg;
  if (!state) return;
  drawOverlay($("overlay"), state, track);
  if (state.study) renderTimer({ ...state.study, ...msg.study });
  renderGuide(msg.study);
}

// the study guide (logic in guide.js)
let guideKey = null;
let newSession = false;
let mazeAsked = null;
const gParticipant = Object.assign(document.createElement("input"),
  { placeholder: "P01", spellcheck: false, autocomplete: "off", id: "g-participant" });
const gOrder = Object.assign(document.createElement("select"), { id: "g-order" });

function renderGuide(live) {
  if (!state) return;
  const tracking = Boolean(track?.sphero);
  const pad = Boolean(firstPad(navigator.getGamepads ? navigator.getGamepads() : []));
  const { progress, step } = guide(state, { pad, tracking, newSession });
  const sv = state.survey;

  $("guide-who").hidden = !sv?.participant || newSession;
  $("guide-who").textContent = sv?.participant ? `${sv.participant} · order ${sv.order}` : "";
  const items = progress.map((p) => `<li class="${p.status}">${p.label}</li>`).join("");
  if ($("guide-progress").innerHTML !== items) $("guide-progress").innerHTML = items;

  const key = JSON.stringify([step.id, step.round?.round, step.maze, step.trial?.trial, sv?.done,
  sv?.participant, newSession, state.bank?.id, state.maze?.id]);
  if (key !== guideKey) {
    guideKey = key;
    buildGuideCard(step);
  }
  // the parts that change between rebuilds
  if (step.id === "session") {
    $("guide-checks").replaceChildren(...step.checks.map((c) => {
      const li = document.createElement("li");
      li.className = c.ok ? "ok" : "not";
      li.textContent = c.label;
      return li;
    }));
  }
  if (step.id === "trial") {
    $("guide-tracking").textContent = tracking ? "The camera sees the Sphero."
      : "The camera can't see the Sphero: check its light is on and it is in view.";
    $("guide-tracking").className = tracking ? "hint ok" : "hint not";
    if (state.bank.id !== step.maze && mazeAsked !== `${step.round.round}:${step.maze}`) {
      mazeAsked = `${step.round.round}:${step.maze}`;
      command("maze", { id: step.maze });
    }
  }
  if (step.id === "running") {
    const left = (live || state.study).seconds_left;
    if (left != null) $("guide-seconds").textContent = `${left} s left`;
  }
}

function para(text, className = "") {
  const p = document.createElement("p");
  p.textContent = text;
  if (className) p.className = className;
  return p;
}

function labelled(text, input) {
  const row = document.createElement("div");
  row.className = "row";
  const label = document.createElement("label");
  label.append(text, input);
  row.append(label);
  return row;
}

function buildGuideCard(step) {
  const sv = state.survey;
  const body = [], actions = [];
  const primary = (text, onclick) => { const b = button(text, onclick); b.classList.add("primary"); actions.push(b); return b; };
  $("guide-title").textContent = step.title;
  switch (step.id) {
    case "no-surveys":
      body.push(para("This app was started without the surveys, so the guide can't run a session."));
      break;
    case "setup":
      body.push(para("Work through the Setup panel below: aim the camera, detect the marker and check the maze. "
        + "Then connect the Sphero and click Aim Sphero."));
      break;
    case "session": {
      body.push(para("Before the participant arrives:"));
      const checks = document.createElement("ul");
      checks.id = "guide-checks";
      body.push(checks);
      fillOrders();
      const next = sv.results.next_order;
      gOrder.value = String(next);
      body.push(labelled("Participant ID ", gParticipant), labelled("Order ", gOrder),
        para(`Order ${next} is next in the rotation. Keep it, so each order is used equally often.`, "hint"));
      primary("Start session", () => {
        awaitingSession = true;
        command("session_start", { participant: gParticipant.value, order: gOrder.value });
      });
      break;
    }
    case "partA":
      body.push(para("Hand the laptop to the participant to fill in Part A in a new tab. It closes when they save it."));
      primary("Open Part A", () => openSurvey("A"));
      break;
    case "trial": {
      const r = step.round;
      const ready = state.bank.id === step.maze && state.maze;
      body.push(para(`Read aloud: "${r.read_aloud}"`, "read-aloud"));
      const ol = document.createElement("ol");
      for (const text of [
        `Maze ${step.maze} is on the video${ready ? "" : " (loading…)"}.`,
        `Put the Sphero on the ${state.study.next_start} gap.`,
        "Give the participant the controller.",
      ]) ol.append(Object.assign(document.createElement("li"), { textContent: text }));
      const tracking = para("", "hint");
      tracking.id = "guide-tracking";
      body.push(ol, tracking);
      primary("Start trial", () => {
        command("trial_start", { participant: sv.participant, condition: r.study, round: r.round });
      }).disabled = !ready;
      break;
    }
    case "running": {
      const big = para("", "big");
      big.id = "guide-seconds";
      body.push(big, para("The participant drives. The trial ends at the exit or when time runs out."));
      actions.push(button("End trial early", () => command("trial_end")));
      break;
    }
    case "forms": {
      const r = step.round, t = step.trial, done = new Set(sv.done);
      body.push(para(`${t.seconds} s · ${t.bumps} wall contacts · ${t.warnings} warnings · ${ENDINGS[t.reason] || t.reason}`));
      const box = document.createElement("div"); box.className = "forms";
      box.append(surveyButton("Part B (hand to the participant)", "B", r.round, done));
      body.push(box, para("Part B gets a ✓ once it is saved; then the guide moves on.", "hint"));
      actions.push(button("Redo this trial", () => {
        if (confirm(`Run the ${roundLabel(r.round).toLowerCase()} trial again? The new trial replaces this one in the forms.`)) {
          command("trial_start", { participant: sv.participant, condition: r.study, round: r.round });
        }
      }));
      break;
    }
    case "partC":
      body.push(para("Hand the laptop to the participant for Part C: the ranking of all the feedback types."));
      primary("Open Part C", () => openSurvey("C"));
      break;
    case "finished":
      body.push(para(`Everything for ${sv.participant} is saved: the surveys in ${sv.results.dir}, and the `
        + `trials in logs/${sv.participant}.csv.`));
      primary("Next participant", () => {
        newSession = true;
        gParticipant.value = "";
        renderGuide();
      });
      break;
  }
  $("guide-body").replaceChildren(...body);
  $("guide-actions").replaceChildren(...actions);
}

// The six counterbalancing orders, for the start-session step.
function fillOrders() {
  if (gOrder.options.length || !surveyDefs) return;
  for (const [n, letters] of Object.entries(surveyDefs.orders)) {
    gOrder.append(new Option(`${n}: ${letters.map((l) => surveyDefs.conditions[l].name).join(" → ")}`, n));
  }
  if (state.survey) gOrder.value = String(state.survey.results.next_order);
}

// A predicted wall hit: give the warning and tell the server whether it played.
async function onSignal(msg) {
  const result = msg.kind === "audio" ? await beep(msg) : await rumble(firstPad(navigator.getGamepads()), msg);
  send({ type: "command", name: "signal_result", id: msg.id, kind: msg.kind, ...result });
}

let lastSent = 0;
let padWasThere = false;
function pollPad(now) {
  const pad = firstPad(navigator.getGamepads ? navigator.getGamepads() : []);
  if (Boolean(pad) !== padWasThere) renderGuide();
  if (pad && now - lastSent >= SEND_EVERY_MS) {
    send({ type: "command", name: "drive", ...leftStick(pad) });
    lastSent = now;
  } else if (!pad && padWasThere) {
    send({ type: "command", name: "drive", x: 0, y: 0 });
  }
  padWasThere = Boolean(pad);
  requestAnimationFrame(pollPad);
}

// Warnings and errors from the server, shown at the top for a few seconds.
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

// If the video stream drops, try again in a second.
$("video").onerror = () => setTimeout(() => { $("video").src = `/video.mjpg?${Date.now()}`; }, 1000);

new ResizeObserver(() => { if (state) drawOverlay($("overlay"), state, track); }).observe($("video-box"));

document.querySelectorAll("[data-cmd]").forEach((b) => { b.onclick = () => command(b.dataset.cmd); });
$("sphero-connect").onclick = () => command("sphero_connect", { toy: $("sphero-name").value });

document.onkeydown = (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return; // leave browser shortcuts alone
  if (event.target.matches("input, textarea, select")) {
    if (event.key === "Enter" && event.target.id === "sphero-name") $("sphero-connect").click();
    return;
  }
  const name = KEYS[event.key.toLowerCase()];
  if (name) {
    event.preventDefault();
    if (event.repeat && (name === "tilt_up" || name === "tilt_down")) return; // a held key would judder the head
    command(name);
  }
};

connect();
requestAnimationFrame(pollPad);
