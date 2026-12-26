# Roadmap

Ordered by what most improves trust and usefulness. Nothing here is promised by a date.

## Next

0. **Watch real beginners.** Five people who do not know the code follow the beginner path; correct what they do not understand. No measure replaces this.

1. **Evaluate a real model.** Run the explanation and answer sets in `backend/evaluation` against a configured provider, measure correctness and unsupported statements, then tune prompts.
2. **Run what could not be run here:** containers, CI, Linux, real GitHub, other browsers, a screen reader.
3. **E-mail:** address verification and password reset. They are a condition for opening registration to strangers.
4. **Independent labels.** One reviewer made the accuracy labels. A second person should check a sample. Go, C#, Rust, Ruby, PHP and Python need more cases on unknown code before a statement about them is proven.

## Deeper understanding

- **Between repositories:** shared client objects, hostnames, gRPC, imported names in C# and PHP.
- **Architecture lesson for a project** of several repositories.

5. **More compiler indexes.** SCIP indexes are read; only those for TypeScript and Python were tried. Try others, and carry an index over to the next version where files did not change.
6. **Rust and Java inference** for the gaps in `KNOWN_LIMITATIONS.md`.
7. **Architecture rules** that an owner writes and RepoWeave checks.

- **Type tracking and function summaries for the trace:** follow a library object through returns, fields and arguments, and keep for each function which parameter reaches its result or a sink.
- **Longer parts of a value in the trace:** two or three levels instead of one (`order.owner.name`), and elements of a list.

## Product

8. Shared projects with roles.
9. Pull request view. The impact of a pasted change and the comparison of versions exist; reading a pull request from GitHub does not.
10. GitLab and Bitbucket.
11. Desktop build around the same engine and interface.
12. Billing, only once there is something to sell.

## Engineering

13. Split `intel/explain.py` by topic.
14. Bound memory during imports of very large repositories by linking from stored parser results.
15. Keep limits on simultaneous requests in the database, for several API processes.
