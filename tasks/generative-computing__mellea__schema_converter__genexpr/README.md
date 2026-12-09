# generative-computing/mellea: run time of `json_schema_to_pydantic`

Improve the run time (lower is better) of the code in `cli/serve/schema_converter.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [generative-computing/mellea](https://github.com/generative-computing/mellea)
- **Original pull request:** [#1823](https://github.com/generative-computing/mellea/pull/1823): fix(cli): reject recursive $ref early -- 29.3 ms to 0.017 ms, 1770x faster
- **Base commit:** [`d7ce5c849e12`](https://github.com/generative-computing/mellea/commit/d7ce5c849e12625ada838fbce413d52ee79b995b)
- **Scored files:** `cli/serve/schema_converter.py`
- **Functions the pull request changed** (a hint): `json_schema_to_pydantic`
- **Gain of the merged pull request on this task's workload:** 4.29x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
