import { useContext } from "react";
import { ToastContext } from "./toastContext";

// push(message, tone = "info" | "ok" | "warn" | "bad", ms = 5000)
export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used within ToastProvider");
  return ctx;
}
