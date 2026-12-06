import test from "node:test";
import assert from "node:assert/strict";
import { fmt12, validateRows, toPayload, layoutDay, overlapWarnings, zonedNow, emptyRow, rowsFromServer } from "./timetableModel.js";

const r = (o) => emptyRow({ door_id: "1", ...o });

test("validates missing door, bad times and duplicates", () => {
  assert.equal(validateRows([r({})]).length, 0);
  assert.match(validateRows([emptyRow({})])[0], /choose a room/);
  assert.match(validateRows([r({ start_time: "11:00", end_time: "10:00" })])[0], /end time must be after/);
  assert.match(validateRows([r({}), r({})]).join(), /duplicate/);
});

test("payload converts ids and empty course to null", () => {
  const p = toPayload([r({ day_of_week: "2", course_id: "" })], "", null);
  assert.deepEqual(p.entries[0], { door_id: 1, day_of_week: 2, start_time: "09:00", end_time: "11:00", course_id: null });
  assert.equal(p.valid_from, null);
});

test("round trip from server", () => {
  const rows = rowsFromServer([{ door_id: 5, day_of_week: 1, start_time: "08:30", end_time: "10:00", course_id: 7 }]);
  assert.equal(rows[0].door_id, "5"); assert.equal(rows[0].course_id, "7");
});

test("timeline lanes separate overlapping slots and warn", () => {
  const rows = [r({ start_time: "09:00", end_time: "11:00" }), r({ door_id: "2", start_time: "10:00", end_time: "12:00" }), r({ start_time: "12:00", end_time: "13:00" })];
  const { items, lanes } = layoutDay(rows, 0);
  assert.equal(lanes, 2);
  assert.deepEqual(items.map((i) => i.lane), [0, 1, 0]);
  assert.equal(overlapWarnings(rows).length, 1);
});

test("zonedNow uses the campus zone", () => {
  const d = new Date("2026-12-03T08:30:00Z"); // Thursday, Cairo = 10:30
  assert.deepEqual(zonedNow("Africa/Cairo", d), { weekday: 3, hm: 630 });
});

test("12-hour clock", () => {
  assert.equal(fmt12("16:00"), "4:00 PM");
  assert.equal(fmt12("16:15:00"), "4:15 PM");
  assert.equal(fmt12("00:05"), "12:05 AM");
  assert.equal(fmt12("12:30"), "12:30 PM");
  assert.equal(fmt12("09:00"), "9:00 AM");
});
