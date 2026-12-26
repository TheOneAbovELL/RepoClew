import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, onSignedOut, upload } from "./api";
import { afterFailure, isFinal } from "./failure";
import { ask, broken, newChat, openChat, useChat } from "./workspace";

const gone = new ApiError("Not found", 404), out = new ApiError("Sign in first", 401);
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
afterEach(() => { vi.unstubAllGlobals(); onSignedOut(() => {}); newChat(); });

describe("what a failed query leads to", () => {
  it("asks for the repository when something of it is missing, and forgets it when that is missing too", () => {
    expect(afterFailure(gone, ["repo", "r1", "tree"], false)).toBe("ask for the repository");
    expect(afterFailure(gone, ["status", "r1"], true)).toBe("ask for the repository");
    expect(afterFailure(gone, ["repo", "r1", "info"], true)).toBe("forget the repository");
  });
  it("ends there, and leaves other failures alone", () => {
    expect(afterFailure(gone, ["repo", "r1", "info"], false)).toBeNull();
    expect(afterFailure(gone, ["projects"], true)).toBeNull();
    expect(afterFailure(new ApiError("Busy", 503), ["repo", "r1", "tree"], true)).toBeNull();
    expect([gone, out, new ApiError("Busy", 503), new Error("x")].map(isFinal)).toEqual([true, true, false, false]);
  });
});

describe("requests that go wrong", () => {
  it("reports an ended session, whichever request finds out", async () => {
    const told = vi.fn();
    onSignedOut(told);
    vi.stubGlobal("fetch", async () => json(401, { detail: "Sign in first" }));
    await expect(api.post("/projects", {})).rejects.toMatchObject({ status: 401 });
    expect(told).toHaveBeenCalledTimes(1);
  });
  it("explains an answer that is cut off", async () => {
    vi.stubGlobal("fetch", async () => new Response('{"a":', { status: 200 }));
    await expect(api.get("/projects")).rejects.toThrow("The answer did not arrive in full. Try again.");
  });
  it("does not start an upload that was stopped before", async () => {
    const stop = new AbortController();
    stop.abort();
    await expect(upload("/x", new FormData(), () => {}, stop.signal)).rejects.toMatchObject({ name: "AbortError" });
  });
  it("ends an upload whose answer cannot be read", async () => {
    vi.stubGlobal("XMLHttpRequest", class { upload = {}; status = 200; responseText = "<html>"; onload = () => {}; open() {} setRequestHeader() {} send() { this.onload(); } });
    await expect(upload("/x", new FormData(), () => {})).rejects.toBeInstanceOf(ApiError);
  });
});

describe("the assistant when the connection breaks", () => {
  it("says so in plain words, keeps what arrived and can be asked again", async () => {
    const start = new TextEncoder().encode('data: {"type":"text","text":"It loads"}\n\n');
    let n = 0;
    vi.stubGlobal("fetch", async () => new Response(new ReadableStream({ pull(c) { if (n++) c.error(new TypeError("network error")); else c.enqueue(start); } })));
    await ask("What is this?", null);
    expect(useChat.getState().live).toBeNull();
    expect(useChat.getState().messages.at(-1)).toMatchObject({ content: "It loads", notice: broken(new TypeError(), true) });
    expect(broken(new TypeError("Failed to fetch"), false)).toContain("could not be reached");
  });
  it("does not let a slow conversation replace a new one", async () => {
    let answer = (_: Response) => {};
    vi.stubGlobal("fetch", () => new Promise<Response>((r) => { answer = r; }));
    const opened = openChat("old");
    newChat();
    answer(json(200, { id: "old", messages: [{ id: 1, role: "user", content: "Old", citations: [], engine: "" }] }));
    await opened;
    expect(useChat.getState()).toMatchObject({ id: "", messages: [] });
  });
});
