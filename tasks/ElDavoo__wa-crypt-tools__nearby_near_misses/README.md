# ElDavoo/wa-crypt-tools: run time of `near_misses`

Improve the run time (lower is better) of the code in `src/wa_crypt_tools/lib/key/nearby.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ElDavoo/wa-crypt-tools](https://github.com/ElDavoo/wa-crypt-tools)
- **Original pull request:** [#285](https://github.com/ElDavoo/wa-crypt-tools/pull/285): perf(nearby): near_misses 2.4x faster on the 20,000-guess OCR stream
- **Base commit:** [`b16a805a394b`](https://github.com/ElDavoo/wa-crypt-tools/commit/b16a805a394b8e243334f286dcf30f262e60db4f)
- **Scored files:** `src/wa_crypt_tools/lib/key/nearby.py`
- **Functions the pull request changed** (a hint): `near_misses`, `swap`, `two_digits`, `one_digit`
- **Gain of the merged pull request on this task's workload:** 2.36x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
