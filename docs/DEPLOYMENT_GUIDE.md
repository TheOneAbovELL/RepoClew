# Running RepoClew

Every setting is an environment variable that starts with `REPOCLEW_`. `.env.example` lists all of them with their defaults. Without any setting, RepoClew runs on one computer with SQLite and no AI provider.

## On your own computer

**As a package.** Needs only [uv](https://docs.astral.sh/uv/), no Node.js. Nothing is published yet, so build the package once:

```powershell
python scripts/build_package.py
```

Then this file runs anywhere, also on a computer without the source:

```powershell
uvx --from backend/dist/repoclew-0.1.0-py3-none-any.whl repoclew
```

It opens the browser. Data is kept in `%LOCALAPPDATA%\RepoClew` on Windows, `~/Library/Application Support/RepoClew` on macOS and `~/.local/share/repoclew` on Linux, and settings are read from `.env` in that folder.

**From the source.** Needs Node.js 22 and uv. From the project folder:

```powershell
cd frontend; npm ci; npm run build
```

```powershell
cd backend; uv sync --no-dev; uv run --no-sync python -m repoclew serve
```

Open http://localhost:8000. `serve` applies migrations and runs the API, the interface and one worker. Data is kept in `.data` in the project folder. If that folder is synchronised by OneDrive or a similar service, set `REPOCLEW_DATA_DIR` to a folder that is not: synchronising a live database can damage it.

For development with live reload, run `python scripts/dev.py` and open http://localhost:3000.

## With containers

> Not verified: the machine this was written on has no Docker. The files were reviewed, the pinned versions were checked to exist, and the CI workflow builds and starts the stack, but neither has been run yet.

```powershell
docker compose up --detach --build
```

This starts PostgreSQL, a migration step, the API with the interface, and a worker. Only this computer can reach it until you put a proxy in front. Nothing has to be set: the first start makes a secret key (`secret.key` in the volume `data`) and a password for the database (volume `secrets`). Settings of your own go into `.env`.

For one person, one container with SQLite is enough:

```powershell
docker build --tag repoclew .
```

```powershell
docker run --init --detach --publish 127.0.0.1:8000:8000 --volume repoclew:/data repoclew
```

## For other people

1. Put a proxy with HTTPS in front (Caddy, nginx, a cloud load balancer). It must not buffer responses from `/api/repositories/*/ask`, and must allow uploads up to `REPOCLEW_MAX_UPLOAD_MB`.
2. Set `REPOCLEW_ENV=production`, `REPOCLEW_PUBLIC_URL=https://...`, a `REPOCLEW_SECRET_KEY` of at least 32 characters, and `REPOCLEW_TRUST_PROXY=true` only if the proxy sets `X-Forwarded-For` itself.
3. Decide whether strangers may register (`REPOCLEW_REGISTRATION_OPEN`). There is no e-mail verification.
4. Review `/privacy` and `/terms`. They are templates.
5. Encrypt the disk or bucket that holds the data: RepoClew does not encrypt source code itself.

| To handle more | Do |
| --- | --- |
| Imports | `docker compose up --detach --scale worker=2` |
| Readers | More `api` processes, on PostgreSQL. The limits on simultaneous requests count per process. |
| Storage | `REPOCLEW_STORAGE=s3` and the `REPOCLEW_S3_*` values |

## Optional parts

**AI provider.** People can set up their own in the settings. For everybody on the server, set `REPOCLEW_AI_PROVIDER`, `REPOCLEW_AI_API_KEY` and `REPOCLEW_AI_MODEL`. Each owner must still switch AI on for a repository. Requests can cost money at the provider; `REPOCLEW_AI_DAILY_TOKENS_PER_USER` limits each account for yours. What people may add is set by `REPOCLEW_AI_USER_PROVIDERS`: see [PROVIDERS.md](PROVIDERS.md) before you allow every address.

**GitHub sign-in for private repositories.** Create an OAuth app with the callback `<public address>/api/github/oauth/callback` and set the client id and secret. Without it, people can paste a token.

**Search by meaning.** `uv sync --extra semantic` and `REPOCLEW_EMBEDDINGS=model2vec`. It downloads a 30 MB model once.

## Watching it

- `/healthz`: the API process answers. `/readyz`: the database answers too.
- `python -m repoclew health worker`: the worker has given a sign of life.
- Logs go to standard output, as JSON in production, each with a request id that the response also carries. Unexpected errors are also written to `errors-api.jsonl` and `errors-worker.jsonl` in the data folder, and to Sentry if configured.

## Backup and restore

```powershell
python scripts/backup.py
```

This works while RepoClew runs, with both databases and both kinds of storage, and writes one archive to `backups`. The archive contains source code and account data: protect it. Keep `REPOCLEW_SECRET_KEY` separately; without it, saved GitHub tokens and keys of model providers cannot be read.

Restore into an empty installation, with RepoClew stopped:

```powershell
python scripts/restore.py backups/repoclew-DATE.tar
```

An archive made with PostgreSQL can be restored into SQLite and the other way round.

## Updating

Make a backup, replace the code, build the interface, and start again. `serve` and the `migrate` step apply new migrations. When the engine version has changed, repositories are parsed completely at their next import.

## When something is wrong

| Sign | Look at |
| --- | --- |
| Import stays at "Waiting" | Is a worker running? `python -m repoclew health worker` |
| "This request did not come from RepoClew" | `REPOCLEW_PUBLIC_URL` or `REPOCLEW_ALLOWED_ORIGINS` does not match the address in the browser |
| Sign-in does not last | An `https://` public address opened over plain HTTP |
| Everyone shares one request limit | `REPOCLEW_TRUST_PROXY` is off behind a proxy |
| A person forgot the password | `python -m repoclew reset-password name@example.com` |
| A file says "Not analysed" | It took too long. The next import tries again; `REPOCLEW_PARSE_SECONDS` sets the limit |

## Coding assistants (MCP)

A coding assistant that speaks the Model Context Protocol can ask RepoClew about chosen repositories. It can only read.

```powershell
uv run --no-sync python -m repoclew mcp --account you@example.com --repository my-project
```

Enter this command in the assistant's own settings, with `backend` as the working folder and the same `REPOCLEW_DATA_DIR` as the server. It offers `ask`, `find`, `read`, `about`, `impact`, `references`, `flow`, `trace`, `compare` and `repositories`.

**What the assistant reads may be sent to the service behind it.** RepoClew therefore shows only the repositories that you name, for one account. This is separate from the AI switch of a repository, which concerns RepoClew itself. The command must run on the computer that holds the data; there is no access over the network.

## Updates by themselves

`watch` follows a folder and makes a new version a moment after its files were saved. It runs on the computer that holds the data, with the same `REPOCLEW_DATA_DIR` as the server, and stops with Ctrl+C.

```powershell
uv run --no-sync python -m repoclew watch "C:\path\to\project" --account you@example.com
```

`--repository NAME` chooses the repository, `--once` makes one version and ends. Nothing in the folder is changed. Only `git log` is run there, with fixed arguments and without programs that the repository's own settings name.
