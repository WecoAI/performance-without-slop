# mocobeta/janome: run time of `Lattice.generate_dotfile`

Improve the run time (lower is better) of the code in `src/janome/lattice.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [mocobeta/janome](https://github.com/mocobeta/janome)
- **Original pull request:** [#153](https://github.com/mocobeta/janome/pull/153): perf(lattice): 9.6x faster generate_dotfile for tokenize(dotfile=...)
- **Base commit:** [`8555f69ae36a`](https://github.com/mocobeta/janome/commit/8555f69ae36a6c31b718ef72c34ebd81128ebde6)
- **Scored files:** `src/janome/lattice.py`
- **Functions the pull request changed** (a hint): `Lattice.generate_dotfile`
- **Gain of the merged pull request on this task's workload:** 9.51x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE.txt`, `NOTICE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
