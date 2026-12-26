# RepoClew

Understand unfamiliar code: architecture, flows, change impact, and lessons for five levels of experience, made from the source itself. It runs on your computer. It never runs the code it reads, and sends nothing anywhere unless you set up an AI provider yourself.

```
uvx repoclew
```

This starts it and opens the browser. Create an account (it stays on your computer), then choose "Open the sample" or add a project of your own.

Your data is in `%LOCALAPPDATA%\RepoClew` on Windows, `~/Library/Application Support/RepoClew` on macOS and `~/.local/share/repoclew` on Linux. Settings go into a file named `.env` in that folder. `repoclew --help` lists the other commands.

Licence: Apache-2.0. Notices of included work are in the package under `repoclew/_bundle`.
