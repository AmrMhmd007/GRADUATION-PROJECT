import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import { Button, Modal } from "../../ui";
import { createEnrollmentController, STEP } from "./faceEnrollmentController";

// Grab the current video frame as a JPEG. Mean luminance is measured on a tiny copy and is
// only used for an early "too dark / too bright" hint; the server decides real quality.
async function captureFrame(video) {
  const w = video.videoWidth, h = video.videoHeight;
  if (!w || !h) throw new Error("no frame");
  const scale = Math.min(1, 960 / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
  const small = document.createElement("canvas");
  small.width = 32; small.height = 32;
  const sctx = small.getContext("2d");
  sctx.drawImage(canvas, 0, 0, 32, 32);
  const px = sctx.getImageData(0, 0, 32, 32).data;
  let sum = 0;
  for (let i = 0; i < px.length; i += 4) sum += 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
  const blob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.92));
  return { blob, meanLuma: sum / (px.length / 4) };
}

const consentPoints = (storesPhoto) => [
  storesPhoto
    ? "Your camera photo is used to compute a numeric face template. One small copy of this first photo is kept, encrypted, in your door profile (server and door device) and is deleted when you revoke Face ID. Photos are never captured or sent when you open a door."
    : "Your camera photo is used once to compute a numeric face template. The photo itself is not saved.",
  "Only the encrypted template is stored, and only to open doors you are authorized for. Face recognition alone never grants access.",
  "You can revoke your Face ID at any time from this page. Revoked templates are never used again.",
];

// Mounted only while the dialog is open (the parent renders it conditionally), so every
// open starts from a clean state and unmounting always releases the camera.
export default function FaceEnrollModal({ onClose, onEnrolled, consentVersion, storesPhoto = false }) {
  const videoRef = useRef(null);
  const [view, setView] = useState({ step: STEP.CONSENT, error: null, previewUrl: null });
  const [agreed, setAgreed] = useState(false);

  // The controller lives in a ref and is (re)created on demand. React StrictMode (dev) runs
  // mount -> cleanup -> mount; the cleanup disposes the controller, so a disposed one is replaced
  // instead of being reused (reusing it left the dialog stuck on "Starting camera...").
  const ref = useRef(null);
  function ctl() {
    if (!ref.current || ref.current.disposed) {
      ref.current = createEnrollmentController({
        mediaDevices: typeof navigator !== "undefined" ? navigator.mediaDevices : undefined,
        isSecureContext: typeof window !== "undefined" ? window.isSecureContext : false,
        captureFrame,
        uploadImage: (blob, version) => api.faceEnrollImage(blob, version),
        consentVersion,
        onChange: (st) => setView({ step: st.step, error: st.error, previewUrl: st.previewUrl }),
      });
    }
    return ref.current;
  }

  // Always release the camera when the modal closes or the component unmounts.
  useEffect(() => () => { if (ref.current) ref.current.dispose(); }, []);

  // Bind the stream to the <video> once both exist (the element mounts when the step changes).
  useEffect(() => {
    if (view.step === STEP.CAMERA && videoRef.current && ref.current) {
      ref.current.attach(videoRef.current);
      const p = videoRef.current.play && videoRef.current.play();
      if (p && p.catch) p.catch(() => {});
    }
  }, [view.step]);

  async function begin() {
    // The <video> must exist before the stream is attached; render the camera frame first.
    setView((v) => ({ ...v, step: STEP.STARTING }));
    await new Promise((r) => setTimeout(r, 0));
    ctl().startCamera(videoRef.current);
  }

  function close() {
    ctl().dispose();
    onClose();
  }

  async function submit() {
    await ctl().submit();
    if (ctl().state.step === STEP.SUCCESS && onEnrolled) onEnrolled(ctl().state.result);
  }

  const { step, error, previewUrl } = view;
  const showVideo = step === STEP.STARTING || step === STEP.CAMERA;

  return (
    <Modal open onClose={close} title="Set up Face ID"
      footer={
        <>
          {step === STEP.CONSENT && <Button variant="secondary" onClick={close}>Cancel</Button>}
          {step === STEP.CONSENT && <Button disabled={!agreed} onClick={begin} data-autofocus>Agree and open camera</Button>}
          {step === STEP.CAMERA && <Button onClick={() => ctl().capture(videoRef.current)} data-autofocus>Take photo</Button>}
          {step === STEP.PREVIEW && <Button variant="secondary" onClick={() => ctl().retake(videoRef.current)}>Retake</Button>}
          {step === STEP.PREVIEW && <Button onClick={submit} data-autofocus>Use this photo</Button>}
          {step === STEP.ERROR && <Button variant="secondary" onClick={close}>Close</Button>}
          {step === STEP.ERROR && <Button onClick={() => { ctl().reset(); setAgreed(true); }}>Try again</Button>}
          {step === STEP.SUCCESS && <Button onClick={close} data-autofocus>Done</Button>}
        </>
      }>
      {step === STEP.CONSENT && (
        <div className="ph-face-consent">
          <p>Face ID lets you enter rooms you are authorized for without a card.</p>
          <ul>{consentPoints(storesPhoto).map((t) => <li key={t}>{t}</li>)}</ul>
          <label className="ph-face-agree">
            <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            I understand and agree to the use of my face template as described above.
          </label>
        </div>
      )}

      {showVideo && (
        <div className="ph-face-stage">
          <div className="ph-face-frame">
            <video ref={videoRef} autoPlay playsInline muted className="ph-face-video" aria-label="Camera preview" />
            <div className="ph-face-oval" aria-hidden="true" />
          </div>
          <p className="ph-small">
            {step === STEP.STARTING ? "Starting camera… allow access if your browser asks." :
              "Center your face in the oval, look straight ahead, remove glasses or a mask, and use even lighting. Make sure you are the only person in view."}
          </p>
          {error && step === STEP.CAMERA && <div className="form-error" role="alert">{error.message}</div>}
        </div>
      )}

      {step === STEP.PREVIEW && (
        <div className="ph-face-stage">
          {previewUrl && <img src={previewUrl} alt="Your captured photo" className="ph-face-video" />}
          <p className="ph-small">Is your whole face clearly visible and in focus? If not, retake it.</p>
        </div>
      )}

      {step === STEP.UPLOADING && <p role="status">Processing your photo securely… this takes a few seconds.</p>}
      {step === STEP.SUCCESS && <p role="status">{storesPhoto ? "Face ID is set up. Your door profile was created." : "Face ID is set up. Your photo was not stored."}</p>}
      {step === STEP.ERROR && error && <div className="form-error" role="alert">{error.message}</div>}
    </Modal>
  );
}
