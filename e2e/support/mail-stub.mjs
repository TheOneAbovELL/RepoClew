// A mail server for the tests: takes every message and keeps it in a file. Nothing leaves this machine.
import { createServer } from "node:net";
import { appendFileSync, mkdirSync } from "node:fs";
import path from "node:path";

const [port, dir] = [Number(process.argv[2]), process.argv[3]];
createServer((s) => {
  let data = null, rest = "";
  const say = (t) => s.write(t + "\r\n");
  say("220 stand-in");
  s.on("error", () => {});
  s.on("data", (b) => {
    rest += b.toString("utf8");
    for (let i; (i = rest.indexOf("\r\n")) >= 0; rest = rest.slice(i + 2)) {
      const line = rest.slice(0, i);
      if (data !== null) {
        if (line === ".") { mkdirSync(dir, { recursive: true }); appendFileSync(path.join(dir, "mail.jsonl"), JSON.stringify(data) + "\n"); data = null; say("250 ok"); } else data += line + "\n";
      } else if (/^DATA/i.test(line)) { data = ""; say("354 go on"); } else if (/^QUIT/i.test(line)) { say("221 bye"); s.end(); } else say("250 ok");
    }
  });
}).listen(port, "127.0.0.1", () => console.log("mail stand-in ready"));
