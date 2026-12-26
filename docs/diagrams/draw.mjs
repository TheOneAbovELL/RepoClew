// Draws diagrams as SVG from shapes that are placed by hand. No dependency: Node is enough.
// Colours are CSS variables, so that the page can switch between light and dark; build.mjs puts fixed ones into the files.

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const SIDES = { t: [0, -1], b: [0, 1], l: [-1, 0], r: [1, 0] };

export class Figure {
  constructor(id, width, height) {
    Object.assign(this, { id, width, height, zones: [], shapes: [], lines: [], texts: [], at: {} });
  }

  /** A border between processes, machines or parts: two brackets, as in the mark of RepoWeave. */
  zone(x, y, w, h, label, note = "", kind = "") {
    const arm = 14;
    this.zones.push(`<g class="zone ${kind}"><rect class="ground" x="${x}" y="${y}" width="${w}" height="${h}"/><path class="bracket" d="M${x + arm} ${y}H${x}V${y + h}H${x + arm}M${x + w - arm} ${y}H${x + w}V${y + h}H${x + w - arm}"/>`
      + (label ? `<text class="zt" x="${x + 20}" y="${y + 24}">${esc(label)}${note ? `<tspan class="zn" dx="8">${esc(note)}</tspan>` : ""}</text>` : "") + "</g>");
    this.at[label] = { x, y, w, h };
    return this;
  }

  /**
   * kind: step, end (start or end), ask (decision), store, part (its own diagram), many (several at once), out (outside RepoWeave), stop (refused or not found).
   * opts: hl (what the diagram is about), dash (only when switched on), left (align left), mono (lines in the code font).
   */
  box(id, x, y, w, h, title, lines = [], kind = "step", opts = {}) {
    this.at[id] = { x, y, w, h, ask: kind === "ask", more: kind === "many" ? 10 : 0 };
    const cls = `${kind}${opts.hl ? " hl" : ""}${opts.dash ? " dash" : ""}`, cx = x + w / 2, cy = y + h / 2;
    let s = "";
    if (kind === "ask") s = `<path class="s" d="M${cx} ${y}L${x + w} ${cy}L${cx} ${y + h}L${x} ${cy}Z"/>`;
    else if (kind === "store") s = `<path class="s" d="M${x} ${y + 9}a${w / 2} 9 0 0 1 ${w} 0V${y + h - 9}a${w / 2} 9 0 0 1 ${-w} 0Z"/><path class="s n" d="M${x} ${y + 9}a${w / 2} 9 0 0 0 ${w} 0"/>`;
    else {
      if (kind === "many") s = [10, 5].map((d) => `<rect class="s" x="${x + d}" y="${y + d}" width="${w}" height="${h}" rx="4"/>`).join("");
      s += `<rect class="s" x="${x}" y="${y}" width="${w}" height="${h}" rx="${kind === "end" ? Math.min(h / 2, 32) : 4}"/>`;
      if (kind === "part") s += `<path class="s n" d="M${x + 7} ${y}V${y + h}M${x + w - 7} ${y}V${y + h}"/>`;
    }
    const left = opts.left, tx = left ? x + 14 : cx, titles = title ? [].concat(title) : [], gap = 17, sub = opts.mono ? 15 : 16;
    let ty = (opts.top ? y + 21 : cy + (kind === "store" ? 7 : 0) - (titles.length * gap + lines.length * sub) / 2 + 13);
    const rows = [];
    for (const t of titles) { rows.push(`<text class="t" x="${tx}" y="${r(ty)}">${esc(t)}</text>`); ty += gap; }
    for (const t of lines) { if (t) rows.push(`<text class="${opts.mono ? "m" : "d"}" x="${tx}" y="${r(ty)}">${esc(t)}</text>`); ty += sub; }
    this.shapes.push(`<g class="box ${cls}${left ? " left" : ""}" data-id="${esc(id)}">${s}${rows.join("")}</g>`);
    return this;
  }

