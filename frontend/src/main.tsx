import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import OpsApp from "./OpsApp";
import "./styles.css";

const isOperationsConsole = window.location.pathname.startsWith("/ops");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {isOperationsConsole ? <OpsApp /> : <App />}
  </StrictMode>,
);
