"""Requests that go through helpers of the project's own. Expectations were written by hand from the source."""

import pytest

from repoclew.intel import linking
from repoclew.intel.languages import detect
from repoclew.intel.parsing import parse_source

SERVER = {"server/main.py": 'from fastapi import FastAPI\napp = FastAPI()\n\n\n@app.get("/api/orders")\ndef list_orders(): ...\n\n\n@app.post("/api/orders")\ndef make_order(): ...\n\n\n@app.get("/api/orders/{id}")\ndef one_order(id): ...\n\n\n@app.delete("/api/orders/{id}")\ndef drop_order(id): ...\n'}


def requests(files: dict[str, str]) -> set[tuple[str, str, str]]:
    """(function that asks, method and address, function that answers)"""
    parsed = {p: parse_source(detect(p, s.encode()).id, s.encode()) for p, s in (files | SERVER).items()}
    out = linking.link(parsed, {})
    name = lambda r: parsed[r[0]].symbols[r[1]].name if r else ""  # noqa: E731
    return {(name(e.src_symbol), e.label, name(e.dst_symbol)) for e in out.edges if e.kind == "requests"}


TS_CLIENT = """const BASE = import.meta.env.VITE_API ?? "";
async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${BASE}/api${path}`, options);
  return res.json();
}
export const getJson = <T,>(path: string) => request<T>(path);
export function send(method: string, path: string, body: unknown) {
  return request(path, { method, body: JSON.stringify(body) });
}
export const remove = (path: string) => request(path, { method: "DELETE" });
"""


def test_functions_around_fetch_across_files():
    got = requests({"web/http.ts": TS_CLIENT, "web/orders.ts": """import { getJson, send, remove } from "./http";
export const all = () => getJson("/orders");
export const one = (id: number) => getJson(`/orders/${id}`);
export const make = (o: object) => send("POST", "/orders", o);
export const drop = (id: number) => remove(`/orders/${id}`);
"""})
    assert got == {("all", "GET /api/orders", "list_orders"), ("one", "GET /api/orders/{id}", "one_order"), ("make", "POST /api/orders", "make_order"), ("drop", "DELETE /api/orders/{id}", "drop_order")}


def test_a_class_with_a_method_for_each_kind_of_request():
    got = requests({"web/client.ts": """export class Backend {
  constructor(private base: string) {}
  private async call(method: string, path: string, body?: unknown) {
    const url = `${this.base}${path}`;
    const r = await fetch(url, { method, body: JSON.stringify(body) });
    return r.json();
  }
  load(path: string) { return this.call("GET", path); }
  store(path: string, body: unknown) { return this.call("POST", path, body); }
}
""", "web/use.ts": """import { Backend } from "./client";
const backend = new Backend("");
export function show() { return backend.load("/api/orders"); }
export function buy() { return backend.store("/api/orders", {}); }
"""})
    assert got == {("show", "GET /api/orders", "list_orders"), ("buy", "POST /api/orders", "make_order")}


def test_a_shared_axios_client_with_a_base_address():
    got = requests({"web/api.js": 'import axios from "axios";\nexport const api = axios.create({ baseURL: "/api", timeout: 1000 });\n', "web/orders.js": 'import { api } from "./api";\nexport const all = () => api.get("/orders");\nexport const drop = (id) => api.delete(`/orders/${id}`);\n'})
    assert got == {("all", "GET /api/orders", "list_orders"), ("drop", "DELETE /api/orders/{id}", "drop_order")}


def test_python_clients():
    got = requests({"sdk/client.py": '''import httpx


class Shop:
    def __init__(self, base):
        self.base = base
        self.client = httpx.Client(base_url=base + "/api")

    def _request(self, method, path, **more):
        return self.client.request(method, path, **more).json()

    def orders(self):
        return self._request("GET", "/orders")

    def order(self, id):
        return self._request("GET", f"/orders/{id}")
''', "sdk/plain.py": '''import requests

HOST = "http://localhost:8000"


def _get(path):
    return requests.get(HOST + "/api" + path, timeout=3).json()


def everything():
    return _get("/orders")
'''})
    assert got == {("orders", "GET /api/orders", "list_orders"), ("order", "GET /api/orders/{id}", "one_order"), ("everything", "GET /api/orders", "list_orders")}


def test_go_and_java():
    got = requests({"cli/client.go": '''package cli

import "net/http"

type Client struct{ base string }

func (c *Client) do(method, path string) (*http.Response, error) {
	req, err := http.NewRequest(method, c.base+"/api"+path, nil)
	if err != nil {
		return nil, err
	}
	return http.DefaultClient.Do(req)
}

func (c *Client) Orders() (*http.Response, error) {
	return c.do("GET", "/orders")
}
''', "app/Shop.java": '''class Shop {
  private final RestTemplate rest = new RestTemplate();
  private final String base = "http://localhost:8000/api";
  private String load(String path) {
    return rest.getForObject(base + path, String.class);
  }
  String orders() { return load("/orders"); }
}
'''})
    assert got == {("Orders", "GET /api/orders", "list_orders"), ("orders", "GET /api/orders", "list_orders")}


@pytest.mark.parametrize("files", [
    {"web/a.ts": 'function load(path: string) { return cache[path]; }\nexport const all = () => load("/api/orders");\n'},  # never sends anything
    {"web/a.ts": 'export function load(path: string) { return fetch(`${path}`); }\n', "web/b.ts": 'function load(path: string) { return path; }\nexport const all = () => load("/api/orders");\n'},  # another function of the same name
    {"web/a.ts": 'export function load(name: string, path: string) { return fetch(`${path}`); }\nexport const all = () => load("/api/orders", x);\n'},  # not the address
])
def test_what_only_looks_like_a_request_is_none(files):
    assert requests(files) == set()
