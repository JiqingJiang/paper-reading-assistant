import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  BookOpenCheck,
  Compass,
  FolderKanban,
  MessageSquareText,
  StickyNote,
  BarChart3,
  Settings,
  LogOut,
  Plus,
  PanelLeftClose,
  PanelLeftOpen,
} from "lucide-react";
import { api } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { zhCN } from "@/i18n/zh-CN";

const SIDEBAR_STORAGE_KEY = "paperlens.sidebar.expanded";

export function AppShell() {
  const { user, clearSession } = useAuthStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [navExpanded, setNavExpanded] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem(SIDEBAR_STORAGE_KEY);
      return saved === null ? true : saved === "true";
    } catch {
      return true;
    }
  });
  const [creatingCol, setCreatingCol] = useState(false);
  const [newColName, setNewColName] = useState("");

  const toggleSidebar = () => {
    setNavExpanded((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const { data: collections = [] } = useQuery({
    queryKey: ["collections"],
    queryFn: api.listCollections,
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
    try {
      await api.logout();
    } catch {
      // ignore
    }
    clearSession();
    navigate("/login");
  };

  const coreNavItems = [
    { to: "/library", label: zhCN.nav.library, icon: BookOpen },
    { to: "/notes", label: zhCN.nav.notes, icon: StickyNote },
  ];
  const advancedNavItems = [
    { to: "/chat", label: "多篇对比与问答", icon: MessageSquareText },
    { to: "/methodologies", label: "精读方法论", icon: Compass },
  ];

  const userInitial = (user?.display_name || user?.email || "U").slice(0, 1).toUpperCase();

  return (
    <div className="flex h-full bg-paper text-ink">
      <aside
        className={`flex flex-col border-r border-rule/90 bg-sheet shadow-[1px_0_8px_rgba(15,23,42,0.03)] transition-all duration-150 shrink-0 ${
          navExpanded ? "w-60" : "w-16"
        }`}
        aria-label="主导航"
      >
        <div className="h-14 flex items-center justify-between px-3.5 border-b border-rule/80 gap-2 overflow-hidden">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg saas-brand-gradient text-white flex items-center justify-center shadow-btn-primary shrink-0">
              <BookOpenCheck className="w-4 h-4" strokeWidth={2} />
            </div>
            {navExpanded && (
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="font-bold text-[15px] tracking-tight text-ink whitespace-nowrap truncate">
                  {zhCN.brand}
                </span>
                <span className="px-1.5 py-0.2 rounded-md bg-accent-soft text-accent text-[10px] font-semibold tracking-wide shrink-0">
                  AI
                </span>
              </div>
            )}
          </div>
          {navExpanded && (
            <button
              type="button"
              onClick={toggleSidebar}
              className="p-1.5 rounded-lg text-ink-2 hover:text-ink hover:bg-paper transition-colors shrink-0"
              title="收起侧边栏"
              aria-label="收起侧边栏"
            >
              <PanelLeftClose className="w-4 h-4" />
            </button>
          )}
        </div>

        {!navExpanded && (
          <div className="px-2.5 pt-2.5 flex justify-center">
            <button
              type="button"
              onClick={toggleSidebar}
              className="p-2 rounded-lg text-ink-2 hover:text-ink hover:bg-paper transition-colors"
              title="展开侧边栏"
              aria-label="展开侧边栏"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>
          </div>
        )}

        <nav className="flex-1 py-3 overflow-y-auto overflow-x-hidden">
          {navExpanded && (
            <div className="px-4 mb-1.5 text-[11px] font-medium text-ink-2/80 tracking-wide">
              核心精读
            </div>
          )}
          <div className="space-y-1 px-2.5">
            {coreNavItems.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                title={navExpanded ? undefined : label}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-2.5 py-2 rounded-lg text-[13.5px] transition-all ${
                    isActive
                      ? "bg-accent-soft text-accent font-medium shadow-[inset_0_0_0_1px_rgba(79,70,229,0.14)]"
                      : "text-ink-2 hover:bg-paper hover:text-ink"
                  } ${!navExpanded ? "justify-center" : ""}`
                }
              >
                <Icon className="w-4 h-4 shrink-0" strokeWidth={1.85} />
                {navExpanded && <span className="whitespace-nowrap">{label}</span>}
              </NavLink>
            ))}
          </div>

          {navExpanded && (
            <div className="px-4 mt-4 mb-1.5 text-[11px] font-medium text-ink-2/80 tracking-wide">
              进阶工作流
            </div>
          )}
          <div className="space-y-1 px-2.5">
            {advancedNavItems.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                title={navExpanded ? undefined : label}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-2.5 py-2 rounded-lg text-[13.5px] transition-all ${
                    isActive
                      ? "bg-accent-soft text-accent font-medium shadow-[inset_0_0_0_1px_rgba(79,70,229,0.14)]"
                      : "text-ink-2 hover:bg-paper hover:text-ink"
                  } ${!navExpanded ? "justify-center" : ""}`
                }
              >
                <Icon className="w-4 h-4 shrink-0" strokeWidth={1.85} />
                {navExpanded && <span className="whitespace-nowrap">{label}</span>}
              </NavLink>
            ))}
          </div>

          <div className="mt-5 pt-4 border-t border-rule/80 px-2.5">
            <div
              className={`flex items-center ${navExpanded ? "justify-between px-1.5" : "justify-center"} mb-1.5`}
            >
              <div
                className="flex items-center gap-2 text-[11px] font-medium text-ink-2/80 tracking-wide"
                title={navExpanded ? undefined : zhCN.nav.collections}
              >
                <FolderKanban className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} />
                {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.collections}</span>}
              </div>
              {navExpanded && (
                <button
                  type="button"
                  onClick={() => setCreatingCol((v) => !v)}
                  className="p-1 text-ink-2 hover:text-accent hover:bg-accent-soft rounded-md transition-colors"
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
                  className="w-full px-2.5 py-1.5 text-xs border border-rule rounded-lg bg-paper focus:outline-none focus:bg-sheet focus:border-accent focus:ring-2 focus:ring-accent/15"
                />
              </form>
            )}

            {navExpanded && (
              <div className="space-y-0.5 mt-1">
                {collections.map((c) => (
                  <NavLink
                    key={c.id}
                    to={`/collections/${c.id}`}
                    className={({ isActive }) =>
                      `flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs transition-all ${
                        isActive
                          ? "bg-accent-soft text-accent font-medium"
                          : "text-ink-2 hover:bg-paper hover:text-ink"
                      }`
                    }
                  >
                    <span className="truncate">{c.name}</span>
                    <span className="text-[11px] px-1.5 py-0.2 rounded-full bg-paper text-ink-2 ml-2 tabular-nums">
                      {c.paper_count}
                    </span>
                  </NavLink>
                ))}
              </div>
            )}
          </div>
        </nav>

        <div className="border-t border-rule/80 p-2.5 space-y-1 bg-paper/40">
          {user?.role === "admin" && (
            <NavLink
              to="/admin/evals"
              title={navExpanded ? undefined : zhCN.nav.evals}
              className={({ isActive }) =>
                `flex items-center gap-3 px-2.5 py-2 rounded-lg text-[13px] transition-all ${
                  isActive
                    ? "bg-accent-soft text-accent font-medium shadow-[inset_0_0_0_1px_rgba(79,70,229,0.14)]"
                    : "text-ink-2 hover:bg-sheet hover:text-ink"
                } ${!navExpanded ? "justify-center" : ""}`
              }
            >
              <BarChart3 className="w-4 h-4 shrink-0" strokeWidth={1.85} />
              {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.evals}</span>}
            </NavLink>
          )}
          <NavLink
            to="/settings"
            title={navExpanded ? undefined : zhCN.nav.settings}
            className={({ isActive }) =>
              `flex items-center gap-3 px-2.5 py-2 rounded-lg text-[13px] transition-all ${
                isActive
                  ? "bg-accent-soft text-accent font-medium shadow-[inset_0_0_0_1px_rgba(79,70,229,0.14)]"
                  : "text-ink-2 hover:bg-sheet hover:text-ink"
              } ${!navExpanded ? "justify-center" : ""}`
            }
          >
            <Settings className="w-4 h-4 shrink-0" strokeWidth={1.85} />
            {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.settings}</span>}
          </NavLink>

          <div className="pt-1.5 mt-1 border-t border-rule/70">
            <button
              type="button"
              onClick={handleLogout}
              title={navExpanded ? undefined : `${zhCN.nav.logout}（${user?.display_name}）`}
              className={`w-full flex items-center gap-2.5 px-2 py-2 rounded-lg text-xs text-ink-2 hover:bg-sheet hover:text-ink transition-colors ${
                !navExpanded ? "justify-center" : ""
              }`}
            >
              <div className="w-6 h-6 rounded-full bg-accent-soft text-accent font-semibold text-[11px] flex items-center justify-center shrink-0">
                {userInitial}
              </div>
              {navExpanded && (
                <>
                  <div className="flex-1 min-w-0 text-left">
                    <div className="text-xs font-medium text-ink truncate">
                      {user?.display_name || "研究用户"}
                    </div>
                  </div>
                  <LogOut className="w-3.5 h-3.5 shrink-0 text-ink-2" />
                </>
              )}
            </button>
          </div>
        </div>
      </aside>

      <main className="flex-1 min-w-0 h-full overflow-y-auto">
        <Outlet />
      </main>
    </div>
  );
}
