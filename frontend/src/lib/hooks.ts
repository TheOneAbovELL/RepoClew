"use client";
import { say } from "@/lib/say";
import { keepPreviousData, queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { create } from "zustand";
import { api, ApiError } from "./api";
import { isFinal } from "./failure";
import { THEME_KEY } from "./theme-script";
import type { AiProviders, Config, FileData, Level, Project, RepoFull, Status, Tree, User } from "./types";

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api.get<User>("/me"), staleTime: 60_000, retry: (n, e) => !(e instanceof ApiError && e.status === 401) && n < 1 });
export const useAiProviders = () => useQuery({ queryKey: ["ai-providers"], queryFn: () => api.get<AiProviders>("/ai/providers"), staleTime: 30_000 });
/** Whether AI can be used, and who would receive code: the first choice, and those that take over when it fails. */
export const useAi = () => { const d = useAiProviders().data, all = d?.receivers ?? []; return { ready: !!d, configured: all.length > 0, label: all[0] ?? "", all: all.length > 1 ? say("hooks.or-when-that-fails", all[0], all.slice(1).join(" or ")) : all[0] ?? "" }; };
export const useConfig = () => useQuery({ queryKey: ["config"], queryFn: () => api.get<Config>("/config"), staleTime: Infinity });
export const useProjects = () => useQuery({
  queryKey: ["projects"], queryFn: () => api.get<Project[]>("/projects"),
  refetchInterval: (q) => (q.state.data?.some((p) => p.repositories.some((r) => busy(r.job?.status))) ? 1500 : false),
});
/** What this person may do in the project of a repository. While that is not known, nothing is offered. */
export const useRole = (repo: string) => useProjects().data?.find((p) => p.repositories.some((r) => r.id === repo))?.role;
export const busy = (status?: string): boolean => status === "queued" || status === "running";

/** Everything read from an indexed version is final, so it is fetched once and dropped when a new version arrives.
 * An answer from a version that is still being analysed is not: it is asked for again every time. */
const keepFor = (data: unknown): number => ((data as { complete?: boolean } | undefined)?.complete === false ? 0 : Infinity);
const KEEP = 10 * 60_000;

export const useRepoId = (): string => useSearchParams().get("repo") ?? "";
export const useRepo = (id: string) => useQuery({ queryKey: ["repo", id, "info"], queryFn: ({ signal }) => api.get<RepoFull>(`/repositories/${id}`, undefined, signal), enabled: !!id, staleTime: 15_000 });
export const useTree = (id: string) => useQuery({ queryKey: ["repo", id, "tree"], queryFn: ({ signal }) => api.get<Tree>(`/repositories/${id}/tree`, undefined, signal), enabled: !!id, staleTime: (q) => keepFor(q.state.data), gcTime: KEEP });
export const fileQuery = (id: string, path: string) => queryOptions({ queryKey: ["repo", id, "file", path], queryFn: ({ signal }) => api.get<FileData>(`/repositories/${id}/file`, { path }, signal), staleTime: (q) => keepFor(q.state.data), gcTime: KEEP });
export const useFile = (id: string, path: string) => useQuery({ ...fileQuery(id, path), enabled: !!id && !!path });

/** Any read-only resource of a repository. */
export function useRepoData<T>(id: string, path: string, query?: Record<string, string | number>, opts: { enabled?: boolean; keep?: boolean } = {}) {
  return useQuery({
    queryKey: ["repo", id, path, query ?? {}], queryFn: ({ signal }) => api.get<T>(`/repositories/${id}/${path}`, query, signal),
    enabled: !!id && (opts.enabled ?? true), placeholderData: opts.keep ? keepPreviousData : undefined, staleTime: (q) => keepFor(q.state.data), gcTime: KEEP,
  });
}

/** Follows the import job and refreshes everything once a new version is ready. */
export function useStatus(id: string, active: boolean) {
  const client = useQueryClient();
  const q = useQuery({ queryKey: ["status", id], queryFn: () => api.get<Status>(`/repositories/${id}/status`), enabled: !!id && active, refetchInterval: (s) => (isFinal(s.state.error) ? false : s.state.error ? 3000 : busy(s.state.data?.job?.status) || !s.state.data ? 700 : false), staleTime: 0 });
  const state = q.data?.job?.status;
  useEffect(() => {
    if (active && state && !busy(state)) {
      void client.invalidateQueries({ queryKey: ["repo", id] });
      void client.invalidateQueries({ queryKey: ["projects"] });
    }
  }, [active, state, id, client]);
  return q;
}

export function useDebounced<T>(value: T, ms: number): T {
  const [v, set] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => set(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export function useMedia(query: string, server = false): boolean {
  return useSyncExternalStore(
    (cb) => { const m = matchMedia(query); m.addEventListener("change", cb); return () => m.removeEventListener("change", cb); },
    () => matchMedia(query).matches,
    () => server,
  );
}

export function useSignedOutRedirect(error: unknown) {
  const router = useRouter();
  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) router.replace(`/login/?next=${encodeURIComponent(location.pathname + location.search)}`);
  }, [error, router]);
}

// ---- preferences of this browser ----
export type Theme = "system" | "light" | "dark";
const LEVEL_KEY = "rc-level";
const store = {
  get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* Private mode: the choice lasts for this visit. */ } },
};
export const local = store;

export const usePrefs = create<{ theme: Theme; level: Level; setTheme: (t: Theme) => void; setLevel: (l: Level) => void; load: () => void }>((set) => ({
  theme: "dark", level: "beginner",
  setTheme: (theme) => { store.set(THEME_KEY, theme); applyTheme(theme); set({ theme }); },
  setLevel: (level) => { store.set(LEVEL_KEY, level); set({ level }); },
  load: () => {
    const level = store.get(LEVEL_KEY), theme = store.get(THEME_KEY);
    set({ ...(isLevel(level) ? { level } : {}), theme: theme === "light" || theme === "system" ? theme : "dark" });
  },
}));
export const isLevel = (v: unknown): v is Level => v === "beginner" || v === "learner" || v === "intermediate" || v === "advanced" || v === "deep";
export function applyTheme(t: Theme) {
  document.documentElement.dataset.theme = t === "system" ? (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark") : t;
}
export function useDark(): boolean {
  return useSyncExternalStore(
    (cb) => { const o = new MutationObserver(cb); o.observe(document.documentElement, { attributeFilter: ["data-theme"] }); return () => o.disconnect(); },
    () => document.documentElement.dataset.theme !== "light",
    () => true,
  );
}
