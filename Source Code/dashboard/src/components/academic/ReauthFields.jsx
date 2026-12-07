import { useAuth } from "../../AuthContext";

// Destructive actions are confirmed with the signed-in account's own e-mail + password (not by typing a word).
export default function ReauthFields({ password, onPassword, onEnter }) {
  const { user } = useAuth();
  return (
    <div style={{ margin: "10px 0" }}>
      <p className="muted" style={{ margin: "0 0 6px" }}>Confirm it is you: enter the password of the account you are signed in with.</p>
      <label style={{ display: "block", marginBottom: 6 }}>E-mail
        <input type="email" value={user?.email || ""} readOnly style={{ width: "100%" }} />
      </label>
      <label style={{ display: "block" }}>Password
        <input type="password" autoComplete="current-password" value={password} onChange={(e) => onPassword(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") onEnter?.(); }} style={{ width: "100%" }} />
      </label>
    </div>
  );
}
