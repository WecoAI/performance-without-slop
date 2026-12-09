# infer-actively/pymdp: run time of `*`

Improve the run time (lower is better) of the code in `pymdp/legacy/maths.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [infer-actively/pymdp](https://github.com/infer-actively/pymdp)
- **Original pull request:** [#462](https://github.com/infer-actively/pymdp/pull/462): perf(maths): speed up spm_MDP_G -- 49.9% faster policy evaluation
- **Base commit:** [`c8be101c75b9`](https://github.com/infer-actively/pymdp/commit/c8be101c75b9531813de5e6b1b7141ea633a29e7)
- **Scored files:** `pymdp/legacy/maths.py`
- **Functions the pull request changed** (a hint): `*`
- **Gain of the merged pull request on this task's workload:** 2.04x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
