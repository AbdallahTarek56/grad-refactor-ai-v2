# Upstream `main` integration (2026-12-08)

The v2 accuracy branch started from `244d82d` and later replaced the v1 workspace tree, so it
deleted 925 tracked paths relative to that base while `origin/main` moved 17 commits ahead. PR #35
was therefore unmergeable. This page records how the two lines were integrated without dropping any
tracked file.

**Traceability:** NFR01/NFR02 (the API stays static-only; the restored v1 API also never executes
submitted code), NFR06 (no result is claimed that the store cannot prove), FR09/release packaging
(the manifest covers the merged tree).

## What was merged

- Upstream tip: `origin/main` at `26ac718` ("Keep the Kaggle bundle state per account"), 17 commits
  after the merge base `244d82d`.
- Integration branch: `integration/main-into-v2`, branched from the published v2 head `0e45dbd`.
- Merge commit: `8962e56` (`merge: integrate upstream main without dropping tracked files`).
- Follow-up commit: compatibility shims, gate exclusions and this documentation.

## No-file-loss guarantee

The v2 branch had deleted 925 paths; every one of them is restored from `origin/main`. The merged
tree contains:

- all **1,579** paths that exist in `origin/main`, including the 579 added and 15 modified upstream;
- all **334** paths that existed in the v2 head;
- 1,838 tracked paths at merge commit `8962e56`, growing to 1,867 after the compatibility files and
  the rebuilt UI chunks. Old hashed chunks stay in `frontend/dist` (`emptyOutDir: false`) because the
  no-deletion rule covers tracked build outputs too; Vite overwrites `index.html` and adds new
  chunks without removing the previous ones.

`git ls-tree -r --name-only origin/main` minus `HEAD` is empty after the merge, so there is no
`D` status for any upstream path. `pyproject.toml` was the only file changed on both sides; the
resolution is a union, not a side pick:

- upstream runtime dependencies (`ruff`, `pytest`, `mypy`) because the restored project-review code
  invokes them as subprocesses;
- the v2 wheel package list (`src/core`, `src/agents`, `src/models`, `src/api`, `src/runner`,
  `src/evaluation`) and `pythonpath = ["src"]`;
- both ruff exclude sets (`datasets/project_bench`, `datasets/review_seed`,
  `datasets/review_seed_security`, `experiments/review`) plus upstream's isort and format settings.

## Coexistence of the two trees

The merge keeps both generations in one repository instead of deleting either:

- **v2 is canonical.** `refactor_ai.api` still exposes `app` from `api.app`, and the v2 client under
  `frontend/src/{app,features,entities,shared}` is what Vite builds to `frontend/dist`.
- **v1 is preserved for reference.** The upstream `refactor_ai` API is kept as
  `src/refactor_ai/legacy_api.py` (with `legacy_analysis.py` for its static analyzer) so the restored
  v1 tests can still import it. `refactor_ai.api.create_app` lazily builds that legacy app; it is not
  the v2 entry point.
- **v1 tests are skipped by default.** `tests/conftest.py` marks the 36 restored v1 test modules
  with `--run-legacy` as an opt-in. They target the old API and dataset, which the v2 workspace
  replaced.
- **v1 client files are excluded from the v2 gates.** `frontend/eslint.config.js`,
  `frontend/tsconfig.json` and `frontend/vite.config.ts` leave the old `src/App*.tsx`, `src/api`,
  `src/hooks`, `src/lib`, `src/state`, old `src/components/*.tsx` and old `src/test` files in the
  tree but out of lint, typecheck and Vitest.

This is a deliberate coexistence trade-off: the v2 gates stay meaningful, and the v1 evidence is
still readable in Git. It is **not** a claim that the v1 suite passes against the v2 dataset.

## Measured gate state

Default v2 gates (`python scripts/tasks.py all`, exit 0):

- `pytest -q`: **139 passed, 1,730 skipped** (the skips are the preserved v1 modules);
- ruff check and format;
- `check_docs`, `check_contract` (7 models, no drift), `validate_dataset` (416 records);
- frontend `npm run verify` (ESLint, `tsc --noEmit`, 38 Vitest tests, production build);
- `smoke_ui` (8 checks), `make_release` + `verify_release`.

Running the preserved v1 suite explicitly (`pytest --run-legacy`) reports 47 failed / 48 errors on
the merged tree versus 33 failed / 48 errors on a clean `origin/main` worktree in the same
environment. The 14 additional failures are confined to v1 contract examples, dataset
freeze/manifest expectations, the old local-provider isolation test and two old run-lifecycle tests;
they come from v2 replacing the v1 dataset/contract, not from lost code. They are recorded here and
left visible rather than deleted or silently rewritten.
