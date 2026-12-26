// Monaco is served from our own origin. The TypeScript service (6 MB) is left out: RepoWeave answers those questions itself.
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const from = join(root, "node_modules/monaco-editor");
const to = join(root, "public/monaco");
const { version } = JSON.parse(readFileSync(join(from, "package.json"), "utf8"));
const stamp = join(to, "version.txt");
if (!existsSync(stamp) || readFileSync(stamp, "utf8") !== version) {
  rmSync(to, { recursive: true, force: true });
  const skip = /tsWorker\.js$|nls\.messages\.[\w-]+\.js(\.map)?$|\.map$/;
  cpSync(join(from, "min/vs"), join(to, "vs"), { recursive: true, filter: (p) => !skip.test(p) });
  writeFileSync(stamp, version);
  console.log(`Copied Monaco ${version} to public/monaco`);
}
