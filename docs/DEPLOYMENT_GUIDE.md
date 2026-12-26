# Running RepoWeave

Every setting is an environment variable that starts with `REPOWEAVE_`. `.env.example` lists all of them with their defaults. Without any setting, RepoWeave runs on one computer with SQLite and no AI provider.

## On your own computer

Needs Node.js 22 and [uv](https://docs.astral.sh/uv/). From the project folder:

```powershell
cd frontend; npm ci; npm run build
```

```powershell
cd backend; uv sync --no-dev; uv run --no-sync python -m repoweave serve
```

Open http://localhost:8000. `serve` applies migrations and runs the API, the interface and one worker. Data is kept in `.data` in the project folder. If that folder is synchronised by OneDrive or a similar service, set `REPOWEAVE_DATA_DIR` to a folder that is not: synchronising a live database can damage it.

For development with live reload, run `python scripts/dev.py` and open http://localhost:3000.

## With containers

> Not verified: the machine this was written on has no Docker. The files were reviewed, the pinned versions were checked to exist, and the CI workflow builds and starts the stack, but neither has been run yet.

```powershell
Copy-Item .env.example .env
```

Set `REPOWEAVE_SECRET_KEY` and `POSTGRES_PASSWORD` in `.env`, then:

```powershell
docker compose up --detach --build
```

This starts PostgreSQL, a migration step, the API with the interface, and a worker. Only this computer can reach it until you put a proxy in front.

## For other people

1. Put a proxy with HTTPS in front (Caddy, nginx, a cloud load balancer). It must not buffer responses from `/api/repositories/*/ask`, and must allow uploads up to `REPOWEAVE_MAX_UPLOAD_MB`.
2. Set `REPOWEAVE_ENV=production`, `REPOWEAVE_PUBLIC_URL=https://...`, a `REPOWEAVE_SECRET_KEY` of at least 32 characters, and `REPOWEAVE_TRUST_PROXY=true` only if the proxy sets `X-Forwarded-For` itself.
3. Decide whether strangers may register (`REPOWEAVE_REGISTRATION_OPEN`). There is no e-mail verification.
4. Review `/privacy` and `/terms`. They are templates.
5. Encrypt the disk or bucket that holds the data: RepoWeave does not encrypt source code itself.

| To handle more | Do |
| --- | --- |
| Imports | `docker compose up --detach --scale worker=2` |
| Readers | More `api` processes, on PostgreSQL. The limits on simultaneous requests count per process. |
| Storage | `REPOWEAVE_STORAGE=s3` and the `REPOWEAVE_S3_*` values |

## Optional parts

**AI provider.** People can set up their own in the settings. For everybody on the server, set `REPOWEAVE_AI_PROVIDER`, `REPOWEAVE_AI_API_KEY` and `REPOWEAVE_AI_MODEL`. Each owner must still switch AI on for a repository. Requests can cost money at the provider; `REPOWEAVE_AI_DAILY_TOKENS_PER_USER` limits each account for yours. What people may add is set by `REPOWEAVE_AI_USER_PROVIDERS`: see [PROVIDERS.md](PROVIDERS.md) before you allow every address.

**GitHub sign-in for private repositories.** Create an OAuth app with the callback `<public address>/api/github/oauth/callback` and set the client id and secret. Without it, people can paste a token.

**Search by meaning.** `uv sync --extra semantic` and `REPOWEAVE_EMBEDDINGS=model2vec`. It downloads a 30 MB model once.

## Watching it

- `/healthz`: the API process answers. `/readyz`: the database answers too.
- `python -m repoweave health worker`: the worker has given a sign of life.
- Logs go to standard output, as JSON in production, each with a request id that the response also carries. Unexpected errors are also written to `errors-api.jsonl` and `errors-worker.jsonl` in the data folder, and to Sentry if configured.

## Backup and restore

```powershell
python scripts/backup.py
```

This works while RepoWeave runs, with both databases and both kinds of storage, and writes one archive to `backups`. The archive contains source code and account data: protect it. Keep `REPOWEAVE_SECRET_KEY` separately; without it, saved GitHub tokens and keys of model providers cannot be read.

Restore into an empty installation, with RepoWeave stopped:

```powershell
python scripts/restore.py backups/codescope-DATE.tar
```

An archive made with PostgreSQL can be restored into SQLite and the other way round.

## Updating

Make a backup, replace the code, build the interface, and start again. `serve` and the `migrate` step apply new migrations. When the engine version has changed, repositories are parsed completely at their next import.

## When something is wrong

| Sign | Look at |
| --- | --- |
| Import stays at "Waiting" | Is a worker running? `python -m repoweave health worker` |
| "This request did not come from RepoWeave" | `REPOWEAVE_PUBLIC_URL` or `REPOWEAVE_ALLOWED_ORIGINS` does not match the address in the browser |
| Sign-in does not last | An `https://` public address opened over plain HTTP |
| Everyone shares one request limit | `REPOWEAVE_TRUST_PROXY` is off behind a proxy |
| A person forgot the password | `python -m repoweave reset-password name@example.com` |
| A file says "Not analysed" | It took too long. The next import tries again; `REPOWEAVE_PARSE_SECONDS` sets the limit |

## Coding assistants (MCP)

A coding assistant that speaks the Model Context Protocol can ask RepoWeave about chosen repositories. It can only read.

```powershell
uv run --no-sync python -m repoweave mcp --account you@example.com --repository my-project
```

Enter this command in the assistant's own settings, with `backend` as the working folder and the same `REPOWEAVE_DATA_DIR` as the server. It offers `ask`, `find`, `read`, `about`, `impact`, `references`, `flow`, `trace`, `compare` and `repositories`.

**What the assistant reads may be sent to the service behind it.** RepoWeave therefore shows only the repositories that you name, for one account. This is separate from the AI switch of a repository, which concerns RepoWeave itself. The command must run on the computer that holds the data; there is no access over the network.

## Updates by themselves

`watch` follows a folder and makes a new version a moment after its files were saved. It runs on the computer that holds the data, with the same `REPOWEAVE_DATA_DIR` as the server, and stops with Ctrl+C.

```powershell
uv run --no-sync python -m repoweave watch "C:\path\to\project" --account you@example.com
```

`--repository NAME` chooses the repository, `--once` makes one version and ends. Nothing in the folder is changed. Only `git log` is run there, with fixed arguments and without programs that the repository's own settings name.
