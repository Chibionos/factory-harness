# Contributing to the Factory Protocol

Thanks for helping. The protocol is a draft, so the most useful contributions right now are questions, gaps and real-world experience running pieces of a factory.

## Ways to help

- **Open an issue** for anything unclear, missing or wrong in the RFC, a schema or a diagram. Say which section and what you expected.
- **Propose a change** with a pull request. Small, focused changes are easiest to review.
- **Share an implementation.** If you build a finder, executor, validator, finisher or a whole server, open an issue with a link. Interoperability reports are gold.

## How changes are made

1. Changes to normative text (anything with MUST, SHOULD or MAY) or to a schema start as an issue describing the problem and the proposed change.
2. A pull request updates, together: the RFC text, the affected schema in `schema/<revision>/`, the folder README and diagram if they show the change, the examples, and the reference implementation if it is affected.
3. `python3 tools/validate.py` and `python3 -m unittest reference/test_smoke.py` must pass.
4. A change that breaks existing clients needs a new protocol revision (a new date). See [RFC.md](RFC.md#7-versioning).

## Style

- Write normative text with RFC 2119 keywords in capitals, and only where you mean them.
- Keep the protocol vendor-neutral. Name kinds of tools ("a code host", "a team chat"), not products.
- Use the same names everywhere: role names, record types, state names and handoffs are defined once in [schema/](schema/) and [lifecycle/](lifecycle/).
- Diagrams are hand-written SVG with no scripts, external fonts or images, so they render on any code host.

## License

By contributing you agree that your contributions are licensed under the Apache License 2.0, as the rest of this repository.
