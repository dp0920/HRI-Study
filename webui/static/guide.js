// The study guide

export function roundLabel(round) {
  return `Round ${round}`;
}

// Round N gets maze N.
export function mazeFor(round, plan, mazeIds) {
  const i = plan.findIndex((r) => r.round === round);
  return mazeIds[Math.max(0, i) % mazeIds.length];
}

// The latest finished trial of this participant's round, or undefined.
export function trialFor(trials, participant, round) {
  return (trials || []).findLast((t) => t.participant === participant && t.round === round);
}

// What is still to do for one round: "trial", "forms", or null when it is complete.
export function roundTodo(r, session, trials) {
  if (!trialFor(trials, session.participant, r.round)) return "trial";
  return session.done.includes(`B:${r.round}`) ? null : "forms";
}

// What must be ready before a participant arrives.
export function readiness(s, ctx) {
  const sp = s.sphero;
  const linked = sp && (sp.status === "connected" || sp.status === "rolling");
  return [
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
      progressLabel: r ? roundLabel(r.round) : null
    };
  }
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
