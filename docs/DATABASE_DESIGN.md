# Database design

SQLite is the default for one machine. PostgreSQL is the choice for production and for more than one worker. The same schema and the same tests run on both. Alembic migrations live in `backend/repoclew/migrations`; `python -m repoclew migrate` applies them.

## What is stored where

| Data | Place |
| --- | --- |
| Accounts, projects, the index (files, symbols, relationships, endpoints), jobs, conversations, notes, documents, usage, audit | Database |
| Source text and parser results | Object storage, as packs of compressed chunks. A `files` row holds the pack, offset and length. |
| Passwords | Argon2 hash |
| Session tokens | SHA-256 hash; the token itself exists only in the browser's cookie |
| GitHub tokens, keys of model providers | Encrypted with a key derived from `REPOCLEW_SECRET_KEY` |

## Decisions

- **Versions are immutable snapshots.** An import writes a new `repository_versions` row and all index rows under it. `repositories.current_version_id` moves only when the version is `ready`, so readers never see a half-built index. The newest three versions are kept (`REPOCLEW_KEEP_VERSIONS`).
- **Unchanged files are reused.** A file with the same SHA-256 and language points at the pack written by an earlier version. A pack is deleted when no row refers to it.
- **Relationships are one table.** `kind` is `imports`, `calls`, `inherits`, `renders`, `requests`, `queries`, `relates` and similar. Each row has `confidence` and `provenance`. Indexes on both ends make walking in either direction cheap.
- **The queue is a table.** PostgreSQL claims with `FOR UPDATE SKIP LOCKED`; SQLite uses a conditional update. A running job writes a heartbeat; a job whose heartbeat stops is claimed again, up to three attempts.
- **Deleting is real.** Deleting a repository, project or account cascades through every table and removes its storage. Audit rows remain with the account reference cleared.

## Diagram

Generated from `repoclew/models.py` by `scripts/make_docs.py`.

