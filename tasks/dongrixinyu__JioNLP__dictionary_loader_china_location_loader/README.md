# dongrixinyu/JioNLP: run time of `china_location_loader`

Improve the run time (lower is better) of the code in `jionlp/dictionary/dictionary_loader.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [dongrixinyu/JioNLP](https://github.com/dongrixinyu/JioNLP)
- **Original pull request:** [#320](https://github.com/dongrixinyu/JioNLP/pull/320): perf(location): 1.6x faster china_location_loader (location parser test)
- **Base commit:** [`13de3f2fdad7`](https://github.com/dongrixinyu/JioNLP/commit/13de3f2fdad7d6deacfedd559674b6bfa1fc508b)
- **Scored files:** `jionlp/dictionary/dictionary_loader.py`
- **Functions the pull request changed** (a hint): `china_location_loader`
- **Gain of the merged pull request on this task's workload:** 1.60x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
