# opengeos/segment-geospatial: run time of `SamGeo3.save_masks`

Improve the run time (lower is better) of the code in `samgeo/samgeo3.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [opengeos/segment-geospatial](https://github.com/opengeos/segment-geospatial)
- **Original pull request:** [#564](https://github.com/opengeos/segment-geospatial/pull/564): perf(samgeo3): 3.3x faster SamGeo3.save_masks (0.30 wall-time ratio)
- **Base commit:** [`0d7a4ac1b3f6`](https://github.com/opengeos/segment-geospatial/commit/0d7a4ac1b3f6afe1970ee0ae5c11ba1da6bbb49e)
- **Scored files:** `samgeo/samgeo3.py`
- **Functions the pull request changed** (a hint): `SamGeo3.save_masks`, `SamGeo3._score_at`
- **Gain of the merged pull request on this task's workload:** 3.57x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** easy
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
