# Memelang Documentation

Welcome to the official documentation for **Memelang** — a
statically-typed, self-hosted programming language written in plain English
that compiles to standalone native binaries via C11.

Every runnable ```` ```meme ```` example across these pages is compiled and
executed automatically against the shipped native compiler by
`scripts/verify_doc_snippets.py`.

## Get Started

| Document | What You'll Learn |
|---|---|
| [Quick Start](quick-start.md) | Install the native toolchain, run Hello World & FizzBuzz, and build a complete multi-file app |
| [Language Tour](language-tour.md) | Guided walkthrough of Canonical Structured English: types, control flow, functions, records, collections, optionals, and modules |
| [Cookbook](cookbook.md) | 17 ready-to-copy native recipes for CSV parsing, maps, JSON, CLI routing, subprocesses, terminals, and math |

## Reference

| Document | What You'll Learn |
|---|---|
| [Language Reference](language-reference.md) | Authoritative specification: lexical structure, type system, operators, static checks, `Optional<T>`, modules, and Quick Rules Card |
| [Standard Library](standard-library.md) | Complete reference for native builtins: strings, collections, math & hashing, file I/O, JSON, CLI/env/clock, subprocesses, and terminal control |
| [Toolchain Guide](toolchain.md) | `memelang` driver, `memelang-compiler`, `memesh` hybrid shell, `meme-tui` terminal IDE, and `meme-tools` source pipeline |

## Engineering & Project

| Document | What You'll Learn |
|---|---|
| [Architecture](architecture.md) | Self-hosted monorepo layout, shared frontend, Stage 0 → 1 → 2 reflexive fixed point, C11 runtime, and site sync pipeline |
| [Security Model](security.md) | Bounds/depth caps, checked arithmetic, `O_NOFOLLOW` atomic I/O, symlink refusal, argv-only subprocesses, TUI sanitization, and supply-chain gates |
| [Contributing](contributing.md) | Building from source, running native tests & sanitizers, language invariants, 7-artifact rule, and 3-gate review process |
| [Releasing](RELEASING.md) | Release asset contract, 10 machine-checked gates, CI/CD workflows, and automated `memelang-site` publishing |
| [Showcase](SHOWCASE.md) | Detached standalone demo apps and archived self-hosting bootstrap rungs |
| [Roadmap](roadmap.md) | Completed milestones and upcoming systems waves |

> Looking for the old single-file Writing Guide? See [WRITING_GUIDE.md](WRITING_GUIDE.md) for the redirect index.
