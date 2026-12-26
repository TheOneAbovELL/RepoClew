export type Level = "beginner" | "learner" | "intermediate" | "advanced" | "deep";
export type Certainty = "verified" | "inferred";

export interface User { id: string; email: string; name: string; plan: string; preferences: Record<string, string | number | boolean>; created_at: string; email_verified: boolean }
export interface Config {
  registration_open: boolean;
  ai: { configured: boolean; label: string; model: string };
  semantic_search: boolean; github_oauth: boolean; mail: boolean; support_email: string;
  limits: { upload_mb: number; files: number; file_mb: number; unpacked_mb: number };
}
export interface Job { id: string; status: "queued" | "running" | "done" | "failed"; stage: string; progress: number; message: string; error: string; created_at: string; finished_at: string | null; version_id: string }
export interface Skipped { dependencies: number; binary: number; too_large: string[]; secrets: string[]; unsafe: number; over_limit: number }
export interface Stats { files?: number; reused?: number; bytes?: number; seconds?: number; skipped?: Skipped }
export interface VersionRef { id: string; number: number; commit_sha: string; content_hash: string; indexed_at: string; engine_version: string; stats: Stats }
export interface Version { id: string; number: number; status: string; commit_sha: string; content_hash: string; created_at: string; indexed_at: string | null; stats: Stats; current: boolean }
export interface LanguageShare { id: string; name: string; lines: number; share: number }
export interface Counts { files: number; lines: number; functions: number; types: number; endpoints: number; models: number; relationships: number; tests: number; parse_errors: number }
export interface Module { path: string; name: string; files: number; lines: number; layer: string; endpoints: number; models: number; summary: string; key_files: string[] }
export interface Observation { kind: string; title: string; text: string; certainty: Certainty; evidence: { path: string; line: number }[] }
export interface CompilerIndex {
  indexes: { tool: string; version: string; from: string; root: string; documents: number; used: number; unknown: number; rejected: number; failed: number; problem: string }[]; files: number; of: number; unclear: number; notice: string;
  comparison: Record<string, { agreed: number; corrected: number; removed: number; added: number }>; examples: { kind: string; what: "corrected" | "removed"; path: string; line: number; name: string; ours: string; index: string }[];
}
export interface Coverage { files: number; analysed: number; groups: { kind: string; files: number; lines: number; reason: string; examples: { path: string; reason: string }[] }[] }
export interface Overview {
  coverage?: Coverage; compiler_index?: CompilerIndex; observations?: Observation[]; about_line?: number;
  name: string; about: string; about_source: string; structure: string; languages: LanguageShare[]; frameworks: string[]; modules: Module[];
  key_files: { path: string; score: number; summary: string }[];
  entry_points: { file: string; line: number; kind: string; why: string; symbol: string }[];
  external: { name: string; category: string; files: string[] }[];
  packages: { name: string; count: number }[]; counts: Counts;
}
export interface Repo {
  id: string; project_id: string; name: string; source: "zip" | "local" | "github" | "sample"; source_ref: string; branch: string; ai_enabled: boolean; created_at: string; last_opened_at: string | null;
  job: Job | null; version: VersionRef | null; languages: LanguageShare[]; counts: Partial<Counts>; structure: string;
}
export interface RepoFull extends Repo { overview: Partial<Overview> }
export type Role = "reader" | "editor" | "owner";
export interface Members { role: Role; members: { id: string; name: string; email?: string; you: boolean; role: Role }[]; invitations: { id: string; role: Role; label: string; expires_at: string }[] }
export interface Project { role: Role; /** Name of the owner when it is somebody else. */ owner: string; id: string; name: string; description: string; created_at: string; updated_at: string; repositories: Repo[] }
export interface Status { job: Job | null; ready: boolean; version_id: string | null; usable?: boolean }

