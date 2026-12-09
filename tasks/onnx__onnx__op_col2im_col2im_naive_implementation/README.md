# onnx/onnx: run time of `col2im_naive_implementation`

Improve the run time (lower is better) of the code in `onnx/reference/ops/op_col2im.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [onnx/onnx](https://github.com/onnx/onnx)
- **Original pull request:** [#8736](https://github.com/onnx/onnx/pull/8736): perf(reference): use slice adds in col2im, 7.2x faster ConvTranspose
- **Base commit:** [`0a2531031579`](https://github.com/onnx/onnx/commit/0a253103157926201618657bdc40d8c3c7fc756a)
- **Scored files:** `onnx/reference/ops/op_col2im.py`
- **Functions the pull request changed** (a hint): `col2im_naive_implementation`, `_col2im_shape_check`
- **Gain of the merged pull request on this task's workload:** 7.17x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`, `NOTICE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
