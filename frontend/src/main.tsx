import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";

import OpsApp from "./OpsApp";
import { AuthGate } from "./auth/AuthGate";
import { AuthProvider } from "./auth/AuthProvider";
import { CustomerRoutes } from "./customer/CustomerRoutes";
import "./styles.css";

const isOperationsConsole = window.location.pathname.startsWith("/ops");

function CustomerEntry() {
  return (
    <BrowserRouter>
      <AuthProvider portal="user">
        <AuthGate portal="user">
          <CustomerRoutes />
        </AuthGate>
      </AuthProvider>
    </BrowserRouter>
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
