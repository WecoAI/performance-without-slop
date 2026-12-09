# Contributing

PWS is built from what maintainers decided about real pull requests, so the most useful contributions come
from maintainers. Code changes are welcome too.

## If you maintain an open-source project

- **Send us your project.** Send its link to contact@weco.ai and we will try our pipeline on it. If your code is
  closed source, write to the same address.
- **Tell us which patch you would merge.** To improve the acceptance predictor, we ask maintainers to choose between
  two patches for the same task, and we refit the predictor as new decisions arrive. If you maintain one of the
  projects in [docs/TASKS.md](docs/TASKS.md) and want to take part, write to contact@weco.ai.
- **Have your task removed.** Open an issue and we will remove it.

## Reporting a problem

Open an issue for a task that does not set up, an evaluator that accepts a wrong change or rejects a right one, or a
score you cannot reproduce. Give the task, the command and its output. Report a way out of a sandbox or a way to
forge a score privately: see [SECURITY.md](SECURITY.md).

## Changing the code

1. Run the checks:

   ```bash
   uv run --extra dev pytest
   uvx ruff check .
   ```

2. Leave the frozen files alone: `pws/evaluator/` and every `tasks/<slug>/card/` are pinned by hash, and a
   change there makes a new benchmark version whose scores cannot be compared with earlier ones. If one of them is
   wrong, open an issue.
3. Keep the package on the standard library; it has no dependencies.
4. Use conventional commit messages (`feat:`, `fix:`, `docs:` ...), one topic per pull request.

[AGENTS.md](AGENTS.md) has the layout of the repository.
