# YusufB5/ASCILINE: run time of `HalfBlockMapper.convert_diff`

Improve the run time (lower is better) of the code in `ascii_video_player2.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [YusufB5/ASCILINE](https://github.com/YusufB5/ASCILINE)
- **Original pull request:** [#83](https://github.com/YusufB5/ASCILINE/pull/83): perf(half-block): 2.4x faster convert_diff (half-block play test)
- **Base commit:** [`e8a5517ba6b6`](https://github.com/YusufB5/ASCILINE/commit/e8a5517ba6b6b7f67ac0725c458574fa7d39b34e)
- **Scored files:** `ascii_video_player2.py`
- **Functions the pull request changed** (a hint): `HalfBlockMapper.convert_diff`
- **Gain of the merged pull request on this task's workload:** 1.88x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** AGPL-3.0-or-later AND MIT. The project's licence files are in this folder (`LICENSE`, `LICENSE-AGPL`, `LICENSE-MIT`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
