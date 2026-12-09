# dongrixinyu/JioNLP: run time of `LocationParser.get_candidates`

Improve the run time (lower is better) of the code in `jionlp/gadget/location_parser.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [dongrixinyu/JioNLP](https://github.com/dongrixinyu/JioNLP)
- **Original pull request:** [#321](https://github.com/dongrixinyu/JioNLP/pull/321): perf(location): reuse name matches -- 36.6% less parsing time
- **Base commit:** [`58128b2d6149`](https://github.com/dongrixinyu/JioNLP/commit/58128b2d6149e874b8614ef94811fa9d4916b2fa)
- **Scored files:** `jionlp/gadget/location_parser.py`
- **Functions the pull request changed** (a hint): `LocationParser.get_candidates`
- **Gain of the merged pull request on this task's workload:** 1.58x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
