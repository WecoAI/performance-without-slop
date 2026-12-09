# theopolis/uefi-firmware-parser: throughput of `search_firmware_volumes`

Improve the throughput (higher is better) of the code in `uefi_firmware/utils.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [theopolis/uefi-firmware-parser](https://github.com/theopolis/uefi-firmware-parser)
- **Original pull request:** [#164](https://github.com/theopolis/uefi-firmware-parser/pull/164): perf(utils): scan '_FVH' magics with bytes.find -- 8.9x faster search
- **Base commit:** [`e9c8cb48585f`](https://github.com/theopolis/uefi-firmware-parser/commit/e9c8cb48585f988a52dc8720d44d8bf6295cf621)
- **Scored files:** `uefi_firmware/utils.py`
- **Functions the pull request changed** (a hint): `search_firmware_volumes`
- **Gain of the merged pull request on this task's workload:** 17.82x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
