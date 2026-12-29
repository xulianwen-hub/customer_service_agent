export type AuthPortal = "user" | "operator";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated";

export interface AuthPrincipal {
  id: string;
  type: "USER" | "OPERATOR";
  display_name: string;
  email: string | null;
  roles: string[];
  tenant_id: string;
}

export interface AuthPayload {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  principal: AuthPrincipal;
}

export class AuthApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
  ) {
    super(message);
    this.name = "AuthApiError";
  }
}

interface AuthErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
  detail?: unknown;
}

const accessTokens: Record<AuthPortal, string | null> = {
  user: null,
  operator: null,
};

const refreshInFlight: Partial<Record<AuthPortal, Promise<AuthPayload | null>>> =
  {};
const expiredListeners: Record<AuthPortal, Set<() => void>> = {
  user: new Set(),
  operator: new Set(),
};

function authPath(portal: AuthPortal, suffix: string): string {
  return portal === "user" ? `/api/auth/${suffix}` : `/api/auth/operator/${suffix}`;
}

export function setAccessToken(portal: AuthPortal, token: string): void {
  accessTokens[portal] = token;
}

export function clearAccessToken(portal: AuthPortal): void {
  accessTokens[portal] = null;
}

export function subscribeSessionExpired(
  portal: AuthPortal,
  listener: () => void,
): () => void {
  expiredListeners[portal].add(listener);
  return () => {
    expiredListeners[portal].delete(listener);
  };
}

function notifySessionExpired(portal: AuthPortal): void {
  for (const listener of expiredListeners[portal]) {
    listener();
  }
}

async function authError(
  response: Response,
  fallback: string,
): Promise<AuthApiError> {
  const payload = (await response.json().catch(() => null)) as
    | AuthErrorPayload
    | null;
  const message =
    payload?.error?.message ??
    (Array.isArray(payload?.detail) ? "请检查输入内容是否正确。" : fallback);
  return new AuthApiError(
    message,
    response.status,
    payload?.error?.code ?? "request_failed",
  );
}

async function submitAuth(
  path: string,
  body: Record<string, string>,
): Promise<AuthPayload> {
  const response = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw await authError(response, "认证请求失败，请稍后重试。");
  }
  return (await response.json()) as AuthPayload;
}

export async function loginWithPassword(
  portal: AuthPortal,
  email: string,
  password: string,
): Promise<AuthPayload> {
  const path = portal === "user" ? "/api/auth/login" : "/api/auth/operator/login";
  const payload = await submitAuth(path, { email, password });
  setAccessToken(portal, payload.access_token);
  return payload;
}

export async function registerCustomer(
  displayName: string,
  email: string,
  password: string,
): Promise<AuthPayload> {
  const payload = await submitAuth("/api/auth/register", {
    display_name: displayName,
    email,
    password,
  });
  setAccessToken("user", payload.access_token);
  return payload;
}

export async function refreshSession(
  portal: AuthPortal,
): Promise<AuthPayload | null> {
  const existing = refreshInFlight[portal];
  if (existing) {
    return existing;
  }

  const request = (async () => {
    try {
      const response = await fetch(authPath(portal, "refresh"), {
        method: "POST",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      if (!response.ok) {
        clearAccessToken(portal);
        return null;
      }
      const payload = (await response.json()) as AuthPayload;
      setAccessToken(portal, payload.access_token);
      return payload;
    } catch {
      clearAccessToken(portal);
      return null;
    } finally {
      delete refreshInFlight[portal];
    }
  })();

  refreshInFlight[portal] = request;
  return request;
}

export async function logoutSession(portal: AuthPortal): Promise<void> {
  try {
    await fetch(authPath(portal, "logout"), {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
  } finally {
    clearAccessToken(portal);
  }
}

export async function authorizedFetch(
  portal: AuthPortal,
  input: string,
  init: RequestInit = {},
): Promise<Response> {
  async function execute(): Promise<Response> {
    const headers = new Headers(init.headers);
    const token = accessTokens[portal];
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    return fetch(input, {
      ...init,
      headers,
      credentials: "same-origin",
    });
  }

  let response = await execute();
  if (response.status !== 401) {
    return response;
  }

  const refreshed = await refreshSession(portal);
  if (!refreshed) {
    notifySessionExpired(portal);
    return response;
  }

  response = await execute();
  if (response.status === 401) {
    clearAccessToken(portal);
    notifySessionExpired(portal);
  }
  return response;
}
