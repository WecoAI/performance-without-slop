# Natooz/MidiTok: run time of `BEAT._score_to_tokens`

Improve the run time (lower is better) of the code in `src/miditok/tokenizations/beat.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Natooz/MidiTok](https://github.com/Natooz/MidiTok)
- **Original pull request:** [#294](https://github.com/Natooz/MidiTok/pull/294): perf(beat): batch pitch calculations -- 48% less round-trip time
- **Base commit:** [`6e23fcaa60cd`](https://github.com/Natooz/MidiTok/commit/6e23fcaa60cddd84b8a0b00a94106c26df168820)
- **Scored files:** `src/miditok/tokenizations/beat.py`
- **Functions the pull request changed** (a hint): `BEAT._score_to_tokens`
- **Gain of the merged pull request on this task's workload:** 1.81x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
