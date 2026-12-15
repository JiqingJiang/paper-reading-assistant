import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AppShell } from "@/app/AppShell";
import { useAuthStore } from "@/stores/authStore";

describe("AppShell user avatar menu", () => {
  beforeEach(() => {
    useAuthStore.setState({
      accessToken: "test-token",
      user: {
        id: "u1",
        email: "alice@lab.edu",
        display_name: "Alice",
        role: "user",
        is_active: true,
        created_at: "2026-12-15T00:00:00Z",
      },
    });
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => [],
      })
    );
  });

  it("opens account popover when clicking user avatar instead of logging out immediately", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={["/library"]}>
          <AppShell />
        </MemoryRouter>
      </QueryClientProvider>
    );

    const avatarTrigger = screen.getByRole("button", { name: "打开账户菜单" });
    fireEvent.click(avatarTrigger);

    // User stays logged in and sees the account menu
    expect(useAuthStore.getState().accessToken).toBe("test-token");
    expect(screen.getByRole("menu", { name: "账户菜单" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "模型与偏好设置" })).toBeInTheDocument();

    // Only clicking explicit logout clears session
    fireEvent.click(screen.getByRole("menuitem", { name: "退出登录" }));
    await waitFor(() => {
      expect(useAuthStore.getState().accessToken).toBeNull();
    });
  });
});
