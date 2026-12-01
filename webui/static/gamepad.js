// The game controller (the PS5 controller, or any the browser knows) and the two warnings the page
// gives: vibration and a beep. The page sends the left stick to the server, which drives the
// Sphero; the server sends a "signal" message back when the CBF predicts a wall hit.

export const SEND_EVERY_MS = 100; // stick updates to the server: 10 a second

// The first connected controller. Browsers list one only after a button is pressed on it.
export function firstPad(pads) {
  return Array.from(pads || []).find((p) => p && p.connected) || null;
}

// The left stick as the browser reports it: x to the right, y DOWN, each -1..1.
export function leftStick(pad) {
  return { x: pad.axes[0] || 0, y: pad.axes[1] || 0 };
}

export function canVibrate(pad) {
  return Boolean(pad && pad.vibrationActuator && pad.vibrationActuator.playEffect);
}

// Short name for the panel: "DualSense Wireless Controller (STANDARD GAMEPAD ...)" -> "DualSense Wireless Controller"
export function padName(pad) {
  return pad.id.replace(/\s*\(.*\)\s*$/, "") || "Controller";
}

// The haptic warning. Resolves to { ok, note } for the log.
export async function rumble(pad, { ms, strength }) {
  if (!pad) return { ok: false, note: "no controller connected" };
  if (!canVibrate(pad)) return { ok: false, note: "this browser can't vibrate the controller" };
  try {
    const result = await pad.vibrationActuator.playEffect("dual-rumble", {
      startDelay: 0, duration: ms, weakMagnitude: strength, strongMagnitude: strength,
    });
    // "preempted": a newer effect cut it short, but it was felt
    return { ok: result === "complete" || result === "preempted", note: String(result) };
  } catch (err) {
    return { ok: false, note: String(err) };
  }
}

// The audio warning: a sine beep with 10 ms fades, so it doesn't click. Browsers let a page make
// sound only after a click or key press on it, so the page starts `audio` on the first one.
export function beep(audio, { hz, ms }) {
  if (!audio) return { ok: false, note: "sound not started: click the page once" };
  if (audio.state !== "running") return { ok: false, note: "sound is blocked: click the page once" };
  const t = audio.currentTime, s = ms / 1000, fade = 0.01, level = 0.4;
  const osc = audio.createOscillator();
  const gain = audio.createGain();
  osc.frequency.value = hz;
  gain.gain.setValueAtTime(0, t);
  gain.gain.linearRampToValueAtTime(level, t + fade);
  gain.gain.setValueAtTime(level, t + s - fade);
  gain.gain.linearRampToValueAtTime(0, t + s);
  osc.connect(gain);
  gain.connect(audio.destination);
  osc.start(t);
  osc.stop(t + s);
  return { ok: true, note: "" };
}
