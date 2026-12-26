"use client";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Tooltip } from "radix-ui";
import { useEffect, useState, type ReactNode } from "react";
import { Toaster } from "@/components/ui/overlay";
import { ApiError, onSignedOut } from "@/lib/api";
import { afterFailure } from "@/lib/failure";
import { applyTheme, usePrefs } from "@/lib/hooks";

function makeClient(): QueryClient {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        const next = afterFailure(error, query.queryKey, query.state.data !== undefined), info = { queryKey: ["repo", query.queryKey[1], "info"], exact: true };
        if (next === "ask for the repository") void client.invalidateQueries(info, { cancelRefetch: false });
        else if (next === "forget the repository") void client.resetQueries(info);
      },
    }),
    // RepoWeave often runs on this computer or in the local network, so being offline says nothing about reaching it.
    defaultOptions: {
      queries: { networkMode: "always", refetchOnReconnect: true, refetchOnWindowFocus: false, retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500) },
      mutations: { networkMode: "always" },
    },
  });
  return client;
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(makeClient);
  const theme = usePrefs((s) => s.theme), load = usePrefs((s) => s.load);
  useEffect(load, [load]);
  useEffect(() => onSignedOut(() => void client.invalidateQueries({ queryKey: ["me"] }, { cancelRefetch: false })), [client]);
  useEffect(() => {
    if (theme !== "system") return;
    const m = matchMedia("(prefers-color-scheme: light)"), on = () => applyTheme("system");
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, [theme]);
  return (
    <QueryClientProvider client={client}>
      <Tooltip.Provider delayDuration={350}>{children}<Toaster /></Tooltip.Provider>
    </QueryClientProvider>
  );
}
