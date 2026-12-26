// Builds the export beside the one in use and swaps them at the end, so that a running server keeps its pages.
// A build that fails leaves `out` as it was.
// REPOCLEW_LANGUAGE=de builds the interface with src/messages/de.json. "xx" marks every text that comes from the catalogue, so that others stand out.
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, relative, sep } from "node:path";

const root = join(import.meta.dirname, ".."), out = join(root, "out"), fresh = join(root, "out.new"), old = join(root, "out.old");

/** Windows refuses to move or delete a folder while a file in it is open, usually for a moment. */
async function retry(what, run, tries = 20) {
  for (let i = 1; ; i++) {
    try { return run(); } catch (e) {
      if (i === tries || !["EPERM", "EBUSY", "EACCES", "ENOTEMPTY"].includes(e.code)) throw new Error(`Could not ${what}: ${e.message}`, { cause: e });
      await new Promise((r) => setTimeout(r, 250));
    }
  }
}
const remove = (dir) => retry(`delete ${dir}`, () => rmSync(dir, { recursive: true, force: true }));

// A build that was interrupted between the two renames left only the old copy.
if (!existsSync(out) && existsSync(old)) await retry("restore the previous export", () => renameSync(old, out));
await remove(old);
await remove(fresh);

const language = process.env.REPOCLEW_LANGUAGE ?? "en", messages = join(root, "src", "messages"), chosen = join(messages, "chosen.json");
if (!/^[a-z]{2}(-[A-Z]{2})?$/.test(language)) throw new Error("REPOCLEW_LANGUAGE is a code such as de or pt-BR");
const words = language === "en" ? {} : JSON.parse(readFileSync(join(messages, `${language === "xx" ? "en" : language}.json`), "utf8"));
writeFileSync(chosen, JSON.stringify(language === "xx" ? Object.fromEntries(Object.entries(words).map(([k, v]) => [k, `⟦${v}⟧`])) : words) + "\n");

const next = createRequire(import.meta.url).resolve("next/dist/bin/next");
const built = spawnSync(process.execPath, [next, "build"], { cwd: root, stdio: "inherit", env: { ...process.env, REPOCLEW_OUT: "out.new", NEXT_PUBLIC_LANGUAGE: language } });
writeFileSync(chosen, "{}\n");
if (built.status !== 0) { await remove(fresh); process.exit(built.status ?? 1); }
if (!existsSync(join(fresh, "index.html"))) throw new Error("The build finished without an export.");

// The export writes prefetch data to `__next.a/b/__PAGE__.txt`, while the client asks for `__next.a.b.__PAGE__.txt`.
// Without this copy every link logs a 404 and loses its prefetch. Harmless once Next.js writes the dotted name itself.
let copied = 0;
for (const entry of readdirSync(fresh, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !entry.name.endsWith(".txt")) continue;
  const parts = relative(fresh, join(entry.parentPath, entry.name)).split(sep), at = parts.findIndex((p) => p.startsWith("__next."));
  if (at < 0 || at === parts.length - 1) continue;
  const to = join(fresh, ...parts.slice(0, at), parts.slice(at).join("."));
  if (!existsSync(to)) { copyFileSync(join(fresh, ...parts), to); copied += 1; }
}
console.log(`Prefetch data: ${copied} files copied to the names the client asks for`);

if (existsSync(out)) await retry("move the previous export away", () => renameSync(out, old));
try {
  await retry("put the new export in place", () => renameSync(fresh, out));
} catch (e) {
  if (existsSync(old)) await retry("restore the previous export", () => renameSync(old, out));
  throw e;
}
// The new pages are in place, so a folder that cannot be deleted yet is only a leftover. The next build removes it.
await remove(old).catch((e) => console.warn(e.message));
console.log("The new export is in frontend/out. A running server uses it from the next page load.");
