import { create } from "zustand";
import type { components } from "@/api/schema";

export type UserPublic = components["schemas"]["UserPublic"];

interface AuthState {
  accessToken: string | null;
  user: UserPublic | null;
  initialized: boolean;
  setSession: (token: string, user: UserPublic) => void;
  clearSession: () => void;
  setInitialized: (v: boolean) => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  accessToken: null,
  user: null,
  initialized: false,
  setSession: (accessToken, user) => set({ accessToken, user, initialized: true }),
  clearSession: () => set({ accessToken: null, user: null, initialized: true }),
  setInitialized: (initialized) => set({ initialized }),
}));
