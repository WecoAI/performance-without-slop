# YusufB5/ASCILINE: run time of `_rle_encode`

Improve the run time (lower is better) of the code in `codec.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [YusufB5/ASCILINE](https://github.com/YusufB5/ASCILINE)
- **Original pull request:** [#82](https://github.com/YusufB5/ASCILINE/pull/82): perf(codec): 1.54x faster _rle_encode full-frame RLE (encode_frame wall)
- **Base commit:** [`c9d83f92c61d`](https://github.com/YusufB5/ASCILINE/commit/c9d83f92c61d7565c837f9f94e640bc30c91e1c0)
- **Scored files:** `codec.py`
- **Functions the pull request changed** (a hint): `_rle_encode`
- **Gain of the merged pull request on this task's workload:** 1.54x
- **Task sets:** `pws-full`
- **Licence:** AGPL-3.0-or-later AND MIT. The project's licence files are in this folder (`LICENSE`, `LICENSE-AGPL`, `LICENSE-MIT`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