export interface TreeFile { path: string; language: string; lines: number; size: number; importance: number; test: boolean; summary: string; stored: boolean; note?: string }
export interface Tree { version: number; version_id: string; files: TreeFile[]; /** False while the version is still being analysed. Such an answer must not be kept. */ complete?: boolean }
export interface FileSymbol { id: number; name: string; kind: string; start: number; end: number; line: number; parent: number | null; summary: string; signature: string }
export interface Endpoint { id: number; method: string; path: string; file: string; line: number; framework: string; handler: string; symbol_id: number | null; certainty?: Certainty; /** Why the address is not certain. Empty when it is known. */ note?: string }
export interface FileData {
  path: string; language: string; language_name: string; monaco: string; capabilities: Record<string, Support>; language_notes: string; size: number; lines: number; summary: string; note: string;
  parsed: boolean; has_errors: boolean; test: boolean; content: string; exact: boolean; sha: string; symbols: FileSymbol[]; symbols_truncated?: boolean; endpoints: Endpoint[]; complete?: boolean;
}
/** `na`: the language has no such thing. */
export type Support = "full" | "partial" | "none" | "na";
export const has = (s: Support | undefined): boolean => s === "full" || s === "partial";
export interface Languages { capabilities: string[]; languages: { id: string; name: string; group: string; extensions: string[]; capabilities: Record<string, Support>; notes: string }[] }

export interface SymbolRef { id: number; name: string; kind: string; path: string; start: number; end: number; summary: string; summary_source: string; signature: string; test: boolean }
export interface Link { kind: string; line: number; at: string; confidence: number; certainty: Certainty; provenance: string; label: string; symbol: SymbolRef | null; file?: string; summary?: string; test?: boolean }
export interface Context {
  file: { path: string; summary: string; language: string; test: boolean; lines: number; owner?: Owner | null };
  module: { path: string; name: string; summary: string; layer: string; files: number } | null;
  enclosing: SymbolRef[]; inside: SymbolRef[]; focus: SymbolRef | null; uses: Link[]; used_by: Link[]; imports: Link[]; imported_by: Link[]; endpoints: Endpoint[];
}
export interface Citation { id: string; path: string; start: number; end: number; title: string; why: string; symbol_id: number | null }
export interface Named { id?: string; name: string; text: string }
export interface ExplainLine { start: number; end: number; text: string; depth: number }
export interface Related { relation: "uses" | "used by"; kind: string; certainty: Certainty; provenance: string; name: string; path: string; start: number; end: number; summary: string; symbol_id: number | null }
export interface Explanation {
  start: number; end: number; level: Level; title: string; simple: string; purpose: string; lines: ExplainLine[]; concepts: Named[]; inputs: Named[]; outputs: Named[]; effects: string[]; execution: string[];
  edge_cases: { line: number; text: string }[]; example: string; complexity: string; limits: string[]; path: string; whole_file: boolean; repository_role: string; related: Related[]; engine: string; ai: boolean;
  cached: boolean; notice: string; citations: Citation[]; version: number; uncertain: string[];
}
export interface FlowNode {
  symbol: SymbolRef; via: string; line: number; at: string; confidence: number; certainty: Certainty; provenance: string; label: string; endpoint: Endpoint | null; stage: string; children: FlowNode[]; cut: string;
  conditions?: { text: string; line: number; kind: "if" | "case" | "exception" }[]; repeats?: boolean; waits?: boolean; later?: boolean; note?: string; state?: "established" | "possible" | "framework";
}
export interface When { text: string; line: number }
export interface Guard { name: string; symbol: Partial<SymbolRef>; path: string; line: number; text: string; certainty: Certainty; how: string }
export interface Raise {
  type: string; path: string; line: number; text: string; when: When[]; again?: boolean; raised_in: Partial<SymbolRef>; escapes: boolean; certainty: Certainty;
  handled_by: { name: string; path: string; line: number; text: string; symbol: Partial<SymbolRef>; note?: string } | null;
}
export interface Answer { text: string; line: number; kind: "returned" | "sent" | "stopped" | "error"; path?: string; status: string; when: When[]; certainty: Certainty }
export interface Flow {
  guards?: Guard[]; response?: Answer[]; raises?: Raise[]; limits?: string[];
  root: FlowNode; upstream: (Link & { alternatives: number; stage: string })[]; truncated: boolean; basis: string }
