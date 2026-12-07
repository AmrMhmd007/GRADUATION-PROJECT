import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./ui/ui.css";
import { ThemeProvider } from "./theme/ThemeContext";
import { ToastProvider } from "./ui";
import { I18nProvider } from "./i18n";
import App from "./App.jsx";
import "./styles/legacy.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ThemeProvider>
      <ToastProvider>
        <I18nProvider>
          <App />
        </I18nProvider>
      </ToastProvider>
    </ThemeProvider>
  </StrictMode>,
);

// Installable app (PWA): register the service worker in production builds only.
if ("serviceWorker" in navigator && import.meta.env.PROD) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/sw.js").catch(() => {}); });
}
