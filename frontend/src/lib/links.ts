const q = (o: Record<string, string | number | undefined>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== "" && v !== 0) p.set(k, String(v));
  return p.toString();
};
/** Pages of a repository: repo, workspace, architecture, learn, docs. */
export const repoHref = (page: string, repo: string, more: Record<string, string | number | undefined> = {}): string => `/app/${page}/?${q({ repo, ...more })}`;
/** Opens a file in the workspace, with lines selected when they are given. */
export const codeHref = (repo: string, path: string, line?: number, end?: number): string => repoHref("workspace", repo, { path, line, end: end !== line ? end : undefined });
