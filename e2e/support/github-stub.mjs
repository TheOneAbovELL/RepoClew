// Stands in for GitHub's API and, below /ai, for a model provider: one public repository. It answers the archive directly instead of redirecting,
// because the application only follows redirects to https.
import { createServer } from "node:http";
import { strToU8, zipSync } from "fflate";

const sha = "c0de".repeat(10);
const zip = zipSync({ "acme-tool-c0de/README.md": strToU8("# Tool\n\nCounts the words in a text file and prints the total.\n"), "acme-tool-c0de/tool.py": strToU8('def count_words(text):\n    """Return the number of words."""\n    return len(text.split())\n\n\nprint(count_words("a b"))\n') });

let refused = false;

createServer((req, res) => {
  const { pathname } = new URL(req.url, "http://stub");
  const json = (code, body) => res.writeHead(code, { "content-type": "application/json" }).end(JSON.stringify(body));
  if (pathname === "/ready") return json(200, {});
  if (pathname === "/repos/acme/tool") return json(200, { full_name: "acme/tool", default_branch: "main", private: false, size: 1, description: "Counts words" });
  if (/^\/repos\/acme\/tool\/commits\/(main|HEAD)$/.test(pathname)) return res.writeHead(200, { "content-type": "text/plain" }).end(sha);
  if (pathname === `/repos/acme/tool/zipball/${sha}`) return res.writeHead(200, { "content-type": "application/zip" }).end(Buffer.from(zip));
  const pull = { number: 7, title: "Count characters instead", user: { login: "octo" }, state: "open", base: { ref: "main", sha }, head: { ref: "characters" }, updated_at: "2026-12-01T00:00:00Z" };
  if (pathname === "/repos/acme/tool/pulls") return json(200, [pull]);
  if (pathname === "/repos/acme/tool/pulls/7") return req.headers.accept?.includes("diff") ? res.writeHead(200, { "content-type": "text/plain" }).end('diff --git a/tool.py b/tool.py\n--- a/tool.py\n+++ b/tool.py\n@@ -1,3 +1,3 @@\n-def count_words(text):\n+def count_words(text, separator):\n     """Return the number of words."""\n-    return len(text.split())\n+    return len(text.split(separator))\n') : json(200, pull);
  if (pathname.startsWith("/ai/v1/")) {
    if (pathname === "/ai/v1/refuse") { refused = !refused; return json(200, { refused }); }
    if (refused || req.headers.authorization !== "Bearer stand-in-key-0001") return json(401, {});
    if (pathname === "/ai/v1/models") return json(200, { data: [{ id: "stand-in-large" }, { id: "stand-in-small" }] });
    res.writeHead(200, { "content-type": "text/event-stream" });
    return res.end(`data: ${JSON.stringify({ choices: [{ delta: { content: "The stand-in worded this from the evidence [E1]." } }] })}\n\ndata: ${JSON.stringify({ choices: [], usage: { prompt_tokens: 900, completion_tokens: 40 } })}\n\ndata: [DONE]\n\n`);
  }
  return json(404, { message: "Not Found" });
}).listen(Number(process.argv[2]), "127.0.0.1");