<!-- generated -->
```mermaid
erDiagram
  users {
    varchar id PK
    varchar email UK
    varchar name
    varchar password_hash
    varchar plan
    json preferences
    datetime created_at
    datetime email_verified_at
  }
  mail_tokens {
    varchar id PK
    varchar user_id FK
    varchar purpose
    varchar token_hash UK
    datetime created_at
    datetime expires_at
  }
  auth_sessions {
    varchar id PK
    varchar user_id FK
    varchar token_hash UK
    varchar user_agent
    datetime created_at
    datetime last_seen_at
    datetime expires_at
  }
  github_credentials {
    varchar user_id PK
    varchar login
    varchar kind
    text token_encrypted
    datetime created_at
  }
  projects {
    varchar id PK
    varchar owner_id FK
    varchar name
    varchar description
    datetime created_at
    datetime updated_at
  }
  project_members {
    varchar project_id PK
    varchar user_id PK
    varchar role
    datetime created_at
  }
  project_invitations {
    varchar id PK
    varchar project_id FK
    varchar role
    varchar label
    varchar token_hash UK
    datetime created_at
    datetime expires_at
  }
  reasons {
    varchar id PK
    varchar repository_id FK
    varchar user_id FK
    varchar author
    varchar path
    varchar name
    text text
    varchar code_hash
    datetime updated_at
  }
  rule_sets {
    varchar repository_id PK
    json rules
    varchar author
    datetime updated_at
  }
  repositories {
    varchar id PK
    varchar project_id FK
    varchar name
    varchar source
    varchar source_ref
    varchar branch
    boolean ai_enabled
    varchar current_version_id FK
    datetime created_at
    datetime last_opened_at
  }
  repository_versions {
    varchar id PK
    varchar repository_id FK
    integer number
    varchar status
    varchar commit_sha
    varchar branch
    varchar content_hash
    varchar engine_version
    json stats
    json overview
    datetime created_at
    datetime indexed_at
  }
  files {
    bigint id PK
    varchar version_id FK
    varchar path
    varchar language
    integer size
    integer lines
    varchar sha
    varchar pack
    bigint pack_offset
    integer pack_length
    varchar parse_pack
    bigint parse_offset
    integer parse_length
    boolean parsed
    boolean has_errors
    boolean is_test
    varchar note
    text summary
    float importance
  }
  symbols {
    bigint id PK
    varchar version_id FK
    bigint file_id FK
    bigint parent_id
    varchar name
    varchar kind
    integer start_line
    integer end_line
    integer name_line
    text signature
    text doc
    text summary
    varchar summary_source
    boolean exported
    json params
    json bases
    json meta
  }
  relationships {
    bigint id PK
    varchar version_id FK
    varchar kind
    bigint src_file_id FK
    bigint dst_file_id FK
    bigint src_symbol_id FK
    bigint dst_symbol_id FK
    integer line
    double confidence
    varchar provenance
    varchar label
  }
  endpoints {
    bigint id PK
    varchar version_id FK
    varchar method
    varchar path
    bigint file_id FK
    integer line
    varchar framework
    varchar handler
    bigint symbol_id FK
    double confidence
    varchar note
  }
  jobs {
    varchar id PK
    varchar kind
    varchar repository_id FK
    varchar version_id FK
    varchar user_id FK
    json payload
    varchar status
    integer priority
    bigint size
    varchar stage
    float progress
    varchar message
    varchar error
    integer attempts
    varchar worker
    datetime heartbeat_at
    datetime created_at
    datetime started_at
    datetime finished_at
  }
  explanations {
    varchar id PK
    varchar repository_id FK
    varchar key
    varchar kind
    varchar engine
    json payload
    datetime created_at
  }
  conversations {
    varchar id PK
    varchar repository_id FK
    varchar user_id FK
    varchar title
    datetime created_at
    datetime updated_at
  }
  messages {
    bigint id PK
    varchar conversation_id FK
    varchar role
    text content
    json citations
    varchar engine
    varchar version_id
    datetime created_at
  }
  lesson_progress {
    varchar user_id PK
    varchar repository_id PK
    varchar lesson PK
    boolean done
    json answers
    datetime updated_at
  }
  notes {
    varchar id PK
    varchar user_id FK
    varchar repository_id FK
    varchar path
    integer start_line
    integer end_line
    varchar snippet
    text text
    boolean shared
    datetime created_at
  }
  tours {
    bigint id PK
    varchar user_id FK
    varchar repository_id FK
    varchar title
    text text
    json stops
    boolean shared
    datetime created_at
    datetime updated_at
  }
  reading_places {
    varchar user_id PK
    varchar repository_id PK
    json places
    datetime updated_at
  }
  documents {
    varchar id PK
    varchar repository_id FK
    varchar version_id FK
    varchar kind
    varchar title
    text content
    varchar engine
    datetime created_at
  }
  usage_records {
    bigint id PK
    varchar user_id FK
    varchar repository_id FK
    varchar feature
    varchar engine
    varchar provider_id FK
    integer input_tokens
    integer output_tokens
    boolean cached
    datetime created_at
  }
  ai_providers {
    varchar id PK
    varchar user_id FK
    varchar vendor
    varchar base_url
    text key_encrypted
    varchar key_hint
    varchar model
    varchar fast_model
    integer position
    boolean enabled
    boolean fallback
    integer input_tokens
    integer daily_tokens
    varchar status
    varchar status_text
    datetime status_at
    datetime created_at
    datetime updated_at
  }
  audit_log {
    bigint id PK
    varchar user_id FK
    varchar action
    varchar target
    varchar ip
    datetime created_at
  }
  id_blocks {
    varchar name PK
    bigint next
  }
  rate_counters {
    varchar key PK
    bigint window PK
    integer count
  }
  users ||--o{ mail_tokens : user_id
  users ||--o{ auth_sessions : user_id
  users ||--o{ github_credentials : user_id
  users ||--o{ projects : owner_id
  projects ||--o{ project_members : project_id
  users ||--o{ project_members : user_id
  projects ||--o{ project_invitations : project_id
  repositories ||--o{ reasons : repository_id
  users |o--o{ reasons : user_id
  repositories ||--o{ rule_sets : repository_id
  projects ||--o{ repositories : project_id
  repository_versions |o--o{ repositories : current_version_id
  repositories ||--o{ repository_versions : repository_id
  repository_versions ||--o{ files : version_id
  repository_versions ||--o{ symbols : version_id
  files ||--o{ symbols : file_id
  repository_versions ||--o{ relationships : version_id
  files ||--o{ relationships : src_file_id
  files ||--o{ relationships : dst_file_id
  symbols |o--o{ relationships : src_symbol_id
  symbols |o--o{ relationships : dst_symbol_id
  repository_versions ||--o{ endpoints : version_id
  files ||--o{ endpoints : file_id
  symbols |o--o{ endpoints : symbol_id
  repositories ||--o{ jobs : repository_id
  repository_versions |o--o{ jobs : version_id
  users ||--o{ jobs : user_id
  repositories ||--o{ explanations : repository_id
  repositories ||--o{ conversations : repository_id
  users ||--o{ conversations : user_id
  conversations ||--o{ messages : conversation_id
  users ||--o{ lesson_progress : user_id
  repositories ||--o{ lesson_progress : repository_id
  users ||--o{ notes : user_id
  repositories ||--o{ notes : repository_id
  users ||--o{ tours : user_id
  repositories ||--o{ tours : repository_id
  users ||--o{ reading_places : user_id
  repositories ||--o{ reading_places : repository_id
  repositories ||--o{ documents : repository_id
  repository_versions ||--o{ documents : version_id
  users ||--o{ usage_records : user_id
  repositories |o--o{ usage_records : repository_id
  ai_providers |o--o{ usage_records : provider_id
  users ||--o{ ai_providers : user_id
  users |o--o{ audit_log : user_id
```
<!-- /generated -->
