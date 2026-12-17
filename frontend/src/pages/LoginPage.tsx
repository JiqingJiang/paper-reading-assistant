import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpenCheck,
  Check,
  CheckCircle2,
  FileText,
  Sparkles,
} from "lucide-react";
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
    <div className="min-h-full saas-mesh-bg flex items-stretch">
      <div className="w-full max-w-[1260px] mx-auto grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-14 items-center px-6 py-10 lg:px-12">
        {/* Left commercial C-end product showcase */}
        <section className="hidden lg:flex lg:col-span-7 flex-col justify-center pr-2">
          <div className="inline-flex items-center gap-2 self-start px-3.5 py-1.5 rounded-full bg-sheet/90 border border-rule shadow-card text-xs font-medium text-ink-2 mb-6">
            <Sparkles className="w-3.5 h-3.5 text-accent" />
            <span>可核验的 AI 论文精读工作台 · 3 分钟上手</span>
          </div>

          <h1 className="text-[42px] leading-[1.16] font-bold tracking-tight text-ink mb-4">
            读论文不怕 AI 编造，
            <span className="block bg-gradient-to-r from-[#3b5bff] via-[#6d4aff] to-[#3b5bff] bg-clip-text text-transparent">
              每句结论都能一键验伪
            </span>
          </h1>

          <p className="text-[15px] leading-relaxed text-ink-2 max-w-xl mb-8">
            上传双栏学术 PDF，自动解析正文、三线表与公式结构。每条回答均附带核验状态角标，点击即 350ms 荧光笔回跳原文精确句段。
          </p>

          {/* Live-style Product Preview Mockup Card */}
          <div className="max-w-xl rounded-3xl border border-rule/90 bg-sheet/95 backdrop-blur-md shadow-elevated p-5 mb-7">
            <div className="flex items-center justify-between pb-3 mb-3.5 border-b border-rule/70">
              <div className="flex items-center gap-2 text-xs font-medium text-ink">
                <FileText className="w-4 h-4 text-accent" />
                <span>Attention Is All You Need.pdf · 第 4 页</span>
              </div>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[11px] font-semibold">
                <Check className="w-3 h-3" />
                <span>原文已核验 96%</span>
              </span>
            </div>

            <div className="space-y-3">
              <div className="text-[13px] leading-relaxed text-ink">
                多头注意力通过将查询、键和值线性投影到{" "}
                <span className="font-semibold">h = 8</span> 个平行子空间，使模型能同时关注不同位置与不同表示子空间的信息
                <span className="inline-flex items-center gap-0.5 ml-1 px-1.5 py-0.5 rounded-md bg-emerald-50 border border-emerald-200 text-emerald-700 text-[11px] font-semibold align-baseline">
                  [1] ✓
                </span>
                。
              </div>

              <div className="rounded-2xl bg-[#fffdf0] border border-amber-200/90 p-3 text-xs text-ink/90 leading-relaxed">
                <div className="text-[10px] font-semibold text-amber-700 uppercase tracking-wide mb-1">
                  原文高亮定位 · Section 3.2.2 Multi-Head Attention
                </div>
                <span className="bg-highlight/80 px-1 rounded">
                  “Multi-head attention allows the model to jointly attend to information from
                  different representation subspaces at different positions.”
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-ink-2">
            {["免配 Key 体验样例论文", "API Key 静态加密本地保存", "支持多模型随时切换"].map(
              (item) => (
                <span key={item} className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-accent" />
                  <span>{item}</span>
                </span>
              )
            )}
          </div>
        </section>

        {/* Right elevated Auth Card */}
        <section className="lg:col-span-5 flex justify-center lg:justify-end">
          <div className="w-full max-w-[420px] bg-sheet border border-rule/90 rounded-3xl shadow-elevated p-8">
            <div className="mb-6">
              <div className="flex items-center justify-between mb-5">
                <div className="flex items-center gap-2.5">
                  <div className="w-10 h-10 rounded-xl saas-brand-gradient text-white flex items-center justify-center shadow-btn-primary">
                    <BookOpenCheck className="w-5 h-5" strokeWidth={2} />
                  </div>
                  <div>
                    <div className="font-bold text-[17px] tracking-tight text-ink leading-none">
                      {zhCN.brand}
                    </div>
                    <div className="text-[11px] text-ink-2 mt-1">可核验 AI 学术精读</div>
                  </div>
                </div>
                <span className="px-2.5 py-0.5 rounded-full bg-accent-soft text-accent text-[11px] font-semibold">
                  Pro
                </span>
              </div>

              <h2 className="text-[22px] font-bold tracking-tight text-ink">
                {mode === "login" ? zhCN.auth.loginTitle : zhCN.auth.registerTitle}
              </h2>
              <p className="text-xs text-ink-2 mt-1">
                {mode === "register"
                  ? zhCN.auth.firstUserHint
                  : "欢迎回来，继续你的可溯源文献精读"}
              </p>
              {authConfig?.sandbox_mode && (
                <div className="mt-3 px-3 py-2 rounded-xl border border-amber-200/90 bg-amber-50/80 text-[11.5px] text-amber-900 leading-relaxed">
                  <strong>在线效果演示沙盒</strong>：仅作功能体验，单账号上限{" "}
                  {authConfig.sandbox_max_papers_per_user ?? 5} 篇论文，自定义上传数据满{" "}
                  {authConfig.sandbox_retention_hours ?? 24} 小时自动清理。长期使用请前往{" "}
                  <a
                    href="https://github.com/JiqingJiang/paper-reading-assistant"
                    target="_blank"
                    rel="noreferrer"
                    className="underline underline-offset-2 font-medium text-amber-950"
                  >
                    GitHub 本地部署
                  </a>
                  。
                </div>
              )}
            </div>

            {error && (
              <div
                role="alert"
                className="mb-4 px-3.5 py-2.5 rounded-xl border border-unsupported/25 bg-red-50 text-unsupported text-xs leading-relaxed"
              >
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === "register" && (
                <div>
                  <label
                    htmlFor="displayName"
                    className="block text-xs font-medium text-ink mb-1.5"
                  >
                    {zhCN.auth.displayName}
                  </label>
                  <input
                    id="displayName"
                    type="text"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="输入你的显示名称"
                    className="w-full px-3.5 py-2.5 border border-rule rounded-xl bg-paper/50 focus:bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
                  />
                </div>
              )}

              <div>
                <label htmlFor="email" className="block text-xs font-medium text-ink mb-1.5">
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
                  className="w-full px-3.5 py-2.5 border border-rule rounded-xl bg-paper/50 focus:bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
                />
              </div>

              <div>
                <label htmlFor="password" className="block text-xs font-medium text-ink mb-1.5">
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
                  className="w-full px-3.5 py-2.5 border border-rule rounded-xl bg-paper/50 focus:bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
                />
              </div>

              {mode === "register" && authConfig?.registration_mode === "invite" && (
                <div>
                  <label
                    htmlFor="inviteCode"
                    className="block text-xs font-medium text-ink mb-1.5"
                  >
                    {zhCN.auth.inviteCode}
                  </label>
                  <input
                    id="inviteCode"
                    type="text"
                    value={inviteCode}
                    onChange={(e) => setInviteCode(e.target.value)}
                    placeholder="输入管理员提供的邀请码"
                    className="w-full px-3.5 py-2.5 border border-rule rounded-xl bg-paper/50 focus:bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
                  />
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl saas-brand-gradient hover:brightness-105 active:scale-[0.98] text-white text-sm font-semibold shadow-btn-primary transition-all disabled:opacity-50"
              >
                <span>
                  {submitting
                    ? "请稍候…"
                    : mode === "login"
                      ? zhCN.auth.loginBtn
                      : zhCN.auth.registerBtn}
                </span>
                {!submitting && <ArrowRight className="w-4 h-4" />}
              </button>
            </form>

            <div className="mt-6 pt-5 border-t border-rule/80 text-center">
              <button
                type="button"
                onClick={() => {
                  setMode(mode === "login" ? "register" : "login");
                  setError(null);
                }}
                className="text-xs font-semibold text-accent hover:text-accent-hover hover:underline transition-colors"
              >
                {mode === "login" ? zhCN.auth.switchToRegister : zhCN.auth.switchToLogin}
              </button>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
