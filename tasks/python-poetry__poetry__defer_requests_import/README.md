# python-poetry/poetry: run time of `src/poetry/utils/helpers.py`, `src/poetry/installation/executor.py`, `src/poetry/packages/direct_origin.py`, `src/poetry/repositories/http_repository.py`, `src/poetry/utils/download.py`

Improve the run time (lower is better) of the code in `src/poetry/utils/helpers.py`, `src/poetry/installation/executor.py`, `src/poetry/packages/direct_origin.py`, `src/poetry/repositories/http_repository.py`, `src/poetry/utils/download.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [python-poetry/poetry](https://github.com/python-poetry/poetry)
- **Original pull request:** [#11004](https://github.com/python-poetry/poetry/pull/11004): perf: defer the requests imports in poetry.utils.helpers
- **Base commit:** [`b0b33381d96f`](https://github.com/python-poetry/poetry/commit/b0b33381d96f6d7b43652a0fac57169cf6a9a8fd)
- **Scored files:** `src/poetry/utils/helpers.py`, `src/poetry/installation/executor.py`, `src/poetry/packages/direct_origin.py`, `src/poetry/repositories/http_repository.py`, `src/poetry/utils/download.py`
- **Gain of the merged pull request on this task's workload:** 2.10x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
