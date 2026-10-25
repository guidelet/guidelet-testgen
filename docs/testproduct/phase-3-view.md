# Phase 3 gate — KtoxzJudge View

The frontend lives in `apps/web` and reuses KtoxzJudge's visual language,
Markdown/KaTeX stack and editor treatment. The former `PlatformUI.tsx` monolith
was not copied. Product features are separated into Current Chat, recent chats,
statement, generation progress and submission.

The browser calls one same-origin Vinext proxy. `TESTGEN_API_KEY` is read only by
the server route and is not compiled into public JavaScript.

Gate results:

- TypeScript typecheck: passed.
- Vinext production build: passed.
- View architecture tests: 3 passed.
- Local page HTTP check: 200 and expected brand markup.
- Local FastAPI proxy check: 200.

Visual browser automation could not run because local browser use is disabled
in the active Work settings. This is a verification limitation, not a build
failure.
