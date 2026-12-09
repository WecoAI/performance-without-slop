# smittix/intercept: run time of `MorseDecoder.process_block`

Improve the run time (lower is better) of the code in `utils/morse.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#426](https://github.com/smittix/intercept/pull/426): perf(morse): process_block 2.1x faster on a 60 s CW recording
- **Base commit:** [`947d7eff14dc`](https://github.com/smittix/intercept/commit/947d7eff14dc948416559de13b26fa7771bd87d9)
- **Scored files:** `utils/morse.py`
- **Functions the pull request changed** (a hint): `MorseDecoder.process_block`, `GoertzelFilter.magnitude`
- **Gain of the merged pull request on this task's workload:** 1.50x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