export interface Lifecycle { starts: { title: string; steps: { text: string; path: string; line: number; symbol: Partial<SymbolRef>; certainty: Certainty; stage?: string; /** The condition under which the step happens. Empty when it always does. */ when?: string; /** False when the source does not settle the place of the step. */ ordered?: boolean }[] }[]; limits?: string[] }
export type EffectKind = "database" | "network" | "file" | "process" | "state" | "output" | "time" | "random";
export interface Effect { kind: EffectKind; text: string; path: string; line: number; through: SymbolRef[]; certainty: Certainty; when?: When[] }
export interface Behaviour {
  symbol: SymbolRef; effects: Effect[]; raises: Raise[]; requires: { text: string; line: number; kind?: string }[]; ensures: { text: string; line: number; kind?: string }[]; changes: { name: string; line: number; what?: string; certainty?: Certainty }[];
  members: { id: number; name: string; kind: string; line: number; summary: string; signature: string }[]; implementations: SymbolRef[]; guards: Guard[]; tests: SymbolRef[]; limits: string[]; truncated?: boolean;
  fields?: { name: string; type: string; line: number; set_in: string }[]; composition?: { field: string; symbol: SymbolRef; path: string; line: number; certainty: Certainty; text: string }[]; builds_on?: SymbolRef[];
  overrides?: { name: string; symbol: SymbolRef; line: number; certainty: Certainty }[]; created_by?: { symbol: Partial<SymbolRef>; path: string; line: number; certainty: Certainty; test: boolean }[]; lifecycle?: { stage: string; name: string; line: number; text: string }[];
}
export type ImpactLevel = "direct" | "transitive" | "possible" | "uncertain";
export interface ImpactItem { symbol: Partial<SymbolRef>; path: string; why: string; via: { name: string; path: string; line: number; kind: string }[]; certainty: Certainty; depth: number; test: boolean }
export interface Risk { level: "low" | "medium" | "high" | "not known"; score: number; reasons: string[] }
/** Which fields of an answer and of a request are written and read. */
export interface ContractFields {
  answer: { complete: boolean; fields: { name: string; path: string; line: number; when: "success" | "error" | "both"; source: "literal" | "type" | "framework"; certainty: Certainty; read_by: { path: string; line: number; code: string; symbol: Partial<SymbolRef> | null; test: boolean; /** Named in a type, not read. */ declared: boolean; certainty: Certainty }[] }[]; unmatched: { name: string; text: string; path: string; line: number; code: string; declared: boolean; certainty: Certainty }[] };
  request: { complete: boolean; fields: { name: string; where: string; required: boolean; path: string; line: number; sent_by: { path: string; line: number; symbol: Partial<SymbolRef> | null; test: boolean; certainty: Certainty }[] }[]; unmatched: { kind: string; name: string; where: string; text: string; path: string; line: number; certainty: Certainty }[] };
  requests: number; limits: string[];
}
/** What a change that was only pasted would reach. */
export interface Pull { number: number; title: string; author: string; state: string; draft: boolean; base: string; base_sha: string; head: string; updated_at: string | null }
export interface DiffImpact {
  /** Only when the change came from GitHub. */ pull?: Pull & { repository: string; address: string; same_base: boolean; own: boolean };
  supported: boolean; reason: string; version: number; truncated: boolean; limits: string[]; risk: Risk; levels: Reached["levels"]; unknown: { path: string; line: number; text: string }[];
  files: { path: string; change: string; to_path: string; known: boolean; reason: string; moved: number }[]; symbols: { symbol: SymbolRef; change: "body" | "signature" | "removed"; lines: number[]; before: string; after: string }[]; outside: { path: string; line: number; text: string; kind: string }[];
  flows: ProgramFlow[]; flows_total: number; endpoints: (Endpoint & { address_changes: boolean; why: string; depth: number })[]; tests: { path: string; how: string; why: string; names: string[] }[];
  calls: { path: string; line: number; text: string; code: string; symbol: Partial<SymbolRef>; caller: Partial<SymbolRef>; test: boolean; kind: string; certainty: Certainty }[];
}
/** What a change reaches: the part that is the same for a symbol, a file and a folder. */
export interface Reached {
  levels?: { level: ImpactLevel; total: number; items: ImpactItem[] }[]; contracts?: (Endpoint & { why: string; depth: number; certainty: Certainty; fields?: ContractFields })[]; configuration?: Touched[]; data?: Touched[];
  modules?: { path: string; name: string; direct: number; transitive: number; possible: number; uncertain: number }[]; tests: string[]; truncated: boolean; limits?: string; risk?: Risk;
  unresolved?: Unresolved; owner?: Owner | null; owners?: (Owner & { files?: number })[];
  parameters?: { name: string; optional: boolean; passed_by: Use[]; left_out: number; unclear: number }[]; fields?: { name: string; total: number; used_by: Use[] }[];
}
export interface Touched { name: string; path: string; line: number; symbol: Partial<SymbolRef>; why: string; used_by?: string; certainty: Certainty }
export interface Use { symbol: Partial<SymbolRef>; path: string; line: number; text?: string; certainty: Certainty }
export interface PathImpact extends Reached { path: string; kind: "file" | "folder"; files_inside: number; files: string[] }
export type Affected = SymbolRef & { depth: number; confidence: number; certainty: Certainty; via: string };
export interface Impact extends Reached {
  symbol: SymbolRef; direct: Affected[]; indirect: Affected[]; loads: { path: string; depth: number; confidence: number; certainty: Certainty; via: string }[]; files: string[]; endpoints: Endpoint[]; tests: string[];
  importers: Link[]; truncated: boolean; mentions?: { path: string; line: number; test: boolean; certainty: Certainty }[];
}
export interface ArchNode {
  id: string; label: string; type: string; layer: string; detail: string; meta?: string; path?: string; line?: number; end?: number; symbol_id?: number | null; size?: number; items?: string[]; focus?: boolean; certainty?: Certainty; note?: string;
  fields?: { name: string; type: string }[];
}
export interface ArchEdge { source: string; target: string; label: string; kind: string; certainty: Certainty; provenance?: string }
export interface Architecture { nodes: ArchNode[]; edges: ArchEdge[] }

