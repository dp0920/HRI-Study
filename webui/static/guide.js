// The study guide
// Order: setup, session, Part A, then each round's trial and forms, then Part C.

export function roundLabel(round) {
  return round === "practice" ? "Practice" : `Round ${round}`;
}

// Round N gets maze N; practice gets the last round's maze.
export function mazeFor(round, plan, mazeIds) {
  const rounds = plan.filter((r) => r.round !== "practice");
  const i = round === "practice" ? rounds.length - 1 : rounds.findIndex((r) => r.round === round);
  return mazeIds[Math.max(0, i) % mazeIds.length];
}

// The latest finished trial of this participant's round, or undefined.
export function trialFor(trials, participant, round) {
  return (trials || []).findLast((t) => t.participant === participant && t.round === round);
}

// What is still to do for one round: "trial", "forms", or null when it is complete.
export function roundTodo(r, session, trials) {
  if (!trialFor(trials, session.participant, r.round)) return "trial";
  return r.round === "practice" || session.done.includes(`B:${r.round}`) ? null : "forms";
}

// What must be ready before a participant arrives.
export function readiness(s, ctx) {
  const sp = s.sphero;
  const linked = sp && (sp.status === "connected" || sp.status === "rolling");
  return [
    { label: "Camera and maze set up", ok: s.phase === "DONE" },
    { label: "Sphero connected", ok: Boolean(linked) },
    { label: "Sphero aimed", ok: Boolean(linked && sp.aim_offset) },
    { label: "Camera sees the Sphero", ok: Boolean(ctx.tracking) },
    { label: "Controller connected", ok: Boolean(ctx.pad) },
  ];
}

export function guide(s, ctx = {}) {
  const session = s.survey;
  const study = s.study;
  const trials = study?.trials || [];
  const started = Boolean(session?.participant) && !ctx.newSession;
  const plan = started ? session.plan : [];
  const done = new Set(started ? session.done : []);

  const progress = [];
  const mark = (label, ok) => progress.push({ label, status: ok ? "done" : "todo" });
  mark("Setup", s.phase === "DONE");
  mark("Session", started);
  mark("Part A", done.has("A"));
  for (const r of plan) mark(roundLabel(r.round), roundTodo(r, session, trials) === null);
  if (started) mark("Part C", done.has("C"));
  const first = progress.find((p) => p.status === "todo");

  const step = pickStep(s, ctx, { session, study, trials, started, plan, done });
  const current = progress.find((p) => p.label === step.progressLabel) || first;
  if (current) current.status = "current";
  return { progress, step };
}

function pickStep(s, ctx, { session, study, trials, started, plan, done }) {
  if (!session) return { id: "no-surveys", title: "Surveys are off", progressLabel: "Session" };
  if (study?.running) {
    const r = plan.find((p) => p.round === study.round);
    return {
      id: "running", title: `${r ? roundLabel(r.round) : "Trial"} running`, round: r,
      secondsLeft: study.seconds_left, progressLabel: r ? roundLabel(r.round) : null
    };
  }
  if (s.phase !== "DONE") return { id: "setup", title: "Set up the camera and maze", progressLabel: "Setup" };
  if (!started) return { id: "session", title: "Start a session", checks: readiness(s, ctx), progressLabel: "Session" };
  if (!done.has("A")) return { id: "partA", title: "Part A: before starting", progressLabel: "Part A" };
  for (const r of plan) {
    const todo = roundTodo(r, session, trials);
    if (todo === "trial") {
      return {
        id: "trial", title: `${roundLabel(r.round)}: ${r.letter} (${r.name})`, round: r,
        maze: mazeFor(r.round, plan, s.bank.ids), progressLabel: roundLabel(r.round)
      };
    }
    if (todo === "forms") {
      return {
        id: "forms", title: `${roundLabel(r.round)}: after the trial`, round: r,
        trial: trialFor(trials, session.participant, r.round), progressLabel: roundLabel(r.round)
      };
    }
  }
  if (!done.has("C")) return { id: "partC", title: "Part C: after all the rounds", progressLabel: "Part C" };
  return { id: "finished", title: "Session complete", progressLabel: null };
}
