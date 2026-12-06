import test from "node:test";
import assert from "node:assert/strict";
import { parseUtc } from "./util.js";

test("backend timestamps (UTC, no Z) are read as UTC, not local time", () => {
  assert.equal(parseUtc("2026-12-06T14:08:57.123").toISOString(), "2026-12-06T14:08:57.123Z");
  assert.equal(parseUtc("2026-12-06T14:08:57Z").toISOString(), "2026-12-06T14:08:57.000Z");
  assert.equal(parseUtc(null), null);
});
