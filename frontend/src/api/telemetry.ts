/**
 * Zero-friction implicit behavioral telemetry client.
 *
 * Batches privacy-safe structural events (no raw paper text or PII) and flushes
 * silently in the background. Any network or auth failure is swallowed so the
 * reading UI is never interrupted.
 */

import { useAuthStore } from "@/stores/authStore";

export type TelemetryEventType =
  | "citation_click"
  | "citation_flag_error"
  | "answer_copy"
  | "answer_save_note"
  | "answer_regenerate"
  | "refusal_override"
  | "trace_expanded"
  | "onboarding_sample_loaded"
  | "onboarding_first_citation_jump";

export interface TelemetryEventPayload {
  event_type: TelemetryEventType;
  paper_id?: string | null;
  session_id?: string | null;
  message_id?: string | null;
  citation_id?: number | null;
  meta?: Record<string, string | number | boolean | null | undefined>;
}

const FLUSH_INTERVAL_MS = 4000;
const MAX_BATCH_SIZE = 5;

let queue: TelemetryEventPayload[] = [];
let flushTimer: number | null = null;
let listenersBound = false;

function scheduleFlush(): void {
  if (flushTimer !== null || typeof window === "undefined") return;
  flushTimer = window.setTimeout(() => {
    flushTimer = null;
    void flushTelemetry();
  }, FLUSH_INTERVAL_MS);
}

export async function flushTelemetry(): Promise<void> {
  if (queue.length === 0) return;
  const token = useAuthStore.getState().accessToken;
  if (!token) {
    queue = [];
    return;
  }
  const batch = queue.splice(0, 50);
  try {
    await fetch("/api/telemetry/events", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      credentials: "include",
      keepalive: true,
      body: JSON.stringify({ events: batch }),
    });
  } catch {
    // Strictly silent: telemetry must never disrupt user workflows
  }
}

function bindLifecycleListeners(): void {
  if (listenersBound || typeof window === "undefined") return;
  listenersBound = true;
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") {
      void flushTelemetry();
    }
  });
  window.addEventListener("pagehide", () => {
    void flushTelemetry();
  });
}

export function trackEvent(event: TelemetryEventPayload): void {
  try {
    bindLifecycleListeners();
    queue.push(event);
    if (queue.length >= MAX_BATCH_SIZE) {
      if (flushTimer !== null) {
        window.clearTimeout(flushTimer);
        flushTimer = null;
      }
      void flushTelemetry();
    } else {
      scheduleFlush();
    }
  } catch {
    // Never throw from telemetry
  }
}
