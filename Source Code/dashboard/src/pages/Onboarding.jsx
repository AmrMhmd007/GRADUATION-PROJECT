import { useState } from "react";
import { useAuth } from "../AuthContext";
import { useT } from "../i18n";
import FaceIdCard from "../components/physical/FaceIdCard";

// Shown once, right after a new person has chosen their own password: a short 3-step welcome that ends with Face ID
// set up. "Skip for now" is always available; it never blocks the app. Remembered per user in this browser.
const KEY = (id) => `aiu-onboarded-${id}`;
export const needsOnboarding = (user) => {
  if (!user || !["admin", "doctor", "instructor", "student"].includes(user.role) || !user.user_id) return false;
  try { return localStorage.getItem(KEY(user.user_id)) !== "1"; } catch { return false; }
};

export default function Onboarding({ onDone }) {
  const { user } = useAuth();
  const { t } = useT();
  const [step, setStep] = useState(0);
  const isStudent = user?.role === "student";
  const isAdmin = user?.role === "admin";
  const steps = isAdmin
    ? [
        { title: t("Welcome, {name}", { name: user?.name?.split(" ")[0] || "admin" }), body: [t("A 1-minute tour of where things are:"), t("• Inbox — everything waiting for you: course requests, accounts to activate, password resets."), t("• Academic Administration — import the timetable PDF; colleges, departments, doctors, TAs, students, courses.")] },
        { title: t("Keep it safe"), body: [t("• Administrators — add other admins (each with their own e-mail), see system health, download a backup."), t("• Destructive actions ask for your password again."), t("• Your name (top right) → Sign out, change password, audit log.")] },
        { title: t("You are ready"), body: [t("Press ? any time for help and keyboard shortcuts, Ctrl/⌘ + K to search everything.")] },
      ]
    : isStudent
    ? [
        { title: t("Welcome, {name}", { name: user?.name?.split(" ")[0] || t("student") }), body: [t("This is your student portal. It takes three short steps to get ready:"), t("1. Set up Face ID — the door recognises you and records your attendance."), t("2. Choose your courses — an administrator approves them."), t("3. See your weekly timetable and your attendance.")], },
        { title: t("Set up your Face ID"), face: true, body: [t("Do this once, in good light, with your face centred. Use your phone for the best result."), t("Your face is never used to open doors for students — it only records that you attended.")] },
        { title: t("You are ready"), body: [t("Next, open “Register for your courses” and press Request on the courses you take."), t("When an administrator approves them, your timetable appears automatically.")] },
      ]
    : [
        { title: t("Welcome, {name}", { name: user?.name?.split(" ")[0] || t("doctor") }), body: [t("This is your teaching workspace:"), t("• Today — your classes, rooms and the live headcount."), t("• Attendance — a sheet is created automatically after every lecture."), t("• Your week — your timetable at a glance.")] },
        { title: t("Set up your Face ID"), face: true, body: [t("Your face opens your lecture rooms during your timetable hours, and the door stays open until the lecture ends."), t("Do this once, in good light, with your face centred.")] },
        { title: t("You are ready"), body: [t("Open Today to see your next class."), t("After each lecture, download the attendance sheet from Today → Attendance reports.")] },
      ];
  const s = steps[step];
  const finish = () => { try { localStorage.setItem(KEY(user.user_id), "1"); } catch { /* ignore */ } onDone(); };

  return (
    <div className="login-screen">
      <div className="login-card" role="dialog" aria-modal="true" aria-label={t("Welcome")} style={{ maxWidth: 560, width: "100%" }}>
        <img src="/aiu-logo.png" alt="AIU — Alamein International University" className="login-logo" />
        <div aria-hidden style={{ display: "flex", gap: 6, margin: "4px 0 12px" }}>
          {steps.map((_, i) => <span key={i} style={{ flex: 1, height: 5, borderRadius: 3, background: i <= step ? "var(--accent)" : "var(--border)" }} />)}
        </div>
        <h1 style={{ fontSize: 22 }}>{s.title}</h1>
        {s.body.map((line, i) => <p key={i} className="hint" style={{ margin: "6px 0", fontSize: 14 }}>{line}</p>)}
        {s.face && <div style={{ margin: "10px 0" }}><FaceIdCard /></div>}
        <div style={{ display: "flex", gap: 8, marginTop: 14, alignItems: "center" }}>
          {step > 0 && <button type="button" className="secondary" style={{ width: "auto", margin: 0 }} onClick={() => setStep(step - 1)}>{t("Back")}</button>}
          <button type="button" style={{ margin: 0 }} onClick={() => (step === steps.length - 1 ? finish() : setStep(step + 1))}>
            {step === steps.length - 1 ? t("Get started") : t("Next")}
          </button>
          {step < steps.length - 1 && <button type="button" className="link-button" style={{ marginLeft: "auto" }} onClick={finish}>{t("Skip for now")}</button>}
        </div>
      </div>
    </div>
  );
}
