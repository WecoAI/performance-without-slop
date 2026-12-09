# ZFTurbo/Weighted-Boxes-Fusion: run time of `cpu_soft_nms_float`

Improve the run time (lower is better) of the code in `ensemble_boxes/ensemble_boxes_nms.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ZFTurbo/Weighted-Boxes-Fusion](https://github.com/ZFTurbo/Weighted-Boxes-Fusion)
- **Original pull request:** [#79](https://github.com/ZFTurbo/Weighted-Boxes-Fusion/pull/79): perf(soft-nms): reuse array buffers -- 23.7% less time
- **Base commit:** [`9ac1e7c28de1`](https://github.com/ZFTurbo/Weighted-Boxes-Fusion/commit/9ac1e7c28de1ab36962d9321c06b2ad4b0441b9c)
- **Scored files:** `ensemble_boxes/ensemble_boxes_nms.py`
- **Functions the pull request changed** (a hint): `cpu_soft_nms_float`
- **Gain of the merged pull request on this task's workload:** 1.36x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
