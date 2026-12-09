# Valen-Team/Valen: run time of `Compiler._compile_shared`

Improve the run time (lower is better) of the code in `valen/data/compilers/qwen.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Valen-Team/Valen](https://github.com/Valen-Team/Valen)
- **Original pull request:** [#43](https://github.com/Valen-Team/Valen/pull/43): perf(qwen): speed up shared compilation -- 9.1% less time
- **Base commit:** [`e47eb2b5e6af`](https://github.com/Valen-Team/Valen/commit/e47eb2b5e6af9d1c5b86f72bbac7fafcc31c8373)
- **Scored files:** `valen/data/compilers/qwen.py`
- **Functions the pull request changed** (a hint): `Compiler._compile_shared`
- **Gain of the merged pull request on this task's workload:** 1.10x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
