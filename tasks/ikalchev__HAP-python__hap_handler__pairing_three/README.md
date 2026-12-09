# ikalchev/HAP-python: run time of `HAPServerHandler._pairing_three`

Improve the run time (lower is better) of the code in `pyhap/hap_handler.py`, `pyhap/util.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ikalchev/HAP-python](https://github.com/ikalchev/HAP-python)
- **Original pull request:** [#505](https://github.com/ikalchev/HAP-python/pull/505): perf(pairing): speed up key conversion -- 39% less runtime
- **Base commit:** [`b3a1a8788210`](https://github.com/ikalchev/HAP-python/commit/b3a1a8788210fab11adf7c8520ac0f00cd532f4d)
- **Scored files:** `pyhap/hap_handler.py`, `pyhap/util.py`
- **Functions the pull request changed** (a hint): `HAPServerHandler._pairing_three`, `long_to_bytes`
- **Gain of the merged pull request on this task's workload:** 1.18x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
