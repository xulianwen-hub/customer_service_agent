import { Link, Outlet } from "react-router-dom";

import { useRequiredAuth } from "../auth/AuthProvider";
import { CustomerNav } from "./CustomerNav";

export function CustomerShell() {
  const { principal, logout } = useRequiredAuth();

  return (
    <div className="customer-shell">
      <header className="customer-topbar">
        <Link className="brand customer-brand" to="/orders">
          <div className="brand-mark">
            <span>售后</span>
          </div>
          <div>
            <span className="brand-name">安心售后</span>
            <span className="brand-sub">CUSTOMER SERVICE</span>
          </div>
        </Link>
        <CustomerNav />
        <div className="customer-account">
          <div>
            <span className="customer-account-name">{principal.display_name}</span>
            <span className="customer-account-email">
              {principal.email ?? principal.id}
            </span>
          </div>
          <button
            className="customer-logout"
            onClick={() => void logout()}
            type="button"
          >
            退出
          </button>
        </div>
      </header>
      <main className="customer-content">
        <Outlet />
      </main>
    </div>
  );
}