export interface ControlFlow {
  supported: boolean; reason: string; symbol: Partial<SymbolRef>; complexity: number; truncated: boolean; notes: string[];
  nodes: { id: string; kind: "entry" | "exit" | "step" | "branch" | "loop" | "return" | "raise" | "handler"; label: string; start: number; end: number }[];
  edges: { source: string; target: string; kind: "next" | "true" | "false" | "repeat" | "done" | "exception" | "return" }[];
}
export interface DataFlow {
  supported: boolean; reason: string; symbol: Partial<SymbolRef>; name: string; notes: string[];
  definitions: { line: number; text: string; kind: string; from: string[] }[];
  uses: { line: number; text: string; kind: string }[];
  links: { from: number; to: number; certainty: Certainty }[];
  crossings: { line: number; direction: "out" | "in"; symbol: Partial<SymbolRef> | null; parameter: string; text?: string; certainty: Certainty }[];
  names: string[];
}
export interface TraceNode { id: string; path: string; line: number; name: string; text: string; symbol: Partial<SymbolRef>; role: string; sink: string; change: string; certainty: Certainty; source?: string }
export interface TraceEdge { source: string; target: string; how: string; certainty: Certainty }
export interface Trace { supported: boolean; reason: string; name: string; direction: "forward" | "backward"; symbol: Partial<SymbolRef>; limits: string[]; truncated: boolean; nodes: TraceNode[]; edges: TraceEdge[]; names: string[] }
export interface ReachEnd { kind: string; path: string; line: number; text: string }
export interface Reach {
  supported: boolean; reason: string; notice: string; starts: number; limits: string[]; truncated: boolean;
  paths: { source: ReachEnd; sink: ReachEnd; steps: TraceNode[]; safe: boolean; cleaned: string; verdict: "part of the text" | "kept apart" | "not known"; note: string; certainty: Certainty }[];
}
export type Change = "added" | "removed" | "signature" | "body" | "moved";
export interface Compare {
  from: number; to: number; files: { path: string; change: "added" | "removed" | "changed" | "renamed"; from_path: string; certainty?: Certainty; text?: string }[];
  symbols: { change: Change; symbol: SymbolRef; before: string; after: string; renamed?: boolean; from_path?: string; certainty?: Certainty; text?: string }[];
  dependencies: { change: "added" | "removed"; kind: string; from: string; to: string; line?: number }[]; endpoints: { change: "added" | "removed" | "changed"; method: string; path: string; text: string; file?: string; line?: number; certainty?: Certainty; note?: string }[];
  affected: { symbol: Partial<SymbolRef>; path: string; line: number; uses: string; why: string; certainty: Certainty }[]; tests: { path: string; uses: string[] }[];
  risks: { level: "high" | "medium" | "low"; text: string; path: string; line: number; certainty?: Certainty; places?: { path: string; line: number }[] }[]; truncated: boolean; counts?: Record<string, number>; limits?: string[];
}
export type SummaryLevel = "repository" | "module" | "file" | "symbol";
export interface SummaryRef { level: SummaryLevel; key: string; title: string }
export interface Summary extends SummaryRef {
  engine?: string; notice?: string;
  summary: string; provenance: "documentation" | "structure" | "name" | "ai"; facts: { text: string; path: string; line: number }[]; parent: SummaryRef | null; children: (SummaryRef & { summary: string })[];
}

