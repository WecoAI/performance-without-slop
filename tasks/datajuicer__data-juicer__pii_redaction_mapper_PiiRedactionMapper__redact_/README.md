# datajuicer/data-juicer: run time of `PiiRedactionMapper._redact_text`

Improve the run time (lower is better) of the code in `data_juicer/ops/mapper/pii_redaction_mapper.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [datajuicer/data-juicer](https://github.com/datajuicer/data-juicer)
- **Original pull request:** [#1180](https://github.com/datajuicer/data-juicer/pull/1180): perf(mapper): skip impossible PII scans -- 38.3% faster
- **Base commit:** [`5f8df3e0ea46`](https://github.com/datajuicer/data-juicer/commit/5f8df3e0ea46c03fbbcd388a937dc1026f8dbd4d)
- **Scored files:** `data_juicer/ops/mapper/pii_redaction_mapper.py`
- **Functions the pull request changed** (a hint): `PiiRedactionMapper._redact_text`, `_compile_patterns`
- **Gain of the merged pull request on this task's workload:** 1.39x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
