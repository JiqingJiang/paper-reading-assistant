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
export type ChatSessionPublic = components["schemas"]["ChatSessionPublic"];
export type ChatMessagePublic = components["schemas"]["ChatMessagePublic"];
export type PaperCardPublic = components["schemas"]["PaperCardPublic"];
export type CompareTablePublic = components["schemas"]["CompareTablePublic"];
export type ReviewDraftPublic = components["schemas"]["ReviewDraftPublic"];
export type NotePublic = components["schemas"]["NotePublic"];

export interface CitationSpan {
  page: number;
  bbox: { x0: number; y0: number; x1: number; y1: number };
}

export interface CitationItem {
  id: number;
  chunk_id: string;
  paper_id: string;
  paper_short: string;
  section_path?: string[];
  page_start?: number;
  snippet: string;
  highlights?: CitationSpan[];
  match_level?: "exact" | "fuzzy" | "block";
}

export interface AnswerSentenceItem {
  idx: number;
  text: string;
  citation_ids: number[];
  is_factual: boolean;
}

export interface SentenceVerdictItem {
  sentence_idx: number;
  label: "supported" | "partial" | "unsupported" | "uncited" | "unverified" | "not_required";
  quotes: Array<Record<string, unknown>>;
  reason?: string | null;
}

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
  listChatSessions: () => apiRequest<ChatSessionPublic[]>("/chat/sessions"),
  createChatSession: (payload: {
    title?: string;
    scope_type: "paper" | "collection" | "custom" | "library";
    scope_ids: string[];
    settings?: Record<string, unknown>;
  }) =>
    apiRequest<ChatSessionPublic>("/chat/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listChatMessages: (sessionId: string) =>
    apiRequest<ChatMessagePublic[]>(`/chat/sessions/${sessionId}/messages`),
  submitFeedback: (
    messageId: string,
    rating: "up" | "down" | "citation_error",
    comment = ""
  ) =>
    apiRequest(`/chat/messages/${messageId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ rating, comment, added_to_eval: rating === "citation_error" }),
    }),
  getPaperCard: (paperId: string) => apiRequest<PaperCardPublic>(`/papers/${paperId}/card`),
  regeneratePaperCard: (paperId: string) =>
    apiRequest<PaperCardPublic>(`/papers/${paperId}/card/regenerate`, { method: "POST" }),
  importPaper: (payload: { arxiv_id?: string; doi?: string }) =>
    apiRequest<PaperSummary>("/papers/import", { method: "POST", body: JSON.stringify(payload) }),
  listCompares: () => apiRequest<CompareTablePublic[]>("/compare"),
  createCompare: (payload: { title: string; paper_ids: string[]; dimensions?: string[] }) =>
    apiRequest<CompareTablePublic>("/compare", { method: "POST", body: JSON.stringify(payload) }),
  updateCompareCell: (compareId: string, payload: { paper_id: string; dimension: string; value: string }) =>
    apiRequest<CompareTablePublic>(`/compare/${compareId}/cells`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  regenerateCompareCell: (compareId: string, payload: { paper_id: string; dimension: string }) =>
    apiRequest<CompareTablePublic>(`/compare/${compareId}/cells/regenerate`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listReviews: () => apiRequest<ReviewDraftPublic[]>("/reviews"),
  createReview: (payload: { topic: string; paper_ids?: string[]; collection_id?: string; citation_style?: "gbt7714" | "apa" }) =>
    apiRequest<ReviewDraftPublic>("/reviews", { method: "POST", body: JSON.stringify(payload) }),
  updateReviewOutline: (reviewId: string, outline: Array<Record<string, unknown>>, citationStyle?: "gbt7714" | "apa") =>
    apiRequest<ReviewDraftPublic>(`/reviews/${reviewId}/outline`, {
      method: "PUT",
      body: JSON.stringify({ outline, citation_style: citationStyle }),
    }),
  generateReviewDraft: (reviewId: string) =>
    apiRequest<ReviewDraftPublic>(`/reviews/${reviewId}/draft`, { method: "POST" }),
  listNotes: (params?: { paper_id?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.paper_id) qs.set("paper_id", params.paper_id);
    if (params?.q) qs.set("q", params.q);
    return apiRequest<NotePublic[]>(`/notes${qs.toString() ? `?${qs.toString()}` : ""}`);
  },
  createNote: (payload: { paper_id?: string; source_type?: string; content_md: string; tags?: string[] }) =>
    apiRequest<NotePublic>("/notes", { method: "POST", body: JSON.stringify(payload) }),
  deleteNote: (noteId: string) => apiRequest<void>(`/notes/${noteId}`, { method: "DELETE" }),
  downloadAuthedFile: async (path: string, filename: string) => {
    const token = useAuthStore.getState().accessToken;
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(`/api${path}`, { headers, credentials: "include" });
    if (!res.ok) throw new Error("导出失败");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  },
  streamChatMessage: async (
    sessionId: string,
    payload: {
      content: string;
      mode?: "auto" | "fast" | "agentic";
      strict?: boolean;
      allow_general_knowledge?: boolean;
    },
    onEvent: (event: string, data: Record<string, unknown>) => void
  ): Promise<void> => {
    const token = useAuthStore.getState().accessToken;
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (token) headers.Authorization = `Bearer ${token}`;

    const res = await fetch(`/api/chat/sessions/${sessionId}/messages`, {
      method: "POST",
      headers,
      credentials: "include",
      body: JSON.stringify(payload),
    });
    if (!res.ok || !res.body) {
      throw await parseError(res);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let currentEvent = "message";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (line.startsWith("event:")) {
          currentEvent = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          try {
            const parsed = JSON.parse(line.slice(5).trim());
            onEvent(currentEvent, parsed);
          } catch {
            // ignore malformed sse json
          }
        }
      }
    }
  },
};
