# ashuttl/linecast: run time of `char_widths`

Improve the run time (lower is better) of the code in `src/linecast/terminal/textwidth.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ashuttl/linecast](https://github.com/ashuttl/linecast)
- **Original pull request:** [#148](https://github.com/ashuttl/linecast/pull/148): perf(textwidth): char_widths 42% faster on the narrative wrap benchmark
- **Base commit:** [`e3a9c7369bab`](https://github.com/ashuttl/linecast/commit/e3a9c7369bab51330bee21aa98c8cb195bc05939)
- **Scored files:** `src/linecast/terminal/textwidth.py`
- **Functions the pull request changed** (a hint): `char_widths`, `char_width`, `_LINKERS`, `_VS16`, `_EMOJI_PLANE`, `_VISIBLE_FORMAT`
- **Gain of the merged pull request on this task's workload:** 1.72x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
