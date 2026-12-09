# kydlikebtc/awesome-jev: run time of `validate`

Improve the run time (lower is better) of the code in `scripts/lint.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [kydlikebtc/awesome-jev](https://github.com/kydlikebtc/awesome-jev)
- **Original pull request:** [#77](https://github.com/kydlikebtc/awesome-jev/pull/77): perf(lint): 1.9x faster validate() on catalog rows (109 ms -> 57 ms)
- **Base commit:** [`0a04e4dd4de9`](https://github.com/kydlikebtc/awesome-jev/commit/0a04e4dd4de9392beb836008ee3254cf3474ad12)
- **Scored files:** `scripts/lint.py`
- **Functions the pull request changed** (a hint): `validate`, `type_ok`
- **Gain of the merged pull request on this task's workload:** 1.91x
- **Task sets:** `pws-full`
- **Licence:** MIT AND CC0-1.0. The project's licence files are in this folder (`LICENSE`, `LICENSE-CC0`, `LICENSE-MIT`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
