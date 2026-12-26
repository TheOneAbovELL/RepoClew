"use client";
import { useEffect } from "react";
import { api } from "@/lib/api";
import type { LearnPlace } from "@/lib/types";

/** Remembers where a person is, so that they can go on later. Losing it is no reason to disturb them. */
export function usePlace(repo: string, place: LearnPlace | null) {
  const said = place?.title ? JSON.stringify(place) : "";
  useEffect(() => {
    if (!repo || !said) return;
    const t = setTimeout(() => void api.put(`/repositories/${repo}/learning/place`, JSON.parse(said)).catch(() => {}), 2500);
    return () => clearTimeout(t);
  }, [repo, said]);
}
