import { useRef, useState } from "react";
import { api } from "../../api/client";
import { useToast } from "../../ui";

// Excel import for people: download the template, fill it in, upload it. Shows what was created (with the
// generated passwords, once) and which rows were skipped and why.
export function invitations(list) {
  return list.map((a) => `Hello ${a.name},\nYour AIU Smart Campus account is ready.\nOpen the app, choose "First time here? Activate your account" and enter:\nE-mail: ${a.email}\nActivation code: ${a.password}\nThen choose your own password.`).join("\n\n");
}

export default function BulkImportPanel({ title, templatePath, templateName, upload, onDone, onClose }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [res, setRes] = useState(null);
  const ref = useRef(null);

  async function pick(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true); setErr(null);
    try { const r = await upload(file); setRes(r); onDone?.(); toast.push(`${r.created.length} account(s) created${r.errors.length ? `, ${r.errors.length} row(s) need attention` : ""}`, r.errors.length ? "warn" : "ok"); } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }

  function csv() {
    const cols = Object.keys(res.created[0] || {});
    const lines = [cols.join(","), ...res.created.map((r) => cols.map((c) => `"${String(r[c] ?? "").replace(/"/g, '""')}"`).join(","))];
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url; a.download = "new-accounts.csv";
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  }

  return (
    <div className="aa-modal-backdrop" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} className="aa-modal aa-modal-wide"
           style={{ maxHeight: "88vh", overflow: "auto" }} onClick={(e) => e.stopPropagation()}>
        <button type="button" className="aa-modal-close" onClick={onClose} aria-label="Close">×</button>
        <h3>{title}</h3>
        {err && <div className="form-error">{err}</div>}
        {!res ? (
          <>
            <p className="muted">1) Download the Excel template. 2) Fill one row per person (leave Password blank to
              generate one). 3) Upload it. Each person signs in with "First time here? Activate your account" using their e-mail and the code, then picks their own password.</p>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className="secondary" onClick={() => api.downloadTemplate(templatePath, templateName).catch((e) => setErr(e.message))}>Download template</button>
              <button type="button" disabled={busy} onClick={() => ref.current?.click()}>{busy ? "Importing…" : "Upload Excel file"}</button>
              <input ref={ref} type="file" accept=".xlsx,.xlsm" hidden onChange={pick} />
            </div>
          </>
        ) : (
          <>
            <p><strong>{res.created.length}</strong> created · {res.skipped.length} skipped · {res.errors.length} with errors</p>
            {res.created.length > 0 && (
              <>
                <p className="muted">Save these passwords now — they are not shown again.</p>
                <table className="aa-table"><thead><tr>{Object.keys(res.created[0]).map((c) => <th key={c}>{c}</th>)}</tr></thead>
                  <tbody>{res.created.map((r, i) => <tr key={i}>{Object.values(r).map((v, j) => <td key={j}>{String(v ?? "")}</td>)}</tr>)}</tbody></table>
                <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                  <button type="button" className="secondary" onClick={csv}>Download as CSV</button>
                  <button type="button" className="secondary" onClick={() => navigator.clipboard?.writeText(invitations(res.created))}>Copy invitation messages</button>
                </div>
              </>
            )}
            {[...res.errors, ...res.skipped].length > 0 && (
              <ul style={{ color: "var(--bad)", marginTop: 10 }}>
                {[...res.errors, ...res.skipped].map((m, i) => <li key={i}>{m}</li>)}
              </ul>
            )}
            <button type="button" onClick={onClose} style={{ marginTop: 10 }}>Done</button>
          </>
        )}
      </div>
    </div>
  );
}
