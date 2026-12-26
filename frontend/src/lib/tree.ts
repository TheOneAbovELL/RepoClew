import type { TreeFile } from "./types";

export interface Row { kind: "dir" | "file"; path: string; name: string; depth: number; open: boolean; file?: TreeFile; files: number }

interface Dir { name: string; path: string; dirs: Map<string, Dir>; files: TreeFile[]; count: number }

export interface FileTree { root: Dir }

export function buildTree(files: readonly TreeFile[]): FileTree {
  const root: Dir = { name: "", path: "", dirs: new Map(), files: [], count: 0 };
  for (const f of files) {
    const parts = f.path.split("/");
    let dir = root;
    dir.count += 1;
    for (const part of parts.slice(0, -1)) {
      let next = dir.dirs.get(part);
      if (!next) {
        next = { name: part, path: dir.path ? `${dir.path}/${part}` : part, dirs: new Map(), files: [], count: 0 };
        dir.dirs.set(part, next);
      }
      next.count += 1;
      dir = next;
    }
    dir.files.push(f);
  }
  return { root };
}

const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
export const baseName = (path: string): string => path.slice(path.lastIndexOf("/") + 1);
export const folderOf = (path: string): string => path.slice(0, Math.max(0, path.lastIndexOf("/")));

/** Visible rows, folders first. Folders that hold nothing but one folder are joined, as in `src/main/java`. */
export function visibleRows(tree: FileTree, open: ReadonlySet<string>): Row[] {
  const out: Row[] = [];
  const walk = (dir: Dir, depth: number) => {
    for (let d of [...dir.dirs.values()].sort((a, b) => collator.compare(a.name, b.name))) {
      let name = d.name;
      while (d.files.length === 0 && d.dirs.size === 1) {
        d = [...d.dirs.values()][0]!;
        name += `/${d.name}`;
      }
      const isOpen = open.has(d.path);
      out.push({ kind: "dir", path: d.path, name, depth, open: isOpen, files: d.count });
      if (isOpen) walk(d, depth + 1);
    }
    for (const f of [...dir.files].sort((a, b) => collator.compare(baseName(a.path), baseName(b.path)))) {
      out.push({ kind: "file", path: f.path, name: baseName(f.path), depth, open: false, file: f, files: 1 });
    }
  };
  walk(tree.root, 0);
  return out;
}

/** Every folder that has to be open for a file to be seen. */
export function ancestors(path: string): string[] {
  const parts = path.split("/").slice(0, -1);
  return parts.map((_, i) => parts.slice(0, i + 1).join("/"));
}

/** Files whose path has the typed words, or the typed letters in order. Better matches come first. */
export function filterFiles(files: readonly TreeFile[], query: string, limit = 400): TreeFile[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [...files];
  const scored: [number, TreeFile][] = [];
  for (const f of files) {
    const path = f.path.toLowerCase(), name = baseName(path);
    let score = 0;
    for (const w of words) {
      const s = name === w ? 100 : name.startsWith(w) ? 60 : name.includes(w) ? 40 : path.includes(w) ? 20 : inOrder(name, w) ? 5 : -1;
      if (s < 0) { score = -1; break; }
      score += s;
    }
    if (score >= 0) scored.push([score - path.length / 1000 + f.importance, f]);
  }
  return scored.sort((a, b) => b[0] - a[0]).slice(0, limit).map((x) => x[1]);
}

function inOrder(text: string, letters: string): boolean {
  let i = 0;
  for (const c of text) if (c === letters[i]) i += 1;
  return i === letters.length;
}
