import { test } from "node:test";
import assert from "node:assert/strict";
import { canVibrate, firstPad, leftStick, padName, rumble } from "../../webui/static/gamepad.js";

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
