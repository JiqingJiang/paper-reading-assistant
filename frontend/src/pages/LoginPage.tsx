import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, ApiClientError } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { zhCN } from "@/i18n/zh-CN";

export function LoginPage() {
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const { data: authConfig } = useQuery({
    queryKey: ["auth-config"],
    queryFn: api.getAuthConfig,
    retry: false,
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const resp =
        mode === "login"
          ? await api.login(email, password)
          : await api.register({
              email,
              password,
              display_name: displayName,
              invite_code: inviteCode || undefined,
            });
      setSession(resp.access_token, resp.user);
      navigate("/library", { replace: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("连接服务失败，请确认后端已启动。");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-full bg-paper flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-[380px] bg-sheet border border-rule rounded-[8px] p-7">
        <div className="mb-6">
          <div className="flex items-center gap-2.5 mb-2">
            <div className="w-7 h-7 rounded-[6px] bg-accent text-white flex items-center justify-center font-serif font-semibold text-sm">
              P
            </div>
            <span className="font-semibold text-base text-ink">{zhCN.brand}</span>
          </div>
          <h1 className="text-[20px] font-semibold text-ink">
            {mode === "login" ? zhCN.auth.loginTitle : zhCN.auth.registerTitle}
          </h1>
          <p className="text-xs text-ink-2 mt-1">
            {mode === "register" ? zhCN.auth.firstUserHint : "面向学术论文的可溯源研读工作台"}
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-4 px-3 py-2 rounded-[6px] border border-unsupported/30 bg-[#fef3f2] text-unsupported text-xs"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "register" && (
            <div>
              <label htmlFor="displayName" className="block text-xs text-ink-2 mb-1">
                {zhCN.auth.displayName}
              </label>
              <input
                id="displayName"
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="例如：张明"
                className="w-full px-3 py-2 border border-rule rounded-[6px] bg-sheet text-ink text-sm"
              />
            </div>
          )}

          <div>
            <label htmlFor="email" className="block text-xs text-ink-2 mb-1">
              {zhCN.auth.email}
            </label>
            <input
              id="email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="name@university.edu"
              className="w-full px-3 py-2 border border-rule rounded-[6px] bg-sheet text-ink text-sm"
            />
          </div>

          <div>
            <label htmlFor="password" className="block text-xs text-ink-2 mb-1">
              {zhCN.auth.password}
            </label>
            <input
              id="password"
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "register" ? "至少 8 位密码" : "输入密码"}
              className="w-full px-3 py-2 border border-rule rounded-[6px] bg-sheet text-ink text-sm"
            />
          </div>

          {mode === "register" && authConfig?.registration_mode === "invite" && (
            <div>
              <label htmlFor="inviteCode" className="block text-xs text-ink-2 mb-1">
                {zhCN.auth.inviteCode}
              </label>
              <input
                id="inviteCode"
                type="text"
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value)}
                placeholder="输入管理员提供的邀请码"
                className="w-full px-3 py-2 border border-rule rounded-[6px] bg-sheet text-ink text-sm"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2 px-4 rounded-[6px] bg-accent hover:bg-[#1c463b] text-white text-sm font-medium disabled:opacity-50"
          >
            {submitting
              ? "请稍候…"
              : mode === "login"
                ? zhCN.auth.loginBtn
                : zhCN.auth.registerBtn}
          </button>
        </form>

        <div className="mt-5 pt-4 border-t border-rule text-center">
          <button
            type="button"
            onClick={() => {
              setMode(mode === "login" ? "register" : "login");
              setError(null);
            }}
            className="text-xs text-accent hover:underline"
          >
            {mode === "login" ? zhCN.auth.switchToRegister : zhCN.auth.switchToLogin}
          </button>
        </div>
      </div>
    </div>
  );
}
