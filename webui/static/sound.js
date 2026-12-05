// Backup for the audio warning. The Reachy plays it (backends.ReachySpeaker); the page plays it on the
// laptop only without a Reachy speaker, if the Reachy fails, or with AUDIO_FROM_REACHY = False.

let ctx = null;

export function unlockSound() {
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  if (!AudioCtx) return;
  ctx ??= new AudioCtx();
  if (ctx.state === "suspended") ctx.resume();
}

// Resolves to { ok, note } for the log.
export async function beep({ ms, hz, volume, count = 1, gap_ms = 0 }) {
  if (!ctx) return { ok: false, note: "sound not switched on yet: click the page once" };
  if (ctx.state !== "running") return { ok: false, note: `sound is ${ctx.state}: click the page once` };
  for (let i = 0; i < count; i++) {
    const t = ctx.currentTime + i * (ms + gap_ms) / 1000, end = t + ms / 1000;
    const osc = ctx.createOscillator(), gain = ctx.createGain();
    osc.type = "square";                                   // the buzzy tone of a reversing alarm
    osc.frequency.value = hz;
    gain.gain.setValueAtTime(0, t);                        // short fades, so it doesn't click
    gain.gain.linearRampToValueAtTime(volume, t + 0.01);
    gain.gain.setValueAtTime(volume, end - 0.02);
    gain.gain.linearRampToValueAtTime(0, end);
    osc.connect(gain).connect(ctx.destination);
    osc.start(t);
    osc.stop(end);
  }
  return { ok: true, note: "played" };
}
