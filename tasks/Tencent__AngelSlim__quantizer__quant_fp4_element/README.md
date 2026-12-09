# Tencent/AngelSlim: run time of `_quant_fp4_element`

Improve the run time (lower is better) of the code in `angelslim/compressor/qat/modules/quantizer.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [Tencent/AngelSlim](https://github.com/Tencent/AngelSlim)
- **Original pull request:** [#399](https://github.com/Tencent/AngelSlim/pull/399): perf(nvfp4): reuse quantization buffers -- 23.2% less time
- **Base commit:** [`eb4f5d6d77d6`](https://github.com/Tencent/AngelSlim/commit/eb4f5d6d77d6b0f671057b35f197f24a6b4312ef)
- **Scored files:** `angelslim/compressor/qat/modules/quantizer.py`
- **Functions the pull request changed** (a hint): `_quant_fp4_element`
- **Gain of the merged pull request on this task's workload:** 1.12x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
