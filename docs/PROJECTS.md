# Projects with several repositories

![A project of four repositories](images/project.jpg)

A project groups the repositories of one system. Each keeps its own index and versions; nothing is copied. Open **Project** in the side rail.

## What connects repositories

| Kind | Example | Needs |
| --- | --- | --- |
| Request | A page calls `GET /api/orders/{id}`, a service answers it | Method and address fit |
| Package | One imports what the other publishes | The name in the manifest |
| Event | One sends `orders.placed`, another waits for it | The same name and kind of queue |
| Stored data | Both use one table | The same database, not only the same name |
| Type | A shared message or schema | The same package and name, or equal files |
| Setting, service | Compose or a setting names the other | The name in the file |

**Verified** means that both ends are proven and only one partner fits. **Likely** means that one end was worked out. **Possible** means that others could fit too. An event is never verified, because the source does not show that both sides use the same server. Names that only look alike are not counted, and what finds no partner is listed.

## Search and change

The search field looks in all repositories: functions, addresses, stored data, events, settings, packages, files and text. In **Architecture, Change impact** of one repository, "In other repositories" shows what a change reaches beyond it, and by which way.

## Limits

Addresses that are put together while a program runs, hostnames that only your operations know, and calls through gRPC are not connected. More is in [known limitations](KNOWN_LIMITATIONS.md).
