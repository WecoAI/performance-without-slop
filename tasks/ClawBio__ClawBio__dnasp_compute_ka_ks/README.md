# ClawBio/ClawBio: run time of `compute_ka_ks`

Improve the run time (lower is better) of the code in `skills/dnasp/dnasp.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [ClawBio/ClawBio](https://github.com/ClawBio/ClawBio)
- **Original pull request:** [#734](https://github.com/ClawBio/ClawBio/pull/734): perf(dnasp): reuse codons in compute_ka_ks -- 2.2x faster analysis bench
- **Base commit:** [`0dd6838830f8`](https://github.com/ClawBio/ClawBio/commit/0dd6838830f81842ece8a2e7c9af4b809be21f61)
- **Scored files:** `skills/dnasp/dnasp.py`
- **Functions the pull request changed** (a hint): `compute_ka_ks`, `_classify_codon_pair`, `_count_syn_sites_codon`
- **Gain of the merged pull request on this task's workload:** 2.23x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
