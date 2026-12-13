import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { AppShell } from "@/app/AppShell";
import { LoginPage } from "@/pages/LoginPage";
import { LibraryPage } from "@/pages/LibraryPage";
import { CollectionPage } from "@/pages/CollectionPage";
import { PlaceholderPage } from "@/pages/PlaceholderPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 1,
    },
  },
});

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, initialized } = useAuthStore();
  if (!initialized) {
    return (
      <div className="h-full flex items-center justify-center text-sm text-ink-2">
        正在恢复会话…
      </div>
    );
  }
  if (!user) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

export function App() {
  const initialized = useAuthStore((s) => s.initialized);
  const setInitialized = useAuthStore((s) => s.setInitialized);

  useEffect(() => {
    if (!initialized) {
      api.refresh().finally(() => setInitialized(true));
    }
  }, [initialized, setInitialized]);

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            element={
              <RequireAuth>
                <AppShell />
              </RequireAuth>
            }
          >
            <Route path="/" element={<Navigate to="/library" replace />} />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/collections/:id" element={<CollectionPage />} />
            <Route
              path="/papers/:id"
              element={
                <PlaceholderPage
                  title="论文阅读器"
                  description="将在 M2 落地 PDF 渲染、版面框叠加与结构化解析面板。"
                />
              }
            />
            <Route
              path="/chat"
              element={
                <PlaceholderPage
                  title="跨篇对话"
                  description="将在 M3/M4 落地带引用流式问答与深度研究时间线。"
                />
              }
            />
            <Route
              path="/compare"
              element={
                <PlaceholderPage
                  title="多篇对比表"
                  description="将在 M4 落地按维度逐格提取与导出。"
                />
              }
            />
            <Route
              path="/reviews"
              element={
                <PlaceholderPage
                  title="综述草稿"
                  description="将在 M4 落地提纲确认与参考文献格式化导出。"
                />
              }
            />
            <Route
              path="/notes"
              element={
                <PlaceholderPage
                  title="研究笔记"
                  description="将在 M4 落地引用溯源笔记与 Markdown 导出。"
                />
              }
            />
            <Route
              path="/admin/evals"
              element={
                <PlaceholderPage
                  title="评测台"
                  description="将在 M5 落地五层指标对比与消融实验面板。"
                />
              }
            />
            <Route
              path="/settings"
              element={
                <PlaceholderPage
                  title="系统设置"
                  description="将在 M5 落地模型配置、邀请码管理与用量统计。"
                />
              }
            />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
