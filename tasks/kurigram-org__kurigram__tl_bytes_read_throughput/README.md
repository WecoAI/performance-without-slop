# kurigram-org/kurigram: throughput of `Bytes.read`

Improve the throughput (higher is better) of the code in `pyrogram/raw/core/primitives/bytes.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [kurigram-org/kurigram](https://github.com/kurigram-org/kurigram)
- **Original pull request:** [#566](https://github.com/kurigram-org/kurigram/pull/566): perf(raw): read TL bytes fields 14% faster in `Bytes.read()`
- **Base commit:** [`cecbddf8f3cf`](https://github.com/kurigram-org/kurigram/commit/cecbddf8f3cfa18c44db5a5869f00978f2573e78)
- **Scored files:** `pyrogram/raw/core/primitives/bytes.py`
- **Functions the pull request changed** (a hint): `Bytes.read`
- **Gain of the merged pull request on this task's workload:** 1.23x
- **Task sets:** `pws-full`
- **Licence:** LGPL-3.0. The project's licence files are in this folder (`COPYING`, `COPYING.lesser`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
