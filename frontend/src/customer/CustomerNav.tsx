import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";

import { getUnreadCount } from "./customerApi";

const NAV_ITEMS = [
  { to: "/orders", label: "订单" },
  { to: "/returns", label: "退货" },
  { to: "/notifications", label: "通知" },
  { to: "/assistant", label: "智能客服" },
];

function useUnreadCount(): number {
  const [count, setCount] = useState(0);

  useEffect(() => {
    let active = true;
    async function load(): Promise<void> {
      try {
        const next = await getUnreadCount();
        if (active) {
          setCount(next);
        }
      } catch {
        // The current page will surface a useful error if the session is gone.
      }
    }
    void load();
    const timer = window.setInterval(() => void load(), 15000);
    const refresh = () => void load();
    window.addEventListener("focus", refresh);
    window.addEventListener("shopcare:notifications-changed", refresh);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("shopcare:notifications-changed", refresh);
    };
  }, []);

  return count;
}

export function CustomerNav() {
  const unreadCount = useUnreadCount();

  return (
    <nav className="customer-nav" aria-label="客户功能导航">
      {NAV_ITEMS.map((item) => (
        <NavLink
          className={({ isActive }) =>
            isActive ? "customer-nav-link active" : "customer-nav-link"
          }
          key={item.to}
          to={item.to}
        >
          {item.label}
          {item.to === "/notifications" && unreadCount > 0 && (
            <span className="customer-nav-badge" aria-label={`${unreadCount} 条未读通知`}>
              {unreadCount > 99 ? "99+" : unreadCount}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  );
}
