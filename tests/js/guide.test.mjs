import { test } from "node:test";
import assert from "node:assert/strict";
import { guide, mazeFor } from "../../webui/static/guide.js";

const plan = ["1", "2", "3"].map((round) => ({ round, letter: "A", name: "Haptic", study: "haptic" }));

function state(survey, trials = []) {
  return { survey, study: { trials, running: false }, bank: { ids: [1, 2, 3] }, sphero: null };
}

test("with no session the guide asks to start one", () => {
  assert.equal(guide(state({ participant: "", plan: [], done: [] })).step.id, "session");
});

test("after Part A comes round 1's trial, then its Part B", () => {
  const session = { participant: "P1", plan, done: ["A"] };
  assert.equal(guide(state(session)).step.round.round, "1");
  const trials = [{ participant: "P1", round: "1" }];
  assert.equal(guide(state(session, trials)).step.id, "forms");
});

test("round N gets maze N", () => {
  assert.equal(mazeFor("1", plan, [1, 2, 3]), 1);
  assert.equal(mazeFor("3", plan, [1, 2, 3]), 3);
});
