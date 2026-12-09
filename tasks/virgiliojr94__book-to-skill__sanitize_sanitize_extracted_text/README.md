# virgiliojr94/book-to-skill: run time of `sanitize_extracted_text`

Improve the run time (lower is better) of the code in `book_to_skill/sanitize.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [virgiliojr94/book-to-skill](https://github.com/virgiliojr94/book-to-skill)
- **Original pull request:** [#304](https://github.com/virgiliojr94/book-to-skill/pull/304): perf(sanitize): deduplicate Unicode checks -- 50% less extraction time
- **Base commit:** [`a24e62f4d8ca`](https://github.com/virgiliojr94/book-to-skill/commit/a24e62f4d8caf2ee433f6e48d9073800f56f906e)
- **Scored files:** `book_to_skill/sanitize.py`
- **Functions the pull request changed** (a hint): `sanitize_extracted_text`, `is_invisible_codepoint`, `fold_cjk_radicals`
- **Gain of the merged pull request on this task's workload:** 2.00x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE.md`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
