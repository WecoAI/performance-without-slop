# lhotse-speech/lhotse: memory in use of `AudioMixer.mixed_audio`

Improve the memory in use (lower is better) of the code in `lhotse/audio/mixer.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [lhotse-speech/lhotse](https://github.com/lhotse-speech/lhotse)
- **Original pull request:** [#1656](https://github.com/lhotse-speech/lhotse/pull/1656): perf(audio): broadcast mono tracks -- 49.9% less peak memory
- **Base commit:** [`3a4f0971f4f0`](https://github.com/lhotse-speech/lhotse/commit/3a4f0971f4f05c3d012e36b85097ddb5cb235c33)
- **Scored files:** `lhotse/audio/mixer.py`
- **Functions the pull request changed** (a hint): `AudioMixer.mixed_audio`
- **Gain of the merged pull request on this task's workload:** 2.00x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
