import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/figtree";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App.jsx";
import { applySavedTheme } from "./lib/theme.js";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/home.css";
import "./styles/triage.css";
import "./styles/inbox.css";

applySavedTheme();

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
