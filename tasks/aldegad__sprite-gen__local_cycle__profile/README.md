# aldegad/sprite-gen: run time of `_profile`

Improve the run time (lower is better) of the code in `sprite_gen/video/local_cycle.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [aldegad/sprite-gen](https://github.com/aldegad/sprite-gen)
- **Original pull request:** [#168](https://github.com/aldegad/sprite-gen/pull/168): perf(local_cycle): 2.7x faster _profile lag means (walk-steps detect)
- **Base commit:** [`4f5ccd55c7cf`](https://github.com/aldegad/sprite-gen/commit/4f5ccd55c7cf06685a41f954acc1e476b7772ece)
- **Scored files:** `sprite_gen/video/local_cycle.py`
- **Functions the pull request changed** (a hint): `_profile`
- **Gain of the merged pull request on this task's workload:** 2.69x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
