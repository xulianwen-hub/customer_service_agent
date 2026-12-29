import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  loginWithPassword,
  logoutSession,
  refreshSession,
  registerCustomer,
  subscribeSessionExpired,
  type AuthPayload,
  type AuthPortal,
  type AuthPrincipal,
  type AuthStatus,
} from "./authClient";

interface AuthContextValue {
  status: AuthStatus;
  principal: AuthPrincipal | null;
  login: (email: string, password: string) => Promise<void>;
  register: (
    displayName: string,
    email: string,
    password: string,
  ) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function applyPayload(
  setter: (principal: AuthPrincipal) => void,
  setStatus: (status: AuthStatus) => void,
  payload: AuthPayload,
): void {
  setter(payload.principal);
  setStatus("authenticated");
}

export function AuthProvider({
  portal,
  children,
}: {
  portal: AuthPortal;
  children: ReactNode;
}) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [principal, setPrincipal] = useState<AuthPrincipal | null>(null);

  useEffect(() => {
    let active = true;
    setStatus("loading");
    setPrincipal(null);
    const unsubscribe = subscribeSessionExpired(portal, () => {
      if (active) {
        setPrincipal(null);
        setStatus("unauthenticated");
      }
    });

    void refreshSession(portal).then((payload) => {
      if (!active) {
        return;
      }
      if (payload) {
        applyPayload(setPrincipal, setStatus, payload);
      } else {
        setStatus("unauthenticated");
      }
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [portal]);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      principal,
      async login(email, password) {
        const payload = await loginWithPassword(portal, email, password);
        applyPayload(setPrincipal, setStatus, payload);
      },
      async register(displayName, email, password) {
        if (portal !== "user") {
          throw new Error("运营账号不支持自助注册。");
        }
        const payload = await registerCustomer(displayName, email, password);
        applyPayload(setPrincipal, setStatus, payload);
      },
      async logout() {
        try {
          await logoutSession(portal);
        } catch {
          // Local sign-out must still succeed if the server is temporarily unreachable.
        } finally {
          setPrincipal(null);
          setStatus("unauthenticated");
        }
      },
    }),
    [portal, principal, status],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}

export function useRequiredAuth(): {
  principal: AuthPrincipal;
  logout: () => Promise<void>;
} {
  const { principal, logout } = useAuth();
  if (!principal) {
    throw new Error("This component requires an authenticated principal");
  }
  return { principal, logout };
}
