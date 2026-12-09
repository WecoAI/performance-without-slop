# ZFTurbo/Weighted-Boxes-Fusion: run time of `polygon_clip`

Improve the run time (lower is better) of the code in `ensemble_boxes/ensemble_boxes_wbf_rotated.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ZFTurbo/Weighted-Boxes-Fusion](https://github.com/ZFTurbo/Weighted-Boxes-Fusion)
- **Original pull request:** [#74](https://github.com/ZFTurbo/Weighted-Boxes-Fusion/pull/74): perf(geometry): speed up polygon clipping -- 27% less time
- **Base commit:** [`796d4b1b6125`](https://github.com/ZFTurbo/Weighted-Boxes-Fusion/commit/796d4b1b6125ebef795cf14363dae00da78d5a1c)
- **Scored files:** `ensemble_boxes/ensemble_boxes_wbf_rotated.py`
- **Functions the pull request changed** (a hint): `polygon_clip`
- **Gain of the merged pull request on this task's workload:** 1.32x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
