"use strict";
// Talks to "repoclew mcp", a program on this computer that can only read. One line of JSON for each message, in both directions.
const { spawn } = require("node:child_process");

class Client {
  /** @param {string[]} command @param {string} account @param {string} repository */
  constructor(command, account, repository) {
    this.command = [...command, "mcp", "--account", account, "--repository", repository];
    this.waiting = new Map();
    this.next = 1;
    this.said = "";
    this.child = null;
    this.ready = null;
  }

  start() {
    if (this.ready) return this.ready;
    const [program, ...args] = this.command;
    const child = (this.child = spawn(program, args, { stdio: ["pipe", "pipe", "pipe"], windowsHide: true })); // never through a shell
    let rest = "";
    child.stdout.setEncoding("utf8").on("data", (part) => {
      rest += part;
      for (let i; (i = rest.indexOf("\n")) >= 0; rest = rest.slice(i + 1)) this.take(rest.slice(0, i));
    });
    child.stderr.setEncoding("utf8").on("data", (part) => { this.said = (this.said + part).slice(-2000); });
    child.on("error", (e) => this.end(e.code === "ENOENT" ? `“${program}” was not found. Set repoclew.command to the way you start RepoClew.` : e.message));
    child.on("exit", () => this.end(this.said.trim().split("\n").pop() || "RepoClew has stopped."));
    child.stdin.on("error", () => {}); // the exit says why
    this.ready = this.send("initialize", { protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "repoclew-vscode", version: "0.1.0" } });
    return this.ready;
  }

  take(line) {
    let message;
    try { message = JSON.parse(line); } catch { return; }
    const w = this.waiting.get(message.id);
    if (!w) return;
    this.waiting.delete(message.id);
    clearTimeout(w.timer);
    if (message.error) w.no(new Error(message.error.message)); else w.yes(message.result);
  }

  end(why) {
    for (const w of this.waiting.values()) { clearTimeout(w.timer); w.no(new Error(why)); }
    this.waiting.clear();
    this.child = this.ready = null;
  }

  send(method, params) {
    return new Promise((yes, no) => {
      const id = this.next++, timer = setTimeout(() => { this.waiting.delete(id); no(new Error("RepoClew did not answer within two minutes.")); }, 120_000);
      this.waiting.set(id, { yes, no, timer });
      this.child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
    });
  }

  /** The answer of one tool as text. */
  async call(name, given) {
    await this.start();
    const r = await this.send("tools/call", { name, arguments: given }), text = r.content.map((c) => c.text).join("\n");
    if (r.isError) throw new Error(text);
    return text;
  }

  stop() { this.child?.stdin.end(); this.child?.kill(); this.end("Closed."); }
}

module.exports = { Client };
