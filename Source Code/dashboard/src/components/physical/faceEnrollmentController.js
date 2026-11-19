// Framework-free state machine for the Face ID camera enrollment flow, so the camera
// lifecycle and error handling can be unit-tested without a browser (node --test).
// The React modal is a thin view over this controller.
//
//   consent -> camera-starting -> camera -> preview -> uploading -> success
//                    |              |          |           |
//                    +--------------+----------+-----------+--> error (retryable)
//
// Privacy: the captured Blob lives only in memory in this controller; it is dropped on
// retake, success, error-reset and dispose. Nothing is written to storage.

export const STEP = {
  CONSENT: "consent",
  STARTING: "camera-starting",
  CAMERA: "camera",
  PREVIEW: "preview",
  UPLOADING: "uploading",
  SUCCESS: "success",
  ERROR: "error",
};

export const MIN_LUMA = 45;   // client-side hint only; the server makes the real quality decision
export const MAX_LUMA = 225;

export function describeCameraError(err, { secure = true } = {}) {
  const name = err && err.name;
  if (!secure) {
    return { code: "insecure_context", message: "The camera only works on a secure (HTTPS) page. Open the dashboard using its https:// address." };
  }
  if (name === "NotAllowedError" || name === "SecurityError" || name === "PermissionDeniedError") {
    return { code: "camera_denied", message: "Camera permission was denied. Allow camera access for this site in your browser settings, then try again." };
  }
  if (name === "NotFoundError" || name === "OverconstrainedError" || name === "DevicesNotFoundError") {
    return { code: "camera_unavailable", message: "No usable camera was found on this device." };
  }
  if (name === "NotReadableError" || name === "AbortError" || name === "TrackStartError") {
    return { code: "camera_busy", message: "The camera is in use by another app. Close it and try again." };
  }
  return { code: "camera_error", message: "The camera could not be started." };
}

export function createEnrollmentController({ mediaDevices, isSecureContext = true, captureFrame, uploadImage, consentVersion, onChange = () => {} }) {
  let stream = null;
  let disposed = false;
  let state = { step: STEP.CONSENT, error: null, blob: null, previewUrl: null, result: null };
  let revoke = (url) => { try { URL.revokeObjectURL(url); } catch { /* not in a browser */ } };
  let makeUrl = (blob) => { try { return URL.createObjectURL(blob); } catch { return null; } };

  function set(patch) {
    if (disposed) return;
    state = { ...state, ...patch };
    onChange(state);
  }
  function dropPreview() {
    if (state.previewUrl) revoke(state.previewUrl);
    state = { ...state, blob: null, previewUrl: null };
  }
  function stopStream() {
    if (stream) {
      for (const t of stream.getTracks()) { try { t.stop(); } catch { /* already stopped */ } }
      stream = null;
    }
  }
  function fail(error) {
    stopStream();
    dropPreview();
    set({ step: STEP.ERROR, error });
  }

  return {
    get state() { return state; },
    get hasLiveStream() { return !!stream; },
    get disposed() { return disposed; },

    /** Bind the live stream to a <video> (idempotent; the element may mount after the stream starts). */
    attach(videoEl) {
      if (stream && videoEl && videoEl.srcObject !== stream) videoEl.srcObject = stream;
    },

    async startCamera(videoEl) {
      if (state.step === STEP.STARTING || state.step === STEP.UPLOADING) return;
      stopStream();
      set({ step: STEP.STARTING, error: null });
      if (!mediaDevices || typeof mediaDevices.getUserMedia !== "function") {
        return fail(describeCameraError(null, { secure: isSecureContext && !!mediaDevices }));
      }
      try {
        const s = await mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 960 } },
        });
        if (disposed) { for (const t of s.getTracks()) t.stop(); return; }
        stream = s;
        if (videoEl) { videoEl.srcObject = s; }
        set({ step: STEP.CAMERA });
      } catch (e) {
        fail(describeCameraError(e, { secure: isSecureContext }));
      }
    },

    async capture(videoEl) {
      if (state.step !== STEP.CAMERA || !stream) return;
      try {
        const { blob, meanLuma } = await captureFrame(videoEl);
        if (!blob) throw new Error("empty");
        if (typeof meanLuma === "number" && meanLuma < MIN_LUMA) {
          return set({ error: { code: "too_dark", message: "It is too dark. Face a light source and capture again." } });
        }
        if (typeof meanLuma === "number" && meanLuma > MAX_LUMA) {
          return set({ error: { code: "too_bright", message: "It is too bright. Avoid a strong light behind or on your face." } });
        }
        dropPreview();
        stopStream(); // the camera light goes off as soon as we have the picture
        set({ step: STEP.PREVIEW, error: null, blob, previewUrl: makeUrl(blob) });
      } catch {
        fail({ code: "capture_failed", message: "Could not capture the photo. Please try again." });
      }
    },

    async retake(videoEl) {
      dropPreview();
      set({ error: null });
      return this.startCamera(videoEl);
    },

    async submit() {
      if (state.step !== STEP.PREVIEW || !state.blob) return;
      const blob = state.blob;
      set({ step: STEP.UPLOADING, error: null });
      try {
        const result = await uploadImage(blob, consentVersion);
        dropPreview();
        set({ step: STEP.SUCCESS, result });
      } catch (e) {
        // keep the picture out of memory on failure too; the user retakes
        dropPreview();
        stopStream();
        set({ step: STEP.ERROR, error: { code: "upload_failed", message: (e && e.message) || "Enrollment failed. Please retake the photo." } });
      }
    },

    reset() {
      stopStream();
      dropPreview();
      set({ step: STEP.CONSENT, error: null, result: null });
    },

    dispose() {
      stopStream();
      if (state.previewUrl) revoke(state.previewUrl);
      state = { ...state, blob: null, previewUrl: null };
      disposed = true;
    },
  };
}
