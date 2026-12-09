# Blaizzy/mlx-audio: run time of `write`

Improve the run time (lower is better) of the code in `mlx_audio/audio_io.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Blaizzy/mlx-audio](https://github.com/Blaizzy/mlx-audio)
- **Original pull request:** [#1083](https://github.com/Blaizzy/mlx-audio/pull/1083): perf(audio_io): bulk PCM conversion -- 28% less round-trip time
- **Base commit:** [`f6d5da9626bc`](https://github.com/Blaizzy/mlx-audio/commit/f6d5da9626bcdc5be6eccb3e7b79648548dd1b22)
- **Scored files:** `mlx_audio/audio_io.py`
- **Functions the pull request changed** (a hint): `write`
- **Gain of the merged pull request on this task's workload:** 1.39x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
