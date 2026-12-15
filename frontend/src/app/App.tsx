import { Suspense, lazy, useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useAuthStore } from "@/stores/authStore";
import { AppShell } from "@/app/AppShell";
import { LoginPage } from "@/pages/LoginPage";

const LibraryPage = lazy(() =>
  import("@/pages/LibraryPage").then((m) => ({ default: m.LibraryPage }))
);
const CollectionPage = lazy(() =>
  import("@/pages/CollectionPage").then((m) => ({ default: m.CollectionPage }))
);
const ReaderPage = lazy(() =>
  import("@/pages/ReaderPage").then((m) => ({ default: m.ReaderPage }))
);
const ChatPage = lazy(() =>
  import("@/pages/ChatPage").then((m) => ({ default: m.ChatPage }))
);
const MethodologiesPage = lazy(() =>
  import("@/pages/MethodologiesPage").then((m) => ({ default: m.MethodologiesPage }))
);
const NotesPage = lazy(() =>
  import("@/pages/NotesPage").then((m) => ({ default: m.NotesPage }))
);
const EvalsPage = lazy(() =>
  import("@/pages/EvalsPage").then((m) => ({ default: m.EvalsPage }))
);
const SettingsPage = lazy(() =>
  import("@/pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 1,
    },
  },
});

function PageLoadingFallback() {
  return (
    <div className="h-full flex items-center justify-center text-sm text-ink-2">
      正在加载页面…
    </div>
  );
}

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
        <Suspense fallback={<PageLoadingFallback />}>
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
              <Route path="/methodologies" element={<MethodologiesPage />} />
              <Route path="/notes" element={<NotesPage />} />
              <Route path="/admin/evals" element={<EvalsPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Route>
          </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
