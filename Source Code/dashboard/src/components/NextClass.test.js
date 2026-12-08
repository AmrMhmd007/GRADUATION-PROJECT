import test from "node:test";
import assert from "node:assert/strict";
import { nextClass, buildIcs } from "./nextClassLib.js";

const items = [{ day: "Sunday", start_time: "09:00", end_time: "10:45", course_code: "ELE101", room: "A-101", kind: "lecture" },
  { day: "Tuesday", start_time: "12:00", end_time: "13:30", course_code: "MAT102", room: "B-2", kind: "lab" }];

test("next class picks the nearest upcoming slot", () => {
  const sunday8 = new Date(2026, 11, 6, 8, 0); // Sunday
  assert.equal(nextClass(items, sunday8).course_code, "ELE101");
  const sunday11 = new Date(2026, 11, 6, 11, 0);
  assert.equal(nextClass(items, sunday11).course_code, "MAT102");
});

test("ics has one weekly event per slot", () => {
  const ics = buildIcs(items, new Date(2026, 11, 6, 8, 0));
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, 2);
  assert.ok(ics.includes("RRULE:FREQ=WEEKLY;BYDAY=SU"));
  assert.ok(ics.includes("SUMMARY:ELE101 (lecture)"));
});
