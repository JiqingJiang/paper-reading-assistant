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
export type NotePublic = components["schemas"]["NotePublic"];

export interface DemoSampleResponse {
  paper: PaperSummary;
  created: boolean;
  sample_questions: string[];
  highlight_hint: string;
}

export interface CitationSpan {
  page: number;
  bbox: { x0: number; y0: number; x1: number; y1: number };
}

export interface CitationItem {
  id: number;
  chunk_id: string;
  paper_id: string;
  paper_short: string;
  kind?: "text" | "abstract" | "table" | "figure" | "equation_context";
  asset_block_id?: string | null;
  table_md?: string | null;
  section_path?: string[];
  page_start?: number;
  snippet: string;
  highlights?: CitationSpan[];
  match_level?: "exact" | "fuzzy" | "block" | "none";
  locate_status?: "located" | "fallback_block" | "unlocated";
  verdict_label?: "supported" | "partial" | "unsupported" | "uncited" | "unverified" | "not_required";
  confidence?: number;
  aligned_quote?: string;
  failure_reason?: string | null;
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
  confidence?: number;
  verification_method?: "llm_judge" | "lexical_entailment" | "rule";
}

export interface MethodologyStep {
  title: string;
  question: string;
}

export interface MethodologyPublic {
  id: string;
  name: string;
  scope: "paper" | "multi" | "both";
  description: string;
  default_prompt: string;
  recommended_mode: "auto" | "fast" | "agentic";
  steps: MethodologyStep[];
  system_hint: string;
  is_builtin: boolean;
}

export interface LLMProviderPublic {
  id: string;
  name: string;
  provider_type: string;
  base_url: string;
  has_api_key: boolean;
  api_key_masked: string;
  models: string[];
  default_model: string;
  disable_thinking: boolean;
  is_default: boolean;
  is_system_env: boolean;
  created_at?: string | null;
  updated_at?: string | null;
}

export type ThinkingDepth = "off" | "low" | "medium" | "high";

export interface LLMProviderTestResponse {
  ok: boolean;
  message: string;
  latency_ms?: number | null;
}