export interface TextHit { path: string; language: string; matches: { line: number; column: number; text: string; at: number }[] }
export interface SearchResult {
  files?: { path: string; language: string; summary: string }[]; symbols?: (SymbolRef & { why?: string })[]; semantic?: boolean; text?: { files: TextHit[]; file_count: number; truncated: boolean }; complete?: boolean;
}
export interface Definition { candidates?: SymbolRef[]; definition: SymbolRef | null; certainty?: Certainty; provenance?: string }

export interface LessonHead { key: string; title: string; kind: string; about: string; minutes: number; layer?: string; done: boolean }
export type Block =
  | { type: "text"; text: string } | { type: "heading"; text: string } | { type: "list"; items: string[] }
  | { type: "code"; path: string; start: number; end: number; language: string; code: string; note: string }
  | { type: "links"; items: LinkItem[] } | { type: "steps"; items: (LinkItem & { stage: string })[] };
export interface LinkItem { path: string; start: number; end: number; title: string; text: string }
export interface Question { id: string; prompt: string; options: string[]; given: number | null; answer?: number; why?: string }
export interface Lesson extends LessonHead { blocks: Block[]; questions: Question[] }
export interface Note { shared: boolean; mine: boolean; author: string; id: string; path: string; start: number; end: number; snippet: string; text: string; created_at: string }
export interface DocHead { kind: string; title: string; about: string; created_at: string | null; engine: string | null }
export interface Doc { kind: string; title: string; content: string; engine: string; created_at: string; version: number; notice?: string }
export interface Conversation { id: string; title: string; updated_at: string }
export interface ChatMessage { id: number; role: "user" | "assistant"; content: string; citations: Citation[]; engine: string; created_at?: string; version_id?: string; notice?: string; plan?: AskPlan }
export interface AskPlan { intent: string; about: Partial<SymbolRef>[]; steps: string[]; missing: string[] }
export interface Session { id: string; current: boolean; user_agent: string; created_at: string; last_seen_at: string }
export interface Usage { days: number; rows: { feature: string; engine: string; requests: number; input_tokens: number; output_tokens: number; cached: number }[]; today_tokens: number; daily_limit: number }
export interface GithubStatus { connected: boolean; login: string; kind: string }
export type AskEvent =
  | { type: "start"; conversation_id: string } | { type: "meta"; engine: string; ai: boolean; citations: Citation[] } | { type: "text"; text: string }
  | { type: "done"; id: number; content: string; citations: Citation[]; engine: string; ai: boolean; notice: string; plan?: AskPlan } | { type: "error"; message: string };

