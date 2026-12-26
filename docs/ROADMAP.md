# Roadmap

Ordered by what most improves trust and usefulness. Nothing here is promised by a date.

## Next

1. **Watch real beginners** with [this script](BEGINNER_TEST.md), and correct what they do not understand. No measure replaces this.
2. **Publish** the package, the container image and the editor extension. The owner decides.
3. **Measure explanations from a model**, once there is a free key for it.
4. **A second look at frameworks on projects nobody has used here yet**, the most widely used first, to know how well the engine does without having seen them.

## Deeper understanding

- Which action changes which part of the state in Redux, Vuex, Pinia and Zustand.
- Server actions of Next.js, hooks of a folder in Fastify, channels of Phoenix, GraphQL in C#, Ruby and PHP.
- Control flow and data flow for Elixir and Solidity.
- Rust and C++ inference for the gaps in `KNOWN_LIMITATIONS.md`.
- Type tracking for the trace: follow a library object through returns, fields and arguments.
- More compiler indexes than those of TypeScript and Python, and an index carried over to the next version.

## Product

- A first translation. The texts of the interface and the lessons lie in catalogues ([how](TRANSLATING.md)); the line by line sentences have to be moved first.
- GitLab and Bitbucket.
- A desktop build around the same engine and interface.
- A second factor for signing in.

## Engineering

- Split `intel/explain.py` by topic and move its sentences into a catalogue.
- Bound the memory of imports of very large repositories by linking from stored parser results.
- Keep limits on simultaneous requests in the database, for several API processes.
