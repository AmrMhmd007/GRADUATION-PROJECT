import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./ui/ui.css";
import { ThemeProvider } from "./theme/ThemeContext";
import App from "./App.jsx";
import "./styles/legacy.css";

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <ThemeProvider>
      <App />
    </ThemeProvider>
  </StrictMode>,
);
