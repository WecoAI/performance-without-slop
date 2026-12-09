# ikalchev/HAP-python: run time of `is_allowed_sender`

Improve the run time (lower is better) of the code in `pyhap/camera_talkback.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ikalchev/HAP-python](https://github.com/ikalchev/HAP-python)
- **Original pull request:** [#529](https://github.com/ikalchev/HAP-python/pull/529): perf(camera_talkback): 43x faster is_allowed_sender on IPv4/IPv6 mismatch
- **Base commit:** [`3a2c7641e2fd`](https://github.com/ikalchev/HAP-python/commit/3a2c7641e2fdcf09b3b58f1e4f52d05811a326e1)
- **Scored files:** `pyhap/camera_talkback.py`
- **Functions the pull request changed** (a hint): `is_allowed_sender`
- **Gain of the merged pull request on this task's workload:** 10.78x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
