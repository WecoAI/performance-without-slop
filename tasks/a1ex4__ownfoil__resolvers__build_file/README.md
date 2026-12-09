# a1ex4/ownfoil: run time of `_build_file`

Improve the run time (lower is better) of the code in `app/gql/resolvers.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [a1ex4/ownfoil](https://github.com/a1ex4/ownfoil)
- **Original pull request:** [#399](https://github.com/a1ex4/ownfoil/pull/399): perf(gql): unpack file rows once in _build_file (2.2x faster files page)
- **Base commit:** [`a9ac7479f7b5`](https://github.com/a1ex4/ownfoil/commit/a9ac7479f7b54cd52731b24947ac0631cb77ba5f)
- **Scored files:** `app/gql/resolvers.py`
- **Functions the pull request changed** (a hint): `_build_file`, `_iso`
- **Gain of the merged pull request on this task's workload:** 2.15x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** AGPL-3.0. The project's licence files are in this folder (`LICENSE.md`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
