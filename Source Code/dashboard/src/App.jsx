import { AuthProvider, useAuth } from "./AuthContext";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import StudentPortal from "./pages/StudentPortal";
import ForcePasswordChange from "./pages/ForcePasswordChange";
import Onboarding, { needsOnboarding } from "./pages/Onboarding";
import { useState } from "react";
import SessionGuard from "./components/SessionGuard";
import ShortcutsHelp from "./components/ShortcutsHelp";
import LiveNotifier from "./components/LiveNotifier";
import "./App.css";

function Gate() {
  const { user } = useAuth();
  const [skipped, setSkipped] = useState(false);
  if (!user) return <Login />;
  // Set when an admin approves a password-reset request for this account —
  // blocks the dashboard until they replace the admin-issued temp password.
  if (user.must_change_password) return <ForcePasswordChange />;
  if (needsOnboarding(user) && !skipped) return <Onboarding onDone={() => setSkipped(true)} />;
  return (
    <>
      {user.role === "student" ? <StudentPortal /> : <Dashboard />}
      {user.role !== "student" && <ShortcutsHelp />}
      <SessionGuard />
      <LiveNotifier />
    </>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}
