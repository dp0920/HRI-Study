import { test } from "node:test";
import assert from "node:assert/strict";
import { beep, canVibrate, firstPad, leftStick, padName, rumble } from "../../webui/static/gamepad.js";

const DUALSENSE = "DualSense Wireless Controller (STANDARD GAMEPAD Vendor: 054c Product: 0ce6)";

function pad({ vibrate = true, result = "complete", axes = [0.5, -1] } = {}) {
  const effects = [];
  const p = { id: DUALSENSE, connected: true, axes };
  if (vibrate) {
    p.vibrationActuator = {
      playEffect: async (type, params) => {
        effects.push({ type, ...params });
        if (result instanceof Error) throw result;
        return result;
      },
    };
  }
  return { p, effects };
}

test("the first connected controller; empty slots and unplugged ones are skipped", () => {
  const { p } = pad();
  assert.equal(firstPad([null, { connected: false }, p]), p);
  assert.equal(firstPad([null, null]), null);
  assert.equal(firstPad(undefined), null);
});

test("left stick and a short name", () => {
  const { p } = pad();
  assert.deepEqual(leftStick(p), { x: 0.5, y: -1 });
  assert.equal(padName(p), "DualSense Wireless Controller");
});

test("rumble plays a dual-rumble effect with the server's length and strength", async () => {
  const { p, effects } = pad();
  assert.deepEqual(await rumble(p, { ms: 250, strength: 0.8 }), { ok: true, note: "complete" });
  assert.deepEqual(effects, [{ type: "dual-rumble", startDelay: 0, duration: 250, weakMagnitude: 0.8, strongMagnitude: 0.8 }]);
});

test("rumble says why it failed", async () => {
  assert.equal((await rumble(null, { ms: 250, strength: 1 })).note, "no controller connected");
  const noMotor = pad({ vibrate: false }).p;
  assert.equal(canVibrate(noMotor), false);
  assert.match((await rumble(noMotor, { ms: 250, strength: 1 })).note, /can't vibrate/);
  const broken = pad({ result: new Error("NotSupportedError") }).p;
  assert.deepEqual(await rumble(broken, { ms: 250, strength: 1 }), { ok: false, note: "Error: NotSupportedError" });
  assert.equal((await rumble(pad({ result: "preempted" }).p, { ms: 250, strength: 1 })).ok, true);
});

function fakeAudio(state = "running") {
  const calls = [];
  const param = (name) => ({
    setValueAtTime: (v, t) => calls.push([name, "set", v, t]),
    linearRampToValueAtTime: (v, t) => calls.push([name, "ramp", v, t]),
  });
  return {
    calls, state, currentTime: 2, destination: "speakers",
    createOscillator: () => ({
      frequency: { value: 0 },
      connect(node) { calls.push(["osc", "connect", node.name]); },
      start(t) { calls.push(["osc", "start", this.frequency.value, t]); },
      stop(t) { calls.push(["osc", "stop", t]); },
    }),
    createGain: () => ({ name: "gain", gain: param("gain"), connect: (d) => calls.push(["gain", "connect", d]) }),
  };
}

test("beep: a fading sine at the server's pitch and length", () => {
  const audio = fakeAudio();
  assert.deepEqual(beep(audio, { hz: 880, ms: 150 }), { ok: true, note: "" });
  assert.deepEqual(audio.calls.find((c) => c[1] === "start"), ["osc", "start", 880, 2]);
  assert.deepEqual(audio.calls.find((c) => c[1] === "stop"), ["osc", "stop", 2.15]);
  const envelope = audio.calls.filter((c) => c[0] === "gain" && c[1] !== "connect");
  assert.deepEqual(envelope.at(0), ["gain", "set", 0, 2]);              // starts silent...
  assert.deepEqual(envelope.at(-1), ["gain", "ramp", 0, 2.15]);         // ...and fades out at the end
  assert.ok(audio.calls.some((c) => c[0] === "gain" && c[1] === "connect" && c[2] === "speakers"));
});

test("beep needs the page to have been clicked first", () => {
  assert.equal(beep(null, { hz: 880, ms: 150 }).ok, false);
  assert.match(beep(fakeAudio("suspended"), { hz: 880, ms: 150 }).note, /click the page/);
});
