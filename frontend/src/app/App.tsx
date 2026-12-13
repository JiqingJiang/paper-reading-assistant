import { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { AppShell } from "@/app/AppShell";
import { LoginPage } from "@/pages/LoginPage";
import { LibraryPage } from "@/pages/LibraryPage";
import { CollectionPage } from "@/pages/CollectionPage";
import { ReaderPage } from "@/pages/ReaderPage";
import { ChatPage } from "@/pages/ChatPage";
import { ComparePage } from "@/pages/ComparePage";
import { ReviewPage } from "@/pages/ReviewPage";
import { NotesPage } from "@/pages/NotesPage";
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
            <Route path="/papers/:id" element={<ReaderPage />} />
            <Route path="/chat" element={<ChatPage />} />
            <Route path="/compare" element={<ComparePage />} />
            <Route path="/reviews" element={<ReviewPage />} />
            <Route path="/notes" element={<NotesPage />} />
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
