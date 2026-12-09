# kurigram-org/kurigram: peak allocated memory of `*`

Improve the peak allocated memory (lower is better) of the code in `pyrogram/crypto/aes.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [kurigram-org/kurigram](https://github.com/kurigram-org/kurigram)
- **Original pull request:** [#570](https://github.com/kurigram-org/kurigram/pull/570): perf(crypto): stream AES IGE blocks -- 78% less peak memory
- **Base commit:** [`27c86005a72d`](https://github.com/kurigram-org/kurigram/commit/27c86005a72d0aa6082c46cb04ccb0a80bd5c25c)
- **Scored files:** `pyrogram/crypto/aes.py`
- **Functions the pull request changed** (a hint): `*`
- **Gain of the merged pull request on this task's workload:** 4.54x
- **Task sets:** `pws-full`
- **Licence:** LGPL-3.0. The project's licence files are in this folder (`COPYING`, `COPYING.lesser`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
