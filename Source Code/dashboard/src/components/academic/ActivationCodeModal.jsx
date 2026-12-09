import { useState } from "react";
import { api } from "../../api/client";
import { useAuth } from "../../AuthContext";
import ReauthFields from "./ReauthFields";

// Generates a one-time activation code for one person. Not-yet-activated accounts get it straight away; for an
// already-activated account (forgotten password) the admin first confirms with their own password, and the person
// has to choose a new password with the code. Nothing is typed by hand and the code is shown once.
export default function ActivationCodeModal({ person, onClose, onDone }) {
  const { user } = useAuth();
  const reset = person.activated === true;
  const [pw, setPw] = useState("");
  const [code, setCode] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  async function go() {
    setBusy(true); setErr(null);
    try {
      const extra = reset ? { reset: true, reauth_email: user?.email, reauth_password: pw } : {};
      const r = await api.issueActivationCodes([person.user_id], 7, extra);
      const c = r.issued && r.issued[0];
      if (!c) setErr("Nothing was generated (outside your scope)."); else { setCode(c.code); onDone?.(); }
    } catch (e) { setErr(e.message || "Could not generate the code"); }
    setBusy(false);
  }

  return (
    <div className="aa-modal-backdrop" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="aa-modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 440 }}>
        <h3>Activation code</h3>
        <p><strong>{person.name}</strong><br /><span className="muted">{person.email}</span></p>
        {code ? (<>
          <p style={{ fontSize: 28, letterSpacing: 4, fontFamily: "monospace", margin: "12px 0" }}>{code}</p>
          <p className="muted">Valid 7 days, shown once. The person opens the app → "Activate your account", enters the e-mail and this code, then chooses a password.</p>
        </>) : (<>
          <p className="muted">{reset
            ? "This account is already activated. Generating a code replaces the current password: the person must activate again."
            : "Generates a new one-time code (replaces any earlier one)."}</p>
          {reset && <ReauthFields password={pw} onPassword={setPw} onEnter={go} />}
          {err && <p className="aa-error">{err}</p>}
          <button type="button" onClick={go} disabled={busy || (reset && !pw)}>{busy ? "Generating…" : "Generate code"}</button>{" "}
        </>)}
        <button type="button" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}
