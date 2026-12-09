<!-- Title: a conventional commit message, for example "fix(scoring): ..." or "docs: ...". One topic per pull request. -->

## What changes

<!-- What a user of the benchmark sees differently, and why. -->

## How it was checked

<!-- The commands you ran and what they showed. -->

## Checklist

- [ ] `uv run --extra dev pytest` passes
- [ ] `uvx ruff check .` is clean
- [ ] No file under `pws/evaluator/` or `tasks/<slug>/card/` is changed (they are frozen: open an issue instead)
- [ ] No new dependency: the package uses the standard library only
