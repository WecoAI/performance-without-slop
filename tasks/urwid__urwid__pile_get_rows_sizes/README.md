# urwid/urwid: run time of `Pile.get_rows_sizes`

Improve the run time (lower is better) of the code in `urwid/widget/pile.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [urwid/urwid](https://github.com/urwid/urwid)
- **Original pull request:** [#1574](https://github.com/urwid/urwid/pull/1574): perf(Pile): 1.3x faster get_rows_sizes with 0-high rows (test_listbox)
- **Base commit:** [`a160c3cbfd90`](https://github.com/urwid/urwid/commit/a160c3cbfd909535c1801b023186d4a07b0ac112)
- **Scored files:** `urwid/widget/pile.py`
- **Functions the pull request changed** (a hint): `Pile.get_rows_sizes`, `Pile._get_flow_rows_sizes`, `Pile._get_box_rows_sizes`, `Pile._get_fixed_rows_sizes`
- **Gain of the merged pull request on this task's workload:** 1.41x
- **Task sets:** `pws-full`
- **Licence:** LGPL-2.1. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
