import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BookOpenCheck,
  CheckCircle2,
  ScanSearch,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api, ApiClientError } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { zhCN } from "@/i18n/zh-CN";

const HIGHLIGHTS = [
  {
    icon: ScanSearch,
    title: "句子级原文精准溯源",
    desc: "每条结论绑定 PDF 页码与荧光笔高亮坐标，点击即回跳原文核对图表与公式。",
  },
  {
    icon: Sparkles,
    title: "混合检索 + Agent 深度研究",
    desc: "融合向量、BM25 与 RRF 重排，复杂跨篇综合与多轮追问自动拆解查证。",
  },
  {
    icon: ShieldCheck,
    title: "内置五层离线评测台",
    desc: "Recall@8、引用忠实度与全链路耗时可视化追踪，用客观数据证明回答靠谱。",
  },
];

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
      <div className="w-full max-w-[1280px] mx-auto grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-center px-6 py-10 lg:px-12">
        {/* Left commercial SaaS showcase */}
        <section className="hidden lg:flex lg:col-span-7 flex-col justify-center pr-4">
          <div className="inline-flex items-center gap-2 self-start px-3 py-1 rounded-full bg-sheet border border-rule shadow-card text-xs font-medium text-ink-2 mb-6">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>AI 学术研读工作台 · 句子级可溯源问答</span>
          </div>

          <h1 className="text-[38px] leading-[1.18] font-bold tracking-tight text-ink mb-4">
            像与资深师兄对话一样，
            <span className="block bg-gradient-to-r from-indigo-600 via-violet-600 to-indigo-500 bg-clip-text text-transparent">
              精读每一篇学术论文
            </span>
          </h1>

          <p className="text-[15px] leading-relaxed text-ink-2 max-w-xl mb-8">
            上传中英文双栏 PDF，自动解析正文、表格与公式结构。支持单篇精读、跨篇对比表与综述初稿生成，每一句回答都可一键回跳原文高亮核验。
          </p>

          <div className="space-y-3.5 max-w-xl mb-8">
            {HIGHLIGHTS.map(({ icon: Icon, title, desc }) => (
              <div
                key={title}
                className="flex items-start gap-3.5 p-4 rounded-xl bg-sheet/90 backdrop-blur-sm border border-rule/80 shadow-card hover:shadow-card-hover hover:border-accent/25 transition-all"
              >
                <div className="w-9 h-9 rounded-lg bg-accent-soft text-accent flex items-center justify-center shrink-0 mt-0.5">
                  <Icon className="w-[18px] h-[18px]" strokeWidth={1.8} />
                </div>
                <div className="min-w-0">
                  <h2 className="text-sm font-semibold text-ink mb-0.5">{title}</h2>
                  <p className="text-xs leading-relaxed text-ink-2">{desc}</p>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-ink-2">
            {["版面与图表精准解析", "多供应商模型自由切换", "零 Docker 本地一键运行"].map(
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
          <div className="w-full max-w-[420px] bg-sheet border border-rule/90 rounded-2xl shadow-elevated p-8">
            <div className="mb-6">
              <div className="flex items-center justify-between mb-5">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-xl saas-brand-gradient text-white flex items-center justify-center shadow-btn-primary">
                    <BookOpenCheck className="w-4.5 h-4.5" strokeWidth={2} />
                  </div>
                  <div>
                    <div className="font-bold text-[16px] tracking-tight text-ink leading-none">
                      {zhCN.brand}
                    </div>
                    <div className="text-[11px] text-ink-2 mt-0.5">Research Copilot</div>
                  </div>
                </div>
                <span className="px-2 py-0.5 rounded-full bg-accent-soft text-accent text-[11px] font-medium">
                  Workspace
                </span>
              </div>

              <h2 className="text-[22px] font-semibold tracking-tight text-ink">
                {mode === "login" ? zhCN.auth.loginTitle : zhCN.auth.registerTitle}
              </h2>
              <p className="text-xs text-ink-2 mt-1">
                {mode === "register"
                  ? zhCN.auth.firstUserHint
                  : "进入你的专属文献库与可溯源研究工作台"}
              </p>
            </div>

            {error && (
              <div
                role="alert"
                className="mb-4 px-3.5 py-2.5 rounded-lg border border-unsupported/25 bg-red-50 text-unsupported text-xs leading-relaxed"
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
                    placeholder="例如：张明"
                    className="w-full px-3.5 py-2.5 border border-rule rounded-lg bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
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
                  className="w-full px-3.5 py-2.5 border border-rule rounded-lg bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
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
                  className="w-full px-3.5 py-2.5 border border-rule rounded-lg bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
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
                    className="w-full px-3.5 py-2.5 border border-rule rounded-lg bg-sheet text-ink text-sm placeholder:text-ink-2/60 focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/15 transition-all"
                  />
                </div>
              )}

              <button
                type="submit"
                disabled={submitting}
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg saas-brand-gradient hover:brightness-105 active:scale-[0.99] text-white text-sm font-medium shadow-btn-primary transition-all disabled:opacity-50"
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
                className="text-xs font-medium text-accent hover:text-accent-hover hover:underline transition-colors"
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
