# vutran1710/PyrateLimiter: run time of `SQLiteBucket._peek_timestamp`

Improve the run time (lower is better) of the code in `pyrate_limiter/buckets/sqlite_bucket.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vutran1710/PyrateLimiter](https://github.com/vutran1710/PyrateLimiter)
- **Original pull request:** [#333](https://github.com/vutran1710/PyrateLimiter/pull/333): perf(sqlite): read timestamps from index -- 68.6% faster lookup
- **Base commit:** [`2bea783d5b19`](https://github.com/vutran1710/PyrateLimiter/commit/2bea783d5b1962758310db1497ee65c727b65761)
- **Scored files:** `pyrate_limiter/buckets/sqlite_bucket.py`
- **Functions the pull request changed** (a hint): `SQLiteBucket._peek_timestamp`
- **Gain of the merged pull request on this task's workload:** 1.98x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
