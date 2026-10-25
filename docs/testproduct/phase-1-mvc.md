# Phase 1 gate — MVC skeleton

Implemented on branch `TestProduct_v1.0`:

- transport-independent chat/problem-version entities and use cases;
- repository ports and SQLite/WAL persistence;
- thin FastAPI chat controllers;
- statement normalization moved behind a pure Model policy;
- dependency test forbidding FastAPI, Starlette, subprocess and HTTP clients in
  the Model package.

Gate result: `308 passed, 1 skipped, 41 subtests passed`.