export type MapKind = "package" | "folder" | "group" | "file" | "symbol" | "outside";
export interface AiVendor { id: string; name: string; base_url: string; needs_key: boolean; keys_at: string; note: string; input_tokens: number; local: boolean; own_address: boolean }
export interface AiProvider {
  id: string; vendor: string; name: string; base_url: string; key_hint: string; has_key: boolean; model: string; fast_model: string; enabled: boolean; fallback: boolean; input_tokens: number; usual_input_tokens: number;
  daily_tokens: number; used_today: number; paused_seconds: number; status: string; status_text: string; status_at: string | null; local: boolean;
}
/** `receivers`: everyone who would see code, the first choice first. `shared`: it is the provider of the operator. */
export interface AiProviders { providers: AiProvider[]; vendors: AiVendor[]; receivers: string[]; shared: boolean; repositories: number }
export interface AiCheck { ok: boolean; kind: string; text: string; models: string[] }
export interface MapNode {
  key: string; parent: string; kind: MapKind; label: string; open: boolean; children: number; files: number; lines: number; layer: string; role: string; path: string; line: number; symbol_id: number | null;
  tested: "direct" | "indirect" | "none found" | ""; cycle: boolean; used_by: number; uses: number; reason: string; /** Only for a group: paths of the folders and files in it, at most 500. */ holds?: string[];
}
export interface Evidence { path: string; line: number; text: string; kind: string }
export interface MapEdge { source: string; target: string; kinds: Record<string, number>; weight: number; verified: number; certainty: Certainty; cycle: boolean; implied: boolean; evidence: Evidence[] }
export interface MapData { root: string; crumbs: { key: string; label: string }[]; truncated: boolean; hidden: { nodes: number; edges: number }; nodes: MapNode[]; edges: MapEdge[] }
export interface ConnectionEnd { key: string; label: string; kind: string; path: string; line: number; symbol_id: number | null }
export interface Connection { found: boolean; paths: { steps: { from: ConnectionEnd; to: ConnectionEnd; kind: string; path: string; line: number; certainty: Certainty }[]; certainty: Certainty }[]; searched: string; truncated: boolean }
export interface Owner { owners: string[]; path: string; line: number }
export interface Reference { line: number; kind: string; label: string; certainty: Certainty; provenance: string; symbol: SymbolRef | null; text: string }
export interface References {
  symbol: Partial<SymbolRef> | null; name: string; certainty: Certainty; provenance: string; candidates: SymbolRef[]; counts: Record<string, number>; links: number; mentions: number; file_count: number; page: number; pages: number; truncated: boolean; limits: string[];
  files: { path: string; language: string; test: boolean; owner: Owner | null; total: number; checked: boolean; links: Reference[]; mentions: { line: number; column: number; text: string }[] }[];
}
export interface ProgramFlow {
  id: string; rank: number; name: string; kind: "start" | "action" | "endpoint" | "event" | "command" | "function"; symbol: Partial<SymbolRef>; path: string; line: number; addresses: { method: string; path: string }[]; certainty: Certainty; note: string; beside: boolean; length: number; more: number; /** With a symbol: the steps at which the flow passes it. */ at?: number[];
  steps?: { step: number; from: number; id: number | null; name: string; kind: string; path: string; line: number; certainty: Certainty }[];
}
export interface Catalogue { kinds: Record<string, number>; left_out: Record<string, number>; limits: string[]; total: number; offset: number; flows: ProgramFlow[] }
export interface Unresolved { count: number; text: string; examples: { path: string; line: number; why?: string }[] }
export interface Person { name: string; share: number; commits: number; last: string }
export interface FileHistory { path: string; commits: number; recent: number; changed: number; last: string; people: Person[]; heat: number; single: boolean; why: string }
export interface History {
  available: boolean; commits: number; people: number; from: string; to: string; limits: string[]; files: FileHistory[];
  folders: { path: string; commits: number; people: { name: string; share: number }[]; heat: number; single: boolean }[]; together: { a: string; b: string; times: number; share: number; linked: boolean }[];
}
export interface TourHead { shared?: boolean; mine?: boolean; author?: string; id: string; title: string; text: string; own: boolean; stops: number; minutes: number }
export interface TourStop { title: string; text: string; why: string; path: string; line: number; end: number; key: string; symbol: Partial<SymbolRef>; certainty: Certainty | ""; question: string }
export interface Tour { id: string; title: string; text: string; own: boolean; stops: TourStop[] }
export interface Rename {
  supported: boolean; reason: string; from: string; to: string; together: SymbolRef[]; files: { path: string; test: boolean; language: string; edits: { line: number; before: string; after: string; certainty: Certainty; why: string; in_patch: boolean }[] }[];
  left: { path: string; line: number; why: string; text: string }[]; left_total: number; conflicts: { path: string; line: number; text: string }[]; counts: { verified: number; inferred: number; files: number }; patch: string; limits: string[];
}
// ---- several repositories ----
export interface RepoRef { id: string; name: string }
export type LinkLevel = "verified" | "strong" | "possible";
export interface Spot { path: string; line: number; text: string; symbol: Partial<SymbolRef> | null }
export interface CrossLink { id: string; from: string; to: string; kind: string; title: string; level: LinkLevel; why: string; source: Spot; target: Spot }
export interface Connections {
  repositories: (RepoRef & { ready: boolean; files: number; lines: number; languages: string[]; role: string; summary: string; endpoints: number; requests: number; version: number })[];
  links: CrossLink[]; counts: Record<string, number>; unmatched: { repository: string; kind: string; text: string; path: string; line: number; why: string }[]; limits: string[]; truncated: boolean;
}
export interface CrossSearch { q: string; searched: number; waiting: string[]; limits: string[]; groups: { kind: string; total: number; items: { repository: RepoRef; title: string; note: string; path: string; line: number; text: string; symbol: Partial<SymbolRef> | null; used_by: number; across: number }[] }[] }
export interface CrossImpact { subject: { repository: RepoRef; path: string }; inside: { direct: number; transitive: number; endpoints: number }; unknown: string[]; limits: string[]; repositories: { repository: RepoRef; level: LinkLevel; total: number; items: (Spot & { why: string; level: LinkLevel; through: { repository: string; name: string; path: string; line: number; how: string }[] })[] }[] }
// ---- teaching ----
/** `repository` is there when a lesson speaks about several of them. */
export interface Point { repository?: string; text: string; path?: string; line?: number; certainty?: Certainty | ""; source?: "code" | "documentation" | "tests" | "configuration" | "knowledge" | "person"; /** Only for the words of a person. */ author?: string; at?: string; changed?: boolean }
export interface Term { term: string; text: string }
export interface StoryStep { title: string; text: string; stage: string; path: string; line: number; symbol: Partial<SymbolRef> | null; certainty: Certainty | "" }
export interface StoryQuestion { text: string; kind: "ask" | "callers" | "flow" | "values" | "change" | "story"; symbol_id: number | null; path: string }
export interface Reason { id: string; path: string; name: string; text: string; author: string; at: string; /** The code was changed after this was written. */ changed: boolean }
export interface Story {
  reason: Reason | null;
  level: Level; subject: { title: string; kind: string; path: string; start: number; end: number; symbol: Partial<SymbolRef> | null }; short: string; sections: { key: "what" | "why" | "how" | "where" | "whatif"; title: string; points: Point[] }[];
  steps: StoryStep[]; terms: Term[]; questions: StoryQuestion[]; next: { title: string; why: string; path: string; symbol: Partial<SymbolRef> | null }[]; unknown: string[];
}
export interface Technology { /** Its official page. */ docs: string; id: string; name: string; kind: string; what: string; analogy: string; why: string; role: string; without: string; files: number; main: boolean; where: { path: string; line: number; text: string }[]; works_with: { id: string; how: string }[]; concepts: Term[]; certainty: Certainty }
export interface TechnologyPlaces { id: string; name: string; kind: string; main: boolean; paths: string[] }
export interface PartFacts {
  key: string; name: string; kind: string; files: number; lines: number; tests: number; languages: { name: string; lines: number }[]; layer: string; functions: number; types: number; about: string; main_file: string; endpoints: string[]; endpoint_count: number;
  data: { name: string; access: string[] }[]; technologies: string[]; relies_on: number; used_by: number; tested: { direct: number; indirect: number; files: number }; history: { commits: number; people: string[]; heat: number } | null;
}
export interface Between { kinds: Record<string, number>; total: number; verified: number; evidence: { path: string; line: number; text: string; kind: string }[] }
export interface SideBySide { a: PartFacts; b: PartFacts; inside: boolean; a_to_b: Between; b_to_a: Between; shared: string[]; shared_total: number; limits: string[] }
export interface Rule { kind: "never" | "only" | "no-circles"; from: string; to: string[]; why: string; tests: boolean }
export interface CheckedRule extends Rule { state: "kept" | "broken" | "maybe broken" | "no files"; files: number; total: number; verified: number; places: { path: string; line: number; text: string; to: string; kind: string; certainty: Certainty }[] }
export interface Rules { rules: CheckedRule[]; author: string; updated_at: string | null; broken: number; limits: string[] }
export interface Chapter {
  key: string; title: string; question: string; minutes: number; points: Point[]; focus: string[]; open: string[]; components: { key: string; name: string; job: string; why: string; path: string; line: number; repository?: string }[];
  journey: { from: string; to: string; carries: string; why: string; path: string; line: number; certainty: Certainty | ""; repository?: string }[]; check: { question: string; options: string[]; answer: number; because: string; path: string; line: number; repository?: string } | null;
}
export interface ArchitectureLesson { title: string; about: string; chapters: Chapter[] }
export interface LearnStep { key: string; title: string; why: string; kind: "story" | "technologies" | "architecture" | "lesson" | "tour" | "flow" | "change"; target: Record<string, string | number>; minutes: number; done: boolean }
export interface LearnPlace { title: string; kind: string; target: Record<string, string | number>; at?: string }
export interface Learning { paths: { key: string; title: string; for: string; steps: LearnStep[] }[]; bookmarks: { id: string; title: string; path: string; line: number; end: number }[]; recent: LearnPlace[]; resume: LearnPlace | null }

export interface AccessCheck { name: string; kind: "sign-in" | "permission"; path: string; line: number; symbol: Partial<SymbolRef>; certainty: Certainty; how: string }
export interface Access {
  routes: { method: string; path: string; at: { path: string; line: number }; symbol: Partial<SymbolRef>; certainty: Certainty; note: string; state: "checked" | "inside" | "none found"; checks: AccessCheck[] }[];
  checks: { name: string; kind: "sign-in" | "permission"; path: string; line: number; symbol: Partial<SymbolRef>; text: string; routes: number; before: number }[];
  ways: { what: string; places: { name: string; path: string; line: number; symbol: Partial<SymbolRef>; text: string }[] }[]; counts: Record<string, number>; limits: string[];
}
