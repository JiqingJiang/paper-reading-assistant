import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  FolderKanban,
  MessageSquareText,
  Table2,
  FileText,
  StickyNote,
  BarChart3,
  Settings,
  LogOut,
  Plus,
} from "lucide-react";
import { api } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { zhCN } from "@/i18n/zh-CN";

export function AppShell() {
  const { user, clearSession } = useAuthStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [navExpanded, setNavExpanded] = useState(false);
  const [creatingCol, setCreatingCol] = useState(false);
  const [newColName, setNewColName] = useState("");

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

  const navItems = [
    { to: "/library", label: zhCN.nav.library, icon: BookOpen },
    { to: "/chat", label: zhCN.nav.chat, icon: MessageSquareText },
    { to: "/compare", label: zhCN.nav.compare, icon: Table2 },
    { to: "/reviews", label: zhCN.nav.reviews, icon: FileText },
    { to: "/notes", label: zhCN.nav.notes, icon: StickyNote },
  ];

  return (
    <div className="flex h-full bg-paper text-ink">
      <aside
        onMouseEnter={() => setNavExpanded(true)}
        onMouseLeave={() => setNavExpanded(false)}
        className={`flex flex-col border-r border-rule bg-sheet transition-all duration-150 shrink-0 ${
          navExpanded ? "w-56" : "w-14"
        }`}
        aria-label="主导航"
      >
        <div className="h-12 flex items-center px-3.5 border-b border-rule gap-2.5 overflow-hidden">
          <div className="w-7 h-7 rounded-[6px] bg-accent text-white flex items-center justify-center font-serif font-semibold text-sm shrink-0">
            P
          </div>
          {navExpanded && (
            <span className="font-semibold text-[15px] tracking-tight whitespace-nowrap">
              {zhCN.brand}
            </span>
          )}
        </div>

        <nav className="flex-1 py-2 overflow-y-auto overflow-x-hidden">
          <div className="space-y-0.5 px-2">
            {navItems.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-2.5 py-2 rounded-[6px] text-sm transition-colors ${
                    isActive
                      ? "bg-[#e9f1ee] text-accent font-medium"
                      : "text-ink-2 hover:bg-paper hover:text-ink"
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} />
                {navExpanded && <span className="whitespace-nowrap">{label}</span>}
              </NavLink>
            ))}
          </div>

          <div className="mt-4 pt-3 border-t border-rule px-2">
            <div className="flex items-center justify-between px-2.5 mb-1">
              <div className="flex items-center gap-3 text-xs text-ink-2">
                <FolderKanban className="w-4 h-4 shrink-0" strokeWidth={1.75} />
                {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.collections}</span>}
              </div>
              {navExpanded && (
                <button
                  type="button"
                  onClick={() => setCreatingCol((v) => !v)}
                  className="p-0.5 text-ink-2 hover:text-ink rounded"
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
                className="px-2 py-1.5"
              >
                <input
                  autoFocus
                  value={newColName}
                  onChange={(e) => setNewColName(e.target.value)}
                  placeholder="输入课题名称后回车"
                  className="w-full px-2 py-1 text-xs border border-rule rounded-[6px] bg-paper"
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
                      `flex items-center justify-between px-2.5 py-1.5 rounded-[6px] text-xs transition-colors ${
                        isActive
                          ? "bg-[#e9f1ee] text-accent font-medium"
                          : "text-ink-2 hover:bg-paper hover:text-ink"
                      }`
                    }
                  >
                    <span className="truncate">{c.name}</span>
                    <span className="text-[11px] text-ink-2 ml-2">{c.paper_count}</span>
                  </NavLink>
                ))}
              </div>
            )}
          </div>
        </nav>

        <div className="border-t border-rule p-2 space-y-0.5">
          {user?.role === "admin" && (
            <NavLink
              to="/admin/evals"
              className={({ isActive }) =>
                `flex items-center gap-3 px-2.5 py-2 rounded-[6px] text-sm ${
                  isActive
                    ? "bg-[#e9f1ee] text-accent font-medium"
                    : "text-ink-2 hover:bg-paper hover:text-ink"
                }`
              }
            >
              <BarChart3 className="w-4 h-4 shrink-0" strokeWidth={1.75} />
              {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.evals}</span>}
            </NavLink>
          )}
          <NavLink
            to="/settings"
            className={({ isActive }) =>
              `flex items-center gap-3 px-2.5 py-2 rounded-[6px] text-sm ${
                isActive
                  ? "bg-[#e9f1ee] text-accent font-medium"
                  : "text-ink-2 hover:bg-paper hover:text-ink"
              }`
            }
          >
            <Settings className="w-4 h-4 shrink-0" strokeWidth={1.75} />
            {navExpanded && <span className="whitespace-nowrap">{zhCN.nav.settings}</span>}
          </NavLink>
          <button
            type="button"
            onClick={handleLogout}
            className="w-full flex items-center gap-3 px-2.5 py-2 rounded-[6px] text-sm text-ink-2 hover:bg-paper hover:text-ink"
          >
            <LogOut className="w-4 h-4 shrink-0" strokeWidth={1.75} />
            {navExpanded && (
              <span className="whitespace-nowrap">
                {zhCN.nav.logout}（{user?.display_name}）
              </span>
            )}
          </button>
        </div>
      </aside>

      <main className="flex-1 min-w-0 h-full overflow-y-auto">
        <Outlet />
      </main>
    </div>
  );
}
