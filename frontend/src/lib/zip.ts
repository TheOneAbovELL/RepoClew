import { say } from "@/lib/say";
import { zip, type AsyncZippable } from "fflate";

/** Reasons a file stays on the person's computer. The server applies its own, stricter copy of these rules. */
export type Reason = "dependencies" | "build" | "secret" | "binary" | "large" | "limit";
export const REASONS: Record<Reason, string> = {
  dependencies: say("zip.dependencies-and-version-control"),
  build: say("zip.build-output-and-lock-files"),
  secret: say("zip.files-that-usually-hold-secrets"),
  binary: say("zip.images-archives-and-other-binary-files"),
  large: say("zip.files-that-are-too-large"),
  limit: say("zip.beyond-the-file-limit"),
};

/** Unmistakable at any depth. The same names as SKIP_DIRS on the server. */
const DEPENDENCIES = new Set("node_modules .git .hg .svn __pycache__ .venv .tox .mypy_cache .pytest_cache .ruff_cache .gradle .idea .vs bower_components .terraform Pods .eggs site-packages .dart_tool __MACOSX".split(" "));
const BUILD = new Set(".next .nuxt .svelte-kit .turbo .cache .parcel-cache DerivedData".split(" "));
/** Output in one project and source in the next, so what is inside decides. In step with `output_folders` in backend/repoclew/services/archive.py, which decides again. */
const PROOF: Record<string, RegExp | null> = {
  bin: /^(Debug|Release|x64|x86|net\d|netcoreapp|netstandard)/i, obj: /^(Debug|Release|x64|x86|project\.assets\.json|.*\.nuget\.)/i,
  target: /^(debug|release|classes|test-classes|maven-|surefire-|CACHEDIR\.TAG|\.rustc_info)/i, coverage: /^(lcov|clover\.xml|coverage-final\.json|.*\.gcov$)/i,
  env: /^(pyvenv\.cfg|bin\/activate|Scripts\/activate|lib\/python|Lib\/site-packages)/i, venv: /^/, vendor: /^(modules\.txt|autoload\.php|composer\/|bundle\/|cache\/)/i, third_party: null,
  dist: null, build: /^(classes|libs|intermediates|generated|tmp|reports)\//i, out: /^(production|test)\//i,
};
const INSTALLED = new Set(["env", "venv", "vendor"]);
const OUTPUT = /\.(map|class|pyc|whl|o|obj|dll|pdb|exe|jar)$|\.min\.(js|css)$|\.bundle\.js$|[.-](?=[0-9a-zA-Z_-]*\d)[0-9a-zA-Z_-]{8,}\.(js|css)$|(^|\/)BUILD_ID$/i;
const DOTNET = /\.(cs|fs|vb|vcx)proj$/i;
const unsure = (name: string): boolean => Object.hasOwn(PROOF, name);

/** Folders that a build, a test run or an installer has filled, from the names of all files. */
export function outputFolders(names: Iterable<string>): Set<string> {
  const inside = new Map<string, string[]>(), dotnet = new Set<string>(), sources = new Set<string>(), out = new Set<string>();
  for (const n of names) {
    const parts = n.split("/"), at = parts.slice(0, -1).findIndex(unsure);
    if (DOTNET.test(parts.at(-1)!)) dotnet.add(parts.slice(0, -1).join("/"));
    if (at < 0) { sources.add(n.replace(/\.[^.]*$/, "")); continue; }
    const folder = parts.slice(0, at + 1).join("/"), list = inside.get(folder); // The outermost decides for everything below it.
    if (list) list.push(parts.slice(at + 1).join("/")); else inside.set(folder, [parts.slice(at + 1).join("/")]);
  }
  for (const [folder, files] of inside) {
    const cut = folder.lastIndexOf("/"), parent = folder.slice(0, Math.max(0, cut)), name = folder.slice(cut + 1), proof = PROOF[name];
    if (((name === "bin" || name === "obj") && dotnet.has(parent)) || (proof && files.some((f) => proof.test(f)))) out.add(folder);
    else if (name === "dist" || name === "build" || name === "out") {
      const code = files.filter((f) => /\.(js|css|mjs|cjs|d\.ts)$/.test(f)), base = parent && `${parent}/`;
      const again = code.reduce((sum, f) => sum + ["src", "lib"].filter((src) => sources.has(`${base}${src}/${f.replace(/(\.d\.ts|\.[^.]+)$/, "")}`)).length, 0);
      const made = files.filter((f) => OUTPUT.test(f)).length; // One bundled tool does not make a folder of scripts an output.
      if ((made > 0 && made * 8 >= files.length) || (code.length > 0 && again * 2 > code.length)) out.add(folder);
    }
  }
  return out;
}

const LOCKS = new Set("package-lock.json yarn.lock pnpm-lock.yaml poetry.lock uv.lock Cargo.lock composer.lock Gemfile.lock Pipfile.lock npm-shrinkwrap.json bun.lockb .DS_Store Thumbs.db".split(" "));
const SECRET = /^(\.env(\.(?!example$|sample$|template$).+)?|id_(rsa|dsa|ecdsa|ed25519)|.*\.(pem|key|p12|pfx|jks|keystore)|\.netrc|\.npmrc|credentials\.json)$/i;
const BINARY = /\.(png|jpe?g|gif|webp|avif|ico|bmp|tiff|pdf|zip|gz|tar|7z|rar|bz2|xz|jar|war|class|exe|dll|so|dylib|a|o|lib|pdb|wasm|woff2?|ttf|otf|eot|mp[34]|wav|ogg|webm|mov|avi|psd|sketch|fig|db|sqlite3?|py[co]|pkl|np[yz]|h5|onnx|pth?|parquet|bin|dat|docx|xlsx|pptx)$/i;

