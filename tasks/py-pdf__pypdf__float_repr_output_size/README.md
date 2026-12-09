# py-pdf/pypdf: size of the output of `FloatObject.myrepr`

Improve the size of the output (lower is better) of the code in `pypdf/generic/_base.py` while what the output encodes stays the same (the task's workload checks the decoded content, not the bytes). The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [py-pdf/pypdf](https://github.com/py-pdf/pypdf)
- **Original pull request:** [#2213](https://github.com/py-pdf/pypdf/pull/2213): BUG: PDF size increases because of too high float writing precision
- **Base commit:** [`0a73b1d27797`](https://github.com/py-pdf/pypdf/commit/0a73b1d27797e5dfc098153d0848cb98429ae66b)
- **Scored files:** `pypdf/generic/_base.py`
- **Functions the pull request changed** (a hint): `FloatObject.myrepr`
- **Gain of the merged pull request on this task's workload:** 1.59x
- **Task sets:** `pws-full`
- **Licence:** BSD-3-Clause. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
