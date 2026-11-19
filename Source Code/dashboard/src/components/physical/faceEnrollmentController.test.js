import test from "node:test";
import assert from "node:assert/strict";
import { createEnrollmentController, describeCameraError, STEP } from "./faceEnrollmentController.js";

function fakeStream() {
  const tracks = [{ stopped: false, stop() { this.stopped = true; } }, { stopped: false, stop() { this.stopped = true; } }];
  return { tracks, getTracks: () => tracks };
}
function mk({ getUserMedia, secure = true, capture, upload } = {}) {
  const stream = fakeStream();
  const calls = { gum: 0, upload: [], video: { srcObject: null } };
  const c = createEnrollmentController({
    mediaDevices: getUserMedia === null ? undefined : { getUserMedia: getUserMedia || (async () => { calls.gum++; return stream; }) },
    isSecureContext: secure,
    captureFrame: capture || (async () => ({ blob: new Blob(["x"], { type: "image/jpeg" }), meanLuma: 120 })),
    uploadImage: upload || (async (b, v) => { calls.upload.push([b, v]); return { status: "ENROLLED" }; }),
    consentVersion: "v1",
  });
  return { c, stream, calls };
}
const denied = () => Object.assign(new Error("x"), { name: "NotAllowedError" });

test("camera permission denied -> actionable error, no stream kept", async () => {
  const { c } = mk({ getUserMedia: async () => { throw denied(); } });
  await c.startCamera(null);
  assert.equal(c.state.step, STEP.ERROR);
  assert.equal(c.state.error.code, "camera_denied");
  assert.equal(c.hasLiveStream, false);
});

test("camera unavailable / busy / insecure context / no mediaDevices", async () => {
  for (const [name, code] of [["NotFoundError", "camera_unavailable"], ["OverconstrainedError", "camera_unavailable"], ["NotReadableError", "camera_busy"]]) {
    const { c } = mk({ getUserMedia: async () => { throw Object.assign(new Error(), { name }); } });
    await c.startCamera(null);
    assert.equal(c.state.error.code, code);
  }
  const a = mk({ getUserMedia: null, secure: false }); await a.c.startCamera(null);
  assert.equal(a.c.state.error.code, "insecure_context");
  assert.match(a.c.state.error.message, /https/i);
  assert.equal(describeCameraError(new Error("boom")).code, "camera_error");
});

test("front camera requested, stream attached, capture stops the stream (camera light off)", async () => {
  const seen = [];
  const { c, stream, calls } = mk({ getUserMedia: async (cons) => { seen.push(cons); return stream_ref; } });
  const stream_ref = stream;
  await c.startCamera(calls.video);
  assert.equal(seen[0].video.facingMode, "user"); assert.equal(seen[0].audio, false);
  assert.equal(c.state.step, STEP.CAMERA); assert.equal(calls.video.srcObject, stream);
  await c.capture(calls.video);
  assert.equal(c.state.step, STEP.PREVIEW); assert.ok(c.state.blob);
  assert.ok(stream.tracks.every((t) => t.stopped));
  assert.equal(c.hasLiveStream, false);
});

test("too dark / too bright capture is rejected locally, stream stays live", async () => {
  const { c, stream } = mk({ capture: async () => ({ blob: new Blob(["x"]), meanLuma: 10 }) });
  await c.startCamera(null); await c.capture(null);
  assert.equal(c.state.step, STEP.CAMERA); assert.equal(c.state.error.code, "too_dark");
  assert.ok(stream.tracks.every((t) => !t.stopped));
});

test("successful enrollment uploads once with consent version and clears the photo", async () => {
  const { c, calls } = mk();
  await c.startCamera(null); await c.capture(null);
  await c.submit();
  assert.equal(c.state.step, STEP.SUCCESS); assert.equal(c.state.result.status, "ENROLLED");
  assert.equal(calls.upload.length, 1); assert.equal(calls.upload[0][1], "v1");
  assert.equal(c.state.blob, null);
  await c.submit(); assert.equal(calls.upload.length, 1);   // no double submit
});

test("failed enrollment shows the server message, drops the photo, allows retry", async () => {
  const { c } = mk({ upload: async () => { throw new Error("No face was detected. Face the camera in good light."); } });
  await c.startCamera(null); await c.capture(null); await c.submit();
  assert.equal(c.state.step, STEP.ERROR); assert.match(c.state.error.message, /No face/);
  assert.equal(c.state.blob, null); assert.equal(c.hasLiveStream, false);
  c.reset(); assert.equal(c.state.step, STEP.CONSENT);
});

test("retake restarts the camera and discards the previous photo", async () => {
  const { c, calls } = mk();
  await c.startCamera(null); await c.capture(null);
  await c.retake(null);
  assert.equal(c.state.step, STEP.CAMERA); assert.equal(c.state.blob, null); assert.equal(calls.gum, 2);
});

test("dispose (modal closed / unmount) stops every track and blocks late updates", async () => {
  const { c, stream } = mk();
  await c.startCamera(null);
  c.dispose();
  assert.ok(stream.tracks.every((t) => t.stopped)); assert.equal(c.hasLiveStream, false);
});

test("stream granted after dispose is stopped immediately", async () => {
  let release; const gate = new Promise((r) => { release = r; });
  const s = fakeStream();
  const { c } = mk({ getUserMedia: async () => { await gate; return s; } });
  const p = c.startCamera(null);
  c.dispose(); release(); await p;
  assert.ok(s.tracks.every((t) => t.stopped));
});

test("status refresh after enrollment is driven by onChange(step=SUCCESS)", async () => {
  const steps = [];
  const stream = fakeStream();
  const c = createEnrollmentController({ mediaDevices: { getUserMedia: async () => stream }, captureFrame: async () => ({ blob: new Blob(["x"]), meanLuma: 100 }),
    uploadImage: async () => ({ status: "ENROLLED" }), consentVersion: "v1", onChange: (s) => steps.push(s.step) });
  await c.startCamera(null); await c.capture(null); await c.submit();
  assert.deepEqual(steps, [STEP.STARTING, STEP.CAMERA, STEP.PREVIEW, STEP.UPLOADING, STEP.SUCCESS]);
});

test("a disposed controller reports it, so the view can replace it (React StrictMode mount/cleanup/mount)", async () => {
  const { c } = mk();
  assert.equal(c.disposed, false);
  c.dispose();
  assert.equal(c.disposed, true);
  await c.startCamera(null);                      // inert after dispose, never throws
  assert.equal(c.hasLiveStream, false);
});
