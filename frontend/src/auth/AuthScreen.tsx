import { useState, type FormEvent } from "react";

import { Icon } from "../Icon";
import { useAuth } from "./AuthProvider";
import type { AuthPortal } from "./authClient";

interface DemoAccount {
  label: string;
  email: string;
  password: string;
}

const DEMO_ACCOUNTS: Record<AuthPortal, DemoAccount[]> = {
  user: [
    {
      label: "演示客户 A",
      email: "demo-user-a@example.com",
      password: "ShopCareDemo123!",
    },
    {
      label: "演示客户 B",
      email: "demo-user-b@example.com",
      password: "ShopCareDemo123!",
    },
  ],
  operator: [
    {
      label: "演示客服",
      email: "demo-agent@example.com",
      password: "ShopCareAgent123!",
    },
    {
      label: "演示主管",
      email: "demo-supervisor@example.com",
      password: "ShopCareSupervisor123!",
    },
  ],
};

const COPY: Record<
  AuthPortal,
  {
    kicker: string;
    loginTitle: string;
    registerTitle: string;
    loginSubtitle: string;
    registerSubtitle: string;
  }
> = {
  user: {
    kicker: "SHOPCARE CUSTOMER",
    loginTitle: "登录安心售后",
    registerTitle: "创建客户账号",
    loginSubtitle: "登录后可查询本人订单、物流和退货进度，也可以继续使用智能客服。",
    registerSubtitle: "注册成功后会直接登录，并自动进入客户服务台。",
  },
  operator: {
    kicker: "SHOPCARE OPERATIONS",
    loginTitle: "售后运营登录",
    registerTitle: "",
    loginSubtitle: "运营人员登录后处理退货工单；主管还可以重新投递支付死信。",
    registerSubtitle: "",
  },
};

export function AuthScreen({ portal }: { portal: AuthPortal }) {
  const { login, register } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const copy = COPY[portal];
  const isLogin = mode === "login";

  function fillDemoAccount(account: DemoAccount) {
    setMode("login");
    setEmail(account.email);
    setPassword(account.password);
    setError(null);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      if (isLogin) {
        await login(email, password);
      } else {
        await register(displayName, email, password);
      }
    } catch (caught) {
      const message =
        caught instanceof Error
          ? caught.message
          : isLogin
            ? "登录失败，请稍后重试。"
            : "注册失败，请稍后重试。";
      setError(
        /Failed to fetch|NetworkError|Load failed/i.test(message)
          ? "无法连接到服务，请确认后端已经启动。"
          : message,
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <main className="auth-card">
        <div className="auth-brand">
          <div className="brand">
            <div className="brand-mark">
              <span>售后</span>
            </div>
            <div>
              <span className="brand-name">安心售后</span>
              <span className="brand-sub">
                {portal === "user" ? "CUSTOMER PORTAL" : "OPERATIONS PORTAL"}
              </span>
            </div>
          </div>
          <span className="auth-secure">
            <Icon name="check" size={12} />
            安全登录
          </span>
        </div>

        <span className="auth-kicker">{copy.kicker}</span>
        <h1 className="auth-title">
          {isLogin ? copy.loginTitle : copy.registerTitle}
        </h1>
        <p className="auth-subtitle">
          {isLogin ? copy.loginSubtitle : copy.registerSubtitle}
        </p>

        {portal === "user" && (
          <div className="auth-tabs" role="tablist" aria-label="登录或注册">
            <button
              aria-selected={isLogin}
              className={isLogin ? "selected" : ""}
              disabled={busy}
              onClick={() => {
                setMode("login");
                setError(null);
              }}
              role="tab"
              type="button"
            >
              登录
            </button>
            <button
              aria-selected={!isLogin}
              className={!isLogin ? "selected" : ""}
              disabled={busy}
              onClick={() => {
                setMode("register");
                setError(null);
              }}
              role="tab"
              type="button"
            >
              注册
            </button>
          </div>
        )}

        <form className="auth-form" onSubmit={(event) => void submit(event)}>
          {!isLogin && (
            <label className="auth-field">
              <span>姓名</span>
              <input
                autoComplete="name"
                disabled={busy}
                maxLength={100}
                onChange={(event) => setDisplayName(event.target.value)}
                placeholder="例如：林安"
                required
                value={displayName}
              />
            </label>
          )}
          <label className="auth-field">
            <span>邮箱</span>
            <input
              autoComplete="email"
              disabled={busy}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="name@example.com"
              required
              type="email"
              value={email}
            />
          </label>
          <label className="auth-field">
            <span>密码</span>
            <input
              autoComplete={isLogin ? "current-password" : "new-password"}
              disabled={busy}
              minLength={isLogin ? 1 : 8}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={isLogin ? "请输入密码" : "至少 8 位字符"}
              required
              type="password"
              value={password}
            />
          </label>

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          <button className="auth-submit" disabled={busy} type="submit">
            {busy
              ? "正在处理…"
              : isLogin
                ? "登录"
                : "注册并进入服务台"}
          </button>
        </form>

        {isLogin && (
          <section className="auth-demo" aria-label="演示账号">
            <div className="auth-demo-head">
              <span>演示环境账号</span>
              <small>点击填入，再点击登录</small>
            </div>
            <div className="auth-demo-list">
              {DEMO_ACCOUNTS[portal].map((account) => (
                <button
                  className="auth-demo-account"
                  disabled={busy}
                  key={account.email}
                  onClick={() => fillDemoAccount(account)}
                  type="button"
                >
                  <strong>{account.label}</strong>
                  <span>{account.email}</span>
                  <small>{account.password}</small>
                </button>
              ))}
            </div>
          </section>
        )}

        <div className="auth-footer">
          {portal === "user" ? (
            <a href="/ops">运营人员入口</a>
          ) : (
            <a href="/">返回用户客服</a>
          )}
          <span>身份与权限均由服务端校验</span>
        </div>
      </main>
    </div>
  );
}
