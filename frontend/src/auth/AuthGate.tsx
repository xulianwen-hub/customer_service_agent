import type { ReactNode } from "react";

import { useAuth } from "./AuthProvider";
import { AuthScreen } from "./AuthScreen";
import type { AuthPortal } from "./authClient";

export function AuthGate({
  portal,
  children,
}: {
  portal: AuthPortal;
  children: ReactNode;
}) {
  const { status } = useAuth();

  if (status === "loading") {
    return (
      <div className="auth-shell">
        <div className="auth-loading" role="status">
          正在恢复登录状态…
        </div>
      </div>
    );
  }

  if (status === "unauthenticated") {
    return <AuthScreen portal={portal} />;
  }

  return <>{children}</>;
}
