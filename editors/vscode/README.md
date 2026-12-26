# RepoClew for VS Code

A small bridge from the editor to the RepoClew that runs on your computer. Everything it shows comes from there. It only reads, and sends nothing anywhere else.

Right-click in a file, then choose **RepoClew**:

| Command | What you get |
| --- | --- |
| Explain this function | What it does, why it exists, how it works, where it belongs, what if it fails |
| Explain this file | The same for the file |
| What does a change here reach? | Callers, addresses and tests that a change can affect, with the reason |
| Open this place in RepoClew | The same lines in the browser |
| Ask about this project (command palette) | An answer with the lines that prove it |

## Set up

1. Import your project into RepoClew under the name of its folder, or put its name into `repoclew.repository`.
2. The first command asks for the e-mail address of your account.
3. If RepoClew is not started with `uvx repoclew`, set `repoclew.command` in your user settings.

RepoClew answers from the version that was imported last. `repoclew watch FOLDER --account EMAIL` keeps it up to date.

## Install

It is not in the marketplace. Build it with `npm ci` and `npm run package`, then choose “Install from VSIX” in VS Code.
