"use strict";
// Against the real program, not a stand-in.
const assert = require("node:assert/strict");
const { after, before, test } = require("node:test");
const { Client } = require("../client");
const { prepare } = require("./setup");

let made, client;
before(() => { made = prepare(); client = new Client(made.command, made.account, "bookshop"); });
after(async () => { client.stop(); await new Promise((r) => setTimeout(r, 800)); made.remove(); });

test("explains a function with the lines that prove it", async () => {
  const place = await client.call("explain", { name: "place_order", level: "beginner" });
  assert.match(place, /^place_order: /);
  assert.match(place, /What it does/);
  assert.match(place, /backend\/app\/services\/checkout\.py:\d+/);
});

test("several questions at once each get their own answer", async () => {
  const [a, b] = await Promise.all([client.call("explain", { path: "backend/app/main.py" }), client.call("impact", { name: "place_order" })]);
  assert.match(a, /main\.py/);
  assert.match(b, /^risk: /);
});

test("a refusal is an error with words", async () => {
  await assert.rejects(client.call("explain", { name: "nothing_like_this" }), /No function or type/);
});

test("a wrong command and a wrong account say what is wrong", async () => {
  await assert.rejects(new Client(["no-such-program-here"], "a@example.com", "x").call("ask", { question: "hi" }), /was not found/);
  await assert.rejects(new Client(made.command, "stranger@example.com", "bookshop").call("ask", { question: "hi" }), /Not found for this account/);
});
