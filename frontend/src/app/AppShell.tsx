import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  BookOpenCheck,
  ChevronsUpDown,
  Compass,
  FolderKanban,
  MessageSquareText,
  StickyNote,
  BarChart3,
  Settings,
  LogOut,
  Plus,
  Sparkles,
} from "lucide-react";
import { api } from "@/api/client";
import { ResizeHandle, useResizableWidth } from "@/components/ResizableHandle";
import { useAuthStore } from "@/stores/authStore";
import { zhCN } from "@/i18n/zh-CN";

export function AppShell() {
  const { user, clearSession } = useAuthStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const sidebar = useResizableWidth({
    storageKey: "paperlens.sidebar.width",
    defaultWidth: 236,
    minWidth: 68,
    maxWidth: 320,
    side: "left",
  });
  const navExpanded = sidebar.width >= 140;
  const [creatingCol, setCreatingCol] = useState(false);
  const [newColName, setNewColName] = useState("");
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const userMenuRef = useRef<HTMLDivElement>(null);

  // Close user menu on outside click or Escape
  useEffect(() => {
    if (!userMenuOpen) return;
    const onPointerDown = (e: MouseEvent) => {
      if (userMenuRef.current && !userMenuRef.current.contains(e.target as Node)) {
        setUserMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setUserMenuOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [userMenuOpen]);

  const { data: collections = [] } = useQuery({
    queryKey: ["collections"],
    queryFn: api.listCollections,
  });

  const { data: authConfig } = useQuery({
    queryKey: ["auth-config"],
    queryFn: api.getAuthConfig,
    staleTime: Infinity,
  });

  const createColMutation = useMutation({
    mutationFn: (name: string) => api.createCollection(name),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: ["collections"] });
      setNewColName("");
      setCreatingCol(false);
      navigate(`/collections/${created.id}`);
    },
  });

  const handleLogout = async () => {
    setUserMenuOpen(false);
    try {
      await api.logout();
    } catch {
      // ignore
    }
    clearSession();
    navigate("/login");
  };

  const navItems = [
    { to: "/library", label: zhCN.nav.library, icon: BookOpen },
    { to: "/chat", label: "研究会话", icon: MessageSquareText },
    { to: "/notes", label: zhCN.nav.notes, icon: StickyNote },
    { to: "/methodologies", label: "方法论模板", icon: Compass },
  ];

  const userInitial = (user?.display_name || user?.email || "U").slice(0, 1).toUpperCase();

  return (
    <div className="flex h-full bg-paper text-ink">
      <aside
        style={{ width: sidebar.width }}
        className="flex flex-col border-r border-rule/80 bg-sheet/95 backdrop-blur-sm shrink-0"
        aria-label="主导航"
      >
        {/* Brand Header */}
        <div
          className={`h-16 flex items-center ${navExpanded ? "justify-between px-4" : "justify-center px-2"} gap-2 overflow-hidden shrink-0`}
        >
          <button
            type="button"
            onClick={() => navigate("/library")}
            className="flex items-center gap-2.5 min-w-0 text-left group"
            title={navExpanded ? undefined : zhCN.brand}
          >
            <div className="w-9 h-9 rounded-xl saas-brand-gradient text-white flex items-center justify-center shadow-btn-primary shrink-0 group-hover:scale-[1.03] transition-transform">
              <BookOpenCheck className="w-[18px] h-[18px]" strokeWidth={2.1} />
            </div>
            {navExpanded && (
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-bold text-[15.5px] tracking-tight text-ink whitespace-nowrap truncate">
                    {zhCN.brand}
                  </span>
                  <span className="px-1.5 py-0.5 rounded-full bg-accent-soft text-accent text-[10px] font-semibold leading-none shrink-0">
                    Pro
                  </span>
                </div>
                <div className="text-[11px] text-ink-2/80 truncate leading-tight mt-0.5">
                  可核验学术精读
                </div>
              </div>
            )}
          </button>
        </div>

        {/* Primary Navigation */}
        <nav className="flex-1 py-2 overflow-y-auto overflow-x-hidden">
          <div className="space-y-1 px-3">
            {navItems.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                title={navExpanded ? undefined : label}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-xl text-[13.5px] transition-all ${
                    isActive
                      ? "bg-accent-soft text-accent font-semibold shadow-[inset_0_0_0_1px_rgba(59,91,255,0.14)]"
                      : "text-ink-2 hover:bg-paper hover:text-ink"
                  } ${!navExpanded ? "justify-center px-0" : ""}`
                }
              >
                <Icon className="w-[17px] h-[17px] shrink-0" strokeWidth={1.9} />
                {navExpanded && <span className="whitespace-nowrap">{label}</span>}
              </NavLink>
            ))}
          </div>

          {/* Collections */}
          <div className="mt-5 pt-4 border-t border-rule/70 px-3">
            <div
              className={`flex items-center ${navExpanded ? "justify-between px-1.5" : "justify-center"} mb-2`}
            >
              <div
                className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-2/70"
                title={navExpanded ? undefined : zhCN.nav.collections}
              >
                <FolderKanban className="w-3.5 h-3.5 shrink-0" strokeWidth={1.9} />
                {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.collections}</span>}
              </div>
              {navExpanded && (
                <button
                  type="button"
                  onClick={() => setCreatingCol((v) => !v)}
                  className="p-1 text-ink-2 hover:text-accent hover:bg-accent-soft rounded-lg transition-colors"
                  title={zhCN.collection.newCollection}
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {navExpanded && creatingCol && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (newColName.trim()) createColMutation.mutate(newColName.trim());
                }}
                className="px-1 py-1.5"
              >
                <input
                  autoFocus
                  value={newColName}
                  onChange={(e) => setNewColName(e.target.value)}
                  placeholder="输入课题名称后回车"
                  className="w-full px-3 py-2 text-xs border border-rule rounded-xl bg-paper focus:outline-none focus:bg-sheet focus:border-accent focus:ring-2 focus:ring-accent/15"
                />
              </form>
            )}

            {navExpanded && (
              <div className="space-y-0.5 mt-1">
                {collections.length === 0 ? (
                  <p className="px-2.5 py-1.5 text-[11px] text-ink-2/70">
                    点击 + 创建研究课题夹
                  </p>
                ) : (
                  collections.map((c) => (
                    <NavLink
                      key={c.id}
                      to={`/collections/${c.id}`}
                      className={({ isActive }) =>
                        `flex items-center justify-between px-3 py-2 rounded-xl text-xs transition-all ${
                          isActive
                            ? "bg-accent-soft text-accent font-semibold"
                            : "text-ink-2 hover:bg-paper hover:text-ink"
                        }`
                      }
                    >
                      <span className="truncate">{c.name}</span>
                      <span className="text-[11px] px-1.5 py-0.5 rounded-full bg-paper text-ink-2 ml-2 tabular-nums leading-none">
                        {c.paper_count}
                      </span>
                    </NavLink>
                  ))
                )}
              </div>
            )}
          </div>
        </nav>

        {/* Bottom Utility Links + User Account Popover (never logs out on avatar click!) */}
        <div className="border-t border-rule/70 p-3 space-y-1 bg-paper/45 shrink-0">
          {user?.role === "admin" && (
            <NavLink
              to="/admin/evals"
              title={navExpanded ? undefined : zhCN.nav.evals}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2 rounded-xl text-[13px] transition-all ${
                  isActive
                    ? "bg-accent-soft text-accent font-semibold"
                    : "text-ink-2 hover:bg-sheet hover:text-ink"
                } ${!navExpanded ? "justify-center px-0" : ""}`
              }
            >
              <BarChart3 className="w-4 h-4 shrink-0" strokeWidth={1.9} />
              {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.evals}</span>}
            </NavLink>
          )}
          <NavLink
            to="/settings"
            title={navExpanded ? undefined : zhCN.nav.settings}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2 rounded-xl text-[13px] transition-all ${
                isActive
                  ? "bg-accent-soft text-accent font-semibold"
                  : "text-ink-2 hover:bg-sheet hover:text-ink"
              } ${!navExpanded ? "justify-center px-0" : ""}`
            }
          >
            <Settings className="w-4 h-4 shrink-0" strokeWidth={1.9} />
            {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.settings}</span>}
          </NavLink>

          <div ref={userMenuRef} className="relative pt-1.5 mt-1 border-t border-rule/70">
            {userMenuOpen && (
              <div
                role="menu"
                aria-label="账户菜单"
                className={`absolute bottom-full mb-2 z-50 w-56 rounded-2xl border border-rule/90 bg-sheet shadow-elevated p-1.5 ${
                  navExpanded ? "left-0 right-0 w-auto" : "left-1"
                }`}
              >
                <div className="px-3 py-2.5 border-b border-rule/70 mb-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-ink truncate">
                      {user?.display_name || "研究用户"}
                    </span>
                    <span className="px-1.5 py-0.5 rounded-full bg-accent-soft text-accent text-[10px] font-medium shrink-0">
                      {user?.role === "admin" ? "管理员" : "个人版"}
                    </span>
                  </div>
                  {user?.email && (
                    <div className="text-[11px] text-ink-2 truncate mt-0.5">{user.email}</div>
                  )}
                </div>

                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setUserMenuOpen(false);
                    navigate("/settings");
                  }}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs text-ink hover:bg-paper transition-colors"
                >
                  <Settings className="w-3.5 h-3.5 text-ink-2" />
                  <span>模型与偏好设置</span>
                </button>

                {user?.role === "admin" && (
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setUserMenuOpen(false);
                      navigate("/admin/evals");
                    }}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs text-ink hover:bg-paper transition-colors"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-ink-2" />
                    <span>评测与数据飞轮</span>
                  </button>
                )}

                <div className="my-1 border-t border-rule/70" />

                <button
                  type="button"
                  role="menuitem"
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-unsupported hover:bg-red-50 transition-colors"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span>{zhCN.nav.logout}</span>
                </button>
              </div>
            )}

            <button
              type="button"
              aria-haspopup="menu"
              aria-expanded={userMenuOpen}
              aria-label="打开账户菜单"
              onClick={() => setUserMenuOpen((prev) => !prev)}
              title={navExpanded ? undefined : user?.display_name || "账户与设置"}
              className={`w-full flex items-center gap-2.5 px-2 py-2 rounded-xl text-xs transition-all ${
                userMenuOpen
                  ? "bg-sheet shadow-card ring-1 ring-rule"
                  : "hover:bg-sheet hover:shadow-[0_1px_4px_rgba(17,24,39,0.05)]"
              } ${!navExpanded ? "justify-center" : ""}`}
            >
              <div className="w-8 h-8 rounded-full saas-brand-gradient text-white font-semibold text-xs flex items-center justify-center shrink-0 shadow-sm">
                {userInitial}
              </div>
              {navExpanded && (
                <>
                  <div className="flex-1 min-w-0 text-left">
                    <div className="text-xs font-semibold text-ink truncate leading-tight">
                      {user?.display_name || "研究用户"}
                    </div>
                    <div className="text-[11px] text-ink-2 truncate leading-tight mt-0.5">
                      {user?.email || "个人工作空间"}
                    </div>
                  </div>
                  <ChevronsUpDown className="w-3.5 h-3.5 shrink-0 text-ink-2/80" />
                </>
              )}
            </button>
          </div>
        </div>
      </aside>

      <ResizeHandle
        onMouseDown={sidebar.onMouseDown}
        onDoubleClick={sidebar.onDoubleClick}
        isDragging={sidebar.isDragging}
        label="拖动调整主导航侧边栏宽度（双击恢复默认）"
      />

      <main className="flex-1 min-w-0 h-full flex flex-col overflow-hidden">
        {authConfig?.sandbox_mode && (
          <div className="shrink-0 px-4 py-1.5 bg-amber-50/90 border-b border-amber-200/80 text-[12px] text-amber-900 flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>在线效果演示沙盒</strong>：仅用于功能体验，单账号最多上传{" "}
              {authConfig.sandbox_max_papers_per_user ?? 5} 篇论文，自定义上传数据满{" "}
              {authConfig.sandbox_retention_hours ?? 24} 小时自动清理（免 Key 可直接体验样例论文）。
            </span>
            <a
              href="https://github.com/JiqingJiang/paper-reading-assistant"
              target="_blank"
              rel="noreferrer"
              className="font-medium underline underline-offset-2 text-amber-950 hover:text-accent shrink-0"
            >
              GitHub 本地一键部署 →
            </a>
          </div>
        )}
        <div className="flex-1 min-h-0 overflow-y-auto">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
