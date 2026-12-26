# Getting started

## Install and open

Follow "Start" in the [README](../README.md). Then open http://localhost:8000 and create an account. It exists only on your own installation.

## First look

1. On the projects page, choose **Open the sample**. Bookshop is a small web shop with a page, a server and a database.
2. On its overview, choose **Understand it from zero**. Set who the explanations are for, and begin the first step.
3. **Learn how it is built** opens a lesson beside a drawing. Its fifth chapter follows one order from the click to the database.
4. Under **Code**, select a function. "What and why" tells you what it is for, how it works, who uses it and what happens when it fails. "Line by line" stays with the lines you selected.

## Your own code

**Add a repository** takes a folder, a ZIP file or a GitHub address. The code is read and never run. Dependencies, build results and files that usually hold secrets are left out. A few thousand files take from seconds to a few minutes; [measured times](BENCHMARKS.md) are listed.

| You want | Go to |
| --- | --- |
| To understand it from the beginning | Learn |
| The big picture | Architecture, Map |
| What one function does | Code, What and why |
| What breaks when you change something | Architecture, Change impact |
| How several repositories belong together | Project |
| It to follow your work | Overview, menu, Update by itself |

## When something is not as expected

| What you see | What it means |
| --- | --- |
| "inferred" or a broken line | The source makes this likely but does not prove it |
| "What the source does not say" | Nothing in the code or its documents answers it. RepoWeave does not guess |
| A connection that you know is missing | It is decided while the program runs, or written in a way that is not read yet. See [known limitations](KNOWN_LIMITATIONS.md) |
| A page or lesson with old content | Update the repository. New abilities apply from the next update on |

More help with running the server is in the [deployment guide](DEPLOYMENT_GUIDE.md).
