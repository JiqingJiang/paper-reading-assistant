import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { LoginPage } from "@/pages/LoginPage";

describe("LoginPage", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        json: async () => ({ registration_mode: "open" }),
      })
    );
  });

  it("renders login form and toggles to register mode", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText("登录 PaperLens")).toBeInTheDocument();
    fireEvent.click(screen.getByText("还没有账号？注册"));
    expect(screen.getByText("创建研究账号")).toBeInTheDocument();
    expect(screen.getByLabelText("姓名 / 称呼")).toBeInTheDocument();
  });
});
