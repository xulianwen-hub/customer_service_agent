import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import OpsApp from "./OpsApp";
import { AuthGate } from "./auth/AuthGate";
import { AuthProvider } from "./auth/AuthProvider";
import "./styles.css";

const isOperationsConsole = window.location.pathname.startsWith("/ops");

function CustomerEntry() {
  return (
    <AuthProvider portal="user">
      <AuthGate portal="user">
        <App />
      </AuthGate>
    </AuthProvider>
  );
}

function OperationsEntry() {
  return (
    <AuthProvider portal="operator">
      <AuthGate portal="operator">
        <OpsApp />
      </AuthGate>
    </AuthProvider>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {isOperationsConsole ? <OperationsEntry /> : <CustomerEntry />}
  </StrictMode>,
);