  /** A box with rows of two columns: a name and what belongs to it. */
  list(id, x, y, w, title, rows, opts = {}) {
    const step = opts.step ?? 22, h = opts.h ?? 40 + rows.length * step;
    this.at[id] = { x, y, w, h };
    const lines = rows.map(([a, b = ""], i) => {
      const ty = y + 50 + i * step;
      return `<text class="${opts.mono ? "m strong" : "d strong"}" x="${x + 14}" y="${ty}">${esc(a)}</text>${b ? `<text class="m right" x="${x + w - 12}" y="${ty}">${esc(b)}</text>` : ""}`;
    });
    this.shapes.push(`<g class="box step left${opts.hl ? " hl" : ""}" data-id="${esc(id)}"><rect class="s" x="${x}" y="${y}" width="${w}" height="${h}" rx="4"/><path class="rule" d="M${x} ${y + 32}H${x + w}"/><text class="t" x="${x + 14}" y="${y + 21}">${esc(title)}</text>${lines.join("")}</g>`);
    return this;
  }

  /** "name:side+offset" or [x, y]. */
  #port(p) {
    if (Array.isArray(p)) return { p, d: null };
    const [, id, side, off] = /^(.*):([tblr])([+-]\d+)?$/.exec(p) ?? [];
    const b = this.at[id];
    if (!b) throw new Error(`${this.id}: nothing is called ${p}`);
    const o = Number(off ?? 0), d = SIDES[side];
    const more = b.more ?? 0, in_ = b.ask ? Math.abs(o) * (d[0] ? b.w / b.h : b.h / b.w) : 0; // a diamond is narrower away from its corners
    return { d, p: d[0] ? [d[0] < 0 ? b.x + in_ : b.x + b.w + more - in_, b.y + b.h / 2 + o] : [b.x + b.w / 2 + o, d[1] < 0 ? b.y + in_ : b.y + b.h + more - in_] };
  }

  /** opts: label, dash, kind (hl or stop), via ([{x} or {y}, ...]), mid (where the middle part lies), at (place of the label), both, crow (one to many). */
  line(from, to, opts = {}) {
    const a = this.#port(from), b = this.#port(to), pts = [a.p.slice()], last = () => pts[pts.length - 1];
    for (const v of opts.via ?? []) pts.push("x" in v ? [v.x, last()[1]] : [last()[0], v.y]);
    const [x1, y1] = last(), [x2, y2] = b.p, flat = b.d ? b.d[0] !== 0 : x1 !== x2;
    if (x1 !== x2 && y1 !== y2 || opts.mid !== undefined && y1 !== y2 && flat) {
      const start = opts.via ? null : a.d;
      if (start && b.d && (start[0] !== 0) === flat) {
        if (flat) { const m = opts.mid ?? (x1 + x2) / 2; pts.push([m, y1], [m, y2]); } else { const m = opts.mid ?? (y1 + y2) / 2; pts.push([x1, m], [x2, m]); }
      } else pts.push(flat ? [x1, y2] : [x2, y1]);
    }
    pts.push(b.p);
    const clean = pts.filter((p, i) => !i || p[0] !== pts[i - 1][0] || p[1] !== pts[i - 1][1]);
    const kind = opts.kind ?? "", mark = opts.crow ? "crow" : kind === "stop" ? "arrow-stop" : "arrow";
    this.lines.push(`<path class="line ${kind}${opts.dash ? " dash" : ""}" d="${rounded(clean)}"${opts.plain ? "" : ` marker-end="url(#${this.id}-${mark})"`}${opts.both ? ` marker-start="url(#${this.id}-arrow)"` : ""} data-ends="${esc([from, to].map((p) => (Array.isArray(p) ? "" : p.replace(/:.*/, ""))).join("|"))}"/>`);
    if (opts.label) {
      let [x, y] = opts.at ?? middle(clean);
      const rows = [].concat(opts.label), anchor = opts.anchor ?? "middle";
      y -= (rows.length - 1) * 7.5;
      this.texts.push(...rows.map((t, i) => `<text class="lt ${kind}${opts.on ? " on" : ""}" text-anchor="${anchor}" x="${r(x)}" y="${r(y + 4 + i * 15)}">${esc(t)}</text>`));
    }
    return this;
  }

  text(x, y, t, cls = "d", anchor = "start") {
    this.texts.push(`<text class="${cls}" text-anchor="${anchor}" x="${x}" y="${y}">${esc(t)}</text>`);
    return this;
  }

  raw(s) { this.shapes.push(s); return this; }

  svg(label, style = "") {
    const id = this.id, head = (name, cls, d) => `<marker id="${id}-${name}" class="${cls}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="${d}"/></marker>`;
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${this.width} ${this.height}" width="${this.width}" height="${this.height}" class="diagram" role="img" aria-label="${esc(label)}">${style}<defs>${head("arrow", "head", "M0 0L10 5L0 10Z")}${head("arrow-stop", "head stop", "M0 0L10 5L0 10Z")}<marker id="${id}-crow" class="crow" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="12" markerHeight="12" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 6L12 0M0 6H12M0 6L12 12"/></marker></defs>\n${[...this.zones, ...this.lines, ...this.shapes, ...this.texts].join("\n")}\n</svg>`;
  }
}

const r = (n) => Math.round(n * 10) / 10;

function middle(pts) {
  let best = [0, pts[0], pts[0]];
  for (let i = 1; i < pts.length; i++) {
    const len = Math.abs(pts[i][0] - pts[i - 1][0]) + Math.abs(pts[i][1] - pts[i - 1][1]);
    if (len > best[0]) best = [len, pts[i - 1], pts[i]];
  }
  return [(best[1][0] + best[2][0]) / 2, (best[1][1] + best[2][1]) / 2];
}

function rounded(pts) {
  let d = `M${r(pts[0][0])} ${r(pts[0][1])}`;
  for (let i = 1; i < pts.length - 1; i++) {
    const [p, q, n] = [pts[i - 1], pts[i], pts[i + 1]], lens = [p, n].map((o) => Math.hypot(o[0] - q[0], o[1] - q[1])), k = Math.min(7, lens[0] / 2, lens[1] / 2);
    const to = (o, len) => [r(q[0] + ((o[0] - q[0]) / len) * k), r(q[1] + ((o[1] - q[1]) / len) * k)];
    d += `L${to(p, lens[0]).join(" ")}Q${r(q[0])} ${r(q[1])} ${to(n, lens[1]).join(" ")}`;
  }
  return d + `L${r(pts.at(-1)[0])} ${r(pts.at(-1)[1])}`;
}

/** Shared by the page and the files. */
export const STYLE = `
.diagram{font-family:"Hanken Grotesk","Segoe UI",system-ui,sans-serif;font-size:12.5px;fill:var(--text)}
.diagram text{stroke:none}
.diagram .ground{fill:var(--panel)}
.diagram .bracket{fill:none;stroke:var(--strong);stroke-width:2}
.diagram .zone.off .bracket{stroke-dasharray:5 4}
.diagram .zt{font-size:14px;font-weight:640}
.diagram .zn{font-size:12.5px;font-weight:400;fill:var(--muted)}
.diagram .s{fill:var(--raised);stroke:var(--strong);stroke-width:1.2}
.diagram .s.n{fill:none}
.diagram .box text{text-anchor:middle}
.diagram .box.left text{text-anchor:start}
.diagram .box.left text.right{text-anchor:end}
.diagram .t{font-size:13.5px;font-weight:620}
.diagram .d{font-size:12.5px;fill:var(--muted)}
.diagram .m{font-family:"JetBrains Mono",Consolas,ui-monospace,monospace;font-size:11px;fill:var(--muted)}
.diagram .strong{fill:var(--text)}
.diagram .out .s{fill:var(--hover);stroke:none}
.diagram .stop .s{fill:var(--bg);stroke:var(--danger)}
.diagram .stop .t{fill:var(--danger)}
.diagram .ask .s{fill:var(--bg)}
.diagram .ask .t{font-weight:560;font-size:13px}
.diagram .hl .s{fill:var(--marker);stroke:var(--marker)}
.diagram .hl .s.n{stroke:var(--on-marker);fill:none;stroke-width:1}
.diagram .hl text{fill:var(--on-marker)}
.diagram .dash .s{stroke-dasharray:5 4}
.diagram .rule{stroke:var(--line);fill:none}
.diagram .hl .rule{stroke:var(--on-marker);opacity:.35}
.diagram .line{fill:none;stroke:var(--strong);stroke-width:1.4}
.diagram .line.dash{stroke-dasharray:5 4}
.diagram .line.stop{stroke:var(--danger)}
.diagram .head path{fill:var(--strong)}
.diagram .head.stop path{fill:var(--danger)}
.diagram .crow path{fill:none;stroke:var(--strong);stroke-width:1.4}
.diagram .lt{font-size:12.5px;fill:var(--text);paint-order:stroke;stroke:var(--bg)!important;stroke-width:7px;stroke-linejoin:round}
.diagram .lt.on{stroke:var(--panel)!important}
.diagram .lt.stop{fill:var(--danger)}
.diagram .big{font-size:14px;font-weight:640}
`;