/** Why a file is left out, or null when it is sent. `path` includes the chosen folder's own name. */
export function leaveOut(path: string, size: number, maxBytes: number, filled: ReadonlySet<string> = new Set()): Reason | null {
  const parts = path.split("/");
  const name = parts.at(-1) ?? "";
  const inside = parts.slice(1, -1);
  if (inside.some((p) => DEPENDENCIES.has(p))) return "dependencies";
  if (inside.some((p) => BUILD.has(p))) return "build";
  const at = inside.findIndex(unsure);
  if (at >= 0 && filled.has(inside.slice(0, at + 1).join("/"))) return INSTALLED.has(inside[at]!) ? "dependencies" : "build";
  if (SECRET.test(name)) return "secret";
  if (LOCKS.has(name) || /\.min\.(js|css)$|\.map$/.test(name)) return "build";
  if (BINARY.test(name)) return "binary";
  return size > maxBytes ? "large" : null;
}

/** Used until the server has said what it accepts. The server checks its own limits in any case. */
export const LIMITS = { upload_mb: 200, files: 25_000, file_mb: 3, unpacked_mb: 800 };

export interface Picked { path: string; file: File }
export interface Plan { name: string; send: Picked[]; bytes: number; left: Partial<Record<Reason, { count: number; examples: string[] }>> }

export function plan(files: Picked[], limits: { files: number; file_mb: number }): Plan {
  const out: Plan = { name: files[0]?.path.split("/")[0] || "Folder", send: [], bytes: 0, left: {} };
  const filled = outputFolders(files.map((f) => f.path.slice(f.path.indexOf("/") + 1)));
  for (const f of files) {
    const why = leaveOut(f.path, f.file.size, limits.file_mb << 20, filled) ?? (out.send.length >= limits.files ? "limit" : null);
    if (why) {
      const l = (out.left[why] ??= { count: 0, examples: [] });
      l.count += 1;
      if (l.examples.length < 5) l.examples.push(f.path.split("/").slice(1).join("/"));
    } else {
      out.send.push(f);
      out.bytes += f.file.size;
    }
  }
  return out;
}

/** Lists a folder by names first, and never enters what is left out anyway. Files are only opened once it is known which folders a build has filled,
 * because a `target` or `vendor` folder can hold more than everything else together. */
export async function readDirectory(root: FileSystemDirectoryHandle, onCount?: (n: number) => void): Promise<{ files: Picked[]; skippedFolders: number }> {
  let found: { path: string; handle: FileSystemFileHandle }[] = [], skippedFolders = 0;
  // True as soon as a name proves that the folder at `from` was filled by a tool. The rest of it is not even listed then.
  const walk = async (dir: FileSystemDirectoryHandle, path: string, from: string, proof: RegExp | null): Promise<boolean> => {
    const folders: FileSystemDirectoryHandle[] = [], at = (name: string) => (path ? `${path}/${name}` : name);
    let dotnet = false;
    // The DOM types do not list the async iterator yet.
    for await (const h of (dir as FileSystemDirectoryHandle & { values(): AsyncIterable<FileSystemFileHandle | FileSystemDirectoryHandle> }).values()) {
      if (h.kind === "directory") { folders.push(h); continue; }
      if (proof?.test(at(h.name).slice(from.length + 1))) return true;
      dotnet ||= DOTNET.test(h.name);
      if (found.push({ path: at(h.name), handle: h }) % 200 === 0) onCount?.(found.length);
    }
    for (const h of folders) {
      if (DEPENDENCIES.has(h.name) || BUILD.has(h.name) || (dotnet && !from && (h.name === "bin" || h.name === "obj"))) { skippedFolders += 1; continue; }
      if (from || !unsure(h.name)) { if (await walk(h, at(h.name), from, proof)) return true; continue; }
      const before = found.length;
      if (await walk(h, at(h.name), at(h.name), PROOF[h.name]!)) { found = found.slice(0, before); skippedFolders += 1; }
    }
    return false;
  };
  await walk(root, "", "", null);
  const filled = outputFolders(found.map((f) => f.path)), files: Picked[] = [];
  skippedFolders += filled.size;
  for (const { path, handle } of found) {
    if ([...filled].some((d) => path.startsWith(`${d}/`))) continue;
    files.push({ path: `${root.name}/${path}`, file: await handle.getFile() });
    if (files.length % 200 === 0) onCount?.(files.length);
  }
  return { files, skippedFolders };
}

export async function pack(p: Plan, onProgress: (share: number) => void): Promise<Blob> {
  const entries: AsyncZippable = {};
  let n = 0;
  for (const { path, file } of p.send) {
    entries[path] = new Uint8Array(await file.arrayBuffer());
    if (++n % 50 === 0) onProgress(n / p.send.length);
  }
  return new Promise((resolve, reject) => {
    // Level 1 without workers: the page's content policy stays strict and small files gain little from more.
    zip(entries, { level: 1, consume: false }, (err, data) => (err ? reject(err) : resolve(new Blob([data as Uint8Array<ArrayBuffer>], { type: "application/zip" }))));
  });
}
