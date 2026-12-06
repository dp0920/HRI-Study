import { test } from "node:test";
import assert from "node:assert/strict";
import { firstPad, leftStick, rumble } from "../../webui/static/gamepad.js";

function pad(vibrate = true) {
  const p = { connected: true, axes: [0.5, -1], effects: [] };
  if (vibrate) p.vibrationActuator = { playEffect: async (type, params) => { p.effects.push(type); return "complete"; } };
  return p;
}

test("the first connected controller and its left stick", () => {
  const p = pad();
  assert.equal(firstPad([null, { connected: false }, p]), p);
  assert.deepEqual(leftStick(p), { x: 0.5, y: -1 });
});

test("rumble plays, or says why it can't", async () => {
  const p = pad();
  assert.equal((await rumble(p, { ms: 250, strength: 0.8 })).ok, true);
  assert.deepEqual(p.effects, ["dual-rumble"]);
  assert.equal((await rumble(null, { ms: 250, strength: 1 })).ok, false);
  assert.equal((await rumble(pad(false), { ms: 250, strength: 1 })).ok, false);
});