export interface LLMProviderDiscoverModelsResponse {
  ok: boolean;
  models: string[];
  message: string;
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
      const controller = new AbortController();
      const timer = window.setTimeout(() => controller.abort(), 4500);
      try {
        const res = await fetch("/api/auth/refresh", {
          method: "POST",
          credentials: "include",
          signal: controller.signal,
        });
        if (!res.ok) {
          useAuthStore.getState().clearSession();
          return null;
        }
        const data: AuthTokenResponse = await res.json();
        useAuthStore.getState().setSession(data.access_token, data.user);
        return data.access_token;
      } catch {
        useAuthStore.getState().clearSession();
        return null;
      } finally {
        window.clearTimeout(timer);
      }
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
  loadDemoSample: () =>
    apiRequest<DemoSampleResponse>("/papers/demo-sample", { method: "POST" }),
  deletePaper: (paperId: string) => apiRequest<void>(`/papers/${paperId}`, { method: "DELETE" }),
  updatePaper: (
    paperId: string,
    payload: {
      title?: string | null;
      authors?: string[];
      year?: number | null;
      venue?: string | null;
      doi?: string | null;
      tags?: string[];
    }
  ) =>
    apiRequest<PaperSummary>(`/papers/${paperId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getPaper: (paperId: string) => apiRequest<PaperSummary>(`/papers/${paperId}`),
  getParsedDocument: (paperId: string) => apiRequest<ParsedDocument>(`/papers/${paperId}/parsed`),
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
  fetchBlockImageBlobUrl: async (paperId: string, blockId: string): Promise<string> => {
    const token = useAuthStore.getState().accessToken;
    const headers = new Headers();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const res = await fetch(
      `/api/papers/${paperId}/blocks/${encodeURIComponent(blockId)}/image`,
      {
        headers,
        credentials: "include",
      }
    );
    if (!res.ok) throw new Error("加载论文图表图像失败");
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
    scope_type: "paper" | "collection" | "custom" | "library" | "notes";
    scope_ids: string[];
    settings?: Record<string, unknown>;
  }) =>
    apiRequest<ChatSessionPublic>("/chat/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateChatSession: (
    sessionId: string,
    payload: {
      title?: string;
      scope_type?: "paper" | "collection" | "custom" | "library" | "notes";
      scope_ids?: string[];
      settings?: Record<string, unknown>;
    }
  ) =>
    apiRequest<ChatSessionPublic>(`/chat/sessions/${sessionId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  refreshSessionMemory: (sessionId: string) =>
    apiRequest<ChatSessionPublic>(`/chat/sessions/${sessionId}/memory/refresh`, {
      method: "POST",
    }),
  deleteChatSession: (sessionId: string) =>
    apiRequest<void>(`/chat/sessions/${sessionId}`, { method: "DELETE" }),
  listChatMessages: (sessionId: string) =>
    apiRequest<ChatMessagePublic[]>(`/chat/sessions/${sessionId}/messages`),
  submitFeedback: (
    messageId: string,
    rating: "up" | "down" | "citation_error",
    comment = "",
    opts?: { citationId?: number; errorCategory?: string }
  ) =>
    apiRequest(`/chat/messages/${messageId}/feedback`, {
      method: "POST",
      body: JSON.stringify({
        rating,
        comment,
        added_to_eval: rating === "citation_error",
        citation_id: opts?.citationId ?? null,
        error_category: opts?.errorCategory ?? null,
      }),
    }),
  getPaperCard: (paperId: string) => apiRequest<PaperCardPublic>(`/papers/${paperId}/card`),
  regeneratePaperCard: (paperId: string) =>
    apiRequest<PaperCardPublic>(`/papers/${paperId}/card/regenerate`, { method: "POST" }),
  listMethodologies: (scope: "all" | "paper" | "multi" = "all") =>
    apiRequest<MethodologyPublic[]>(`/methodologies?scope=${scope}`),
  createMethodology: (payload: {
    name: string;
    scope: "paper" | "multi" | "both";
    description?: string;
    default_prompt?: string;
    recommended_mode?: "auto" | "fast" | "agentic";
    steps: MethodologyStep[];
    system_hint?: string;
  }) =>
    apiRequest<MethodologyPublic>("/methodologies", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateMethodology: (
    id: string,
    payload: Partial<{
      name: string;
      scope: "paper" | "multi" | "both";
      description: string;
      default_prompt: string;
      recommended_mode: "auto" | "fast" | "agentic";
      steps: MethodologyStep[];
      system_hint: string;
    }>
  ) =>
    apiRequest<MethodologyPublic>(`/methodologies/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteMethodology: (id: string) =>
    apiRequest<void>(`/methodologies/${id}`, { method: "DELETE" }),
  restoreDefaultMethodologies: () =>
    apiRequest<MethodologyPublic[]>("/methodologies/restore-defaults", { method: "POST" }),
  listNotes: (params?: { paper_id?: string; collection_id?: string; q?: string }) => {
    const qs = new URLSearchParams();
    if (params?.paper_id) qs.set("paper_id", params.paper_id);
    if (params?.collection_id) qs.set("collection_id", params.collection_id);
    if (params?.q) qs.set("q", params.q);
    return apiRequest<NotePublic[]>(`/notes${qs.toString() ? `?${qs.toString()}` : ""}`);
  },
  createNote: (payload: {
    paper_id?: string | null;
    collection_id?: string | null;
    source_type?: "qa" | "highlight" | "manual";
    source_ref?: Record<string, unknown>;
    content_md: string;
    tags?: string[];
  }) =>
    apiRequest<NotePublic>("/notes", { method: "POST", body: JSON.stringify(payload) }),
  updateNote: (
    noteId: string,
    payload: {
      content_md?: string;
      tags?: string[];
      paper_id?: string | null;
      collection_id?: string | null;
      source_ref?: Record<string, unknown>;
    }
  ) =>
    apiRequest<NotePublic>(`/notes/${noteId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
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
  listLlmProviders: () => apiRequest<LLMProviderPublic[]>("/llm-providers"),
  createLlmProvider: (payload: {
    name: string;
    provider_type: string;
    base_url: string;
    api_key: string;
    models: string[];
    default_model?: string;
    disable_thinking?: boolean;
    is_default?: boolean;
  }) =>
    apiRequest<LLMProviderPublic>("/llm-providers", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateLlmProvider: (
    providerId: string,
    payload: Partial<{
      name: string;
      provider_type: string;
      base_url: string;
      api_key: string;
      models: string[];
      default_model: string;
      disable_thinking: boolean;
      is_default: boolean;
    }>
  ) =>
    apiRequest<LLMProviderPublic>(`/llm-providers/${encodeURIComponent(providerId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteLlmProvider: (providerId: string) =>
    apiRequest<void>(`/llm-providers/${encodeURIComponent(providerId)}`, {
      method: "DELETE",
    }),
  setDefaultLlmProvider: (providerId: string) =>
    apiRequest<LLMProviderPublic>(`/llm-providers/${encodeURIComponent(providerId)}/default`, {
      method: "POST",
    }),
  testLlmProvider: (providerId: string, model?: string) =>
    apiRequest<LLMProviderTestResponse>(`/llm-providers/${encodeURIComponent(providerId)}/test`, {
      method: "POST",
      body: JSON.stringify({ model: model || null }),
    }),
  discoverLlmModels: (payload: {
    provider_type: string;
    base_url: string;
    api_key?: string;
    provider_id?: string | null;
  }) =>
    apiRequest<LLMProviderDiscoverModelsResponse>("/llm-providers/discover-models", {
      method: "POST",
      body: JSON.stringify({
        provider_type: payload.provider_type,
        base_url: payload.base_url,
        api_key: payload.api_key ?? "",
        provider_id: payload.provider_id ?? null,
      }),
    }),
  streamChatMessage: async (
    sessionId: string,
    payload: {
      content: string;
      mode?: "auto" | "fast" | "agentic";
      reasoning_mode?: "grounded" | "exploratory";
      strict?: boolean;
      allow_general_knowledge?: boolean;
      methodology_id?: string;
      provider_id?: string;
      model?: string;
      thinking_depth?: ThinkingDepth;
      note_ids?: string[];
      note_draft_override?: string;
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
