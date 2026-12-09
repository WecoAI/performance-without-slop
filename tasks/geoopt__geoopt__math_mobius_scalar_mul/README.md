# geoopt/geoopt: run time of `mobius_scalar_mul`

Improve the run time (lower is better) of the code in `geoopt/manifolds/stereographic/math.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [geoopt/geoopt](https://github.com/geoopt/geoopt)
- **Original pull request:** [#281](https://github.com/geoopt/geoopt/pull/281): perf(stereographic): 17% faster mobius_scalar_mul forward+backward
- **Base commit:** [`d2c542d7a3ec`](https://github.com/geoopt/geoopt/commit/d2c542d7a3ec2057a4f1dbb8862ba371ca8eb386)
- **Scored files:** `geoopt/manifolds/stereographic/math.py`
- **Functions the pull request changed** (a hint): `mobius_scalar_mul`, `_mobius_scalar_mul`
- **Gain of the merged pull request on this task's workload:** 1.21x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
