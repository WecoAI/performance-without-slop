# ikalchev/HAP-python: number of allocations of `encode`

Improve the number of allocations (lower is better) of the code in `pyhap/hds_protocol.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ikalchev/HAP-python](https://github.com/ikalchev/HAP-python)
- **Original pull request:** [#552](https://github.com/ikalchev/HAP-python/pull/552): perf(hds_protocol): 62% fewer allocations in encode (one shared buffer)
- **Base commit:** [`b63caf14cdc7`](https://github.com/ikalchev/HAP-python/commit/b63caf14cdc75f5cc88846562d371ec822a29334)
- **Scored files:** `pyhap/hds_protocol.py`
- **Functions the pull request changed** (a hint): `encode`, `_encode_int`, `_encode_length_prefixed`
- **Gain of the merged pull request on this task's workload:** 2.35x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
