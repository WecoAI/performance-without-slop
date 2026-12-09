# chenxiachan/textfold: run time of `normalize`

Improve the run time (lower is better) of the code in `textfold/semantic.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [chenxiachan/textfold](https://github.com/chenxiachan/textfold)
- **Original pull request:** [#118](https://github.com/chenxiachan/textfold/pull/118): perf(semantic): normalize 28.7% faster with fewer bs4 tree walks
- **Base commit:** [`a2eea4cc046b`](https://github.com/chenxiachan/textfold/commit/a2eea4cc046be14d6f58ebd66dad780dcae73182)
- **Scored files:** `textfold/semantic.py`
- **Functions the pull request changed** (a hint): `normalize`, `_ours`, `_sanitize`, `_diagrams`, `_keep_classes`, `_math`, `_footnotes`, `_caption`, `_sibling`, `_lone_img`, `_loose_images`, `_images`, `_unfold_tables`, `_tables`, `_wrap_inline`, `_lists`, `_flow`, `_split_p`, `slug`, `_sections`, `_bibliography`
- **Gain of the merged pull request on this task's workload:** 1.42x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
