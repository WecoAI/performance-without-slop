# aldegad/sprite-gen: run time of `Reading._scenario`

Improve the run time (lower is better) of the code in `sprite_gen/video/crossings.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [aldegad/sprite-gen](https://github.com/aldegad/sprite-gen)
- **Original pull request:** [#169](https://github.com/aldegad/sprite-gen/pull/169): perf(crossings): 2x faster Reading._scenario (walk-steps 110 -> 55 ms)
- **Base commit:** [`4f5ccd55c7cf`](https://github.com/aldegad/sprite-gen/commit/4f5ccd55c7cf06685a41f954acc1e476b7772ece)
- **Scored files:** `sprite_gen/video/crossings.py`
- **Functions the pull request changed** (a hint): `Reading._scenario`, `_phi`
- **Gain of the merged pull request on this task's workload:** 1.93x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
