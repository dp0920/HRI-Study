import { test } from "node:test";
import assert from "node:assert/strict";
import { containRect } from "../../webui/static/overlay.js";

test("a wide frame in a tall box is centered with bars above and below", () => {
  assert.deepEqual(containRect({ width: 960, height: 1000 }, { width: 1920, height: 1080 }),
    { scale: 0.5, ox: 0, oy: 230 });
});
