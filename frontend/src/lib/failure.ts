import { ApiError, isMissing } from "./api";

export type Next = "ask for the repository" | "forget the repository" | null;

/** What a failed query says about more than itself. A repository that was deleted
 * in another tab shows up in whatever is asked next, and trying that again would never help. */
export function afterFailure(error: unknown, key: readonly unknown[], hadData: boolean): Next {
  if (!isMissing(error) || !key[1]) return null;
  if (key[0] === "repo" && key[2] === "info") return hadData ? "forget the repository" : null;
  return key[0] === "repo" || key[0] === "status" ? "ask for the repository" : null;
}
/** Asking again cannot change these answers. */
export const isFinal = (error: unknown): boolean => error instanceof ApiError && (error.status === 401 || error.status === 404);
