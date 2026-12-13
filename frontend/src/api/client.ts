import { useAuthStore } from "@/stores/authStore";
import type { components } from "@/api/schema";

export type PaperSummary = components["schemas"]["PaperSummary"];
export type CollectionPublic = components["schemas"]["CollectionPublic"];
export type AuthTokenResponse = components["schemas"]["AuthTokenResponse"];
export type AuthConfigPublic = components["schemas"]["AuthConfigPublic"];
export type PaperUploadBatchResponse = components["schemas"]["PaperUploadBatchResponse"];
export type PaginatedPapers = components["schemas"]["PaginatedResponse_PaperSummary_"];
export type ParsedDocument = components["schemas"]["ParsedDocument"];
export type ParsedBlock = components["schemas"]["Block"];
export type ParseQuality = components["schemas"]["ParseQuality"];

export class ApiClientError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown>;

  constructor(code: string, message: string, status: number, details: Record<string, unknown> = {}) {
    super(message);
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

async function parseError(res: Response): Promise<ApiClientError> {
  try {
    const body = await res.json();
    if (body?.error?.code) {
      return new ApiClientError(
        body.error.code,
        body.error.message || "请求失败",
        res.status,
        body.error.details || {}
      );
    }
  } catch {
    // ignore json parse error
  }
  return new ApiClientError("HTTP_ERROR", `请求失败（${res.status}）`, res.status);
}

let refreshPromise: Promise<string | null> | null = null;

async function refreshAccessToken(): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      const res = await fetch("/api/auth/refresh", {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        useAuthStore.getState().clearSession();
        return null;
      }
      const data: AuthTokenResponse = await res.json();
      useAuthStore.getState().setSession(data.access_token, data.user);
      return data.access_token;
    })().finally(() => {
      refreshPromise = null;
    });
  }
  return refreshPromise;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  retryOn401 = true
): Promise<T> {
  const token = useAuthStore.getState().accessToken;
  const headers = new Headers(options.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`/api${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && retryOn401 && !path.startsWith("/auth/")) {
    const nextToken = await refreshAccessToken();
    if (nextToken) {
      return apiRequest<T>(path, options, false);
    }
  }

  if (!res.ok) {
    throw await parseError(res);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  getAuthConfig: () => apiRequest<AuthConfigPublic>("/auth/config", {}, false),
  login: (email: string, password: string) =>
    apiRequest<AuthTokenResponse>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
      false
    ),
  register: (payload: {
    email: string;
    password: string;
    display_name: string;
    invite_code?: string;
  }) =>
    apiRequest<AuthTokenResponse>(
      "/auth/register",
      { method: "POST", body: JSON.stringify(payload) },
      false
    ),
  refresh: () => refreshAccessToken(),
  logout: () => apiRequest<void>("/auth/logout", { method: "POST" }),
  listPapers: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<PaginatedPapers>(`/papers${suffix}`);
  },
  uploadPapers: (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return apiRequest<PaperUploadBatchResponse>("/papers", { method: "POST", body: fd });
  },
  deletePaper: (paperId: string) => apiRequest<void>(`/papers/${paperId}`, { method: "DELETE" }),
  getPaper: (paperId: string) => apiRequest<PaperSummary>(`/papers/${paperId}`),
  getParsedDocument: (paperId: string) => apiRequest<ParsedDocument>(`/papers/${paperId}/parsed`),
  getPaperQuality: (paperId: string) => apiRequest<ParseQuality>(`/papers/${paperId}/quality`),
  fetchPageImageBlobUrl: async (paperId: string, pageIndex: number): Promise<string> => {
    const token = useAuthStore.getState().accessToken;
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(`/api/papers/${paperId}/pages/${pageIndex}/image`, {
      headers,
      credentials: "include",
    });
    if (!res.ok) throw new Error(`加载第 ${pageIndex + 1} 页图像失败`);
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },
  reparsePaper: (paperId: string, tier: "fast" | "standard" | "high" = "high") =>
    apiRequest(`/papers/${paperId}/reparse`, { method: "POST", body: JSON.stringify({ tier }) }),
  listCollections: () => apiRequest<CollectionPublic[]>("/collections"),
  getCollection: (id: string) => apiRequest<CollectionPublic>(`/collections/${id}`),
  createCollection: (name: string, description = "") =>
    apiRequest<CollectionPublic>("/collections", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  deleteCollection: (id: string) =>
    apiRequest<void>(`/collections/${id}`, { method: "DELETE" }),
  addPapersToCollection: (collectionId: string, paperIds: string[]) =>
    apiRequest(`/collections/${collectionId}/papers`, {
      method: "POST",
      body: JSON.stringify({ paper_ids: paperIds }),
    }),
  removePaperFromCollection: (collectionId: string, paperId: string) =>
    apiRequest<void>(`/collections/${collectionId}/papers/${paperId}`, { method: "DELETE" }),
};
