# verygoodplugins/automem: run time of `validate_entity_slug`

Improve the run time (lower is better) of the code in `automem/utils/entity_quality.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [verygoodplugins/automem](https://github.com/verygoodplugins/automem)
- **Original pull request:** [#274](https://github.com/verygoodplugins/automem/pull/274): perf(entity_quality): 2x faster validate_entity_slug for repair plans
- **Base commit:** [`fe0d5c374f1d`](https://github.com/verygoodplugins/automem/commit/fe0d5c374f1da65d30aaa9311e24647284d22793)
- **Scored files:** `automem/utils/entity_quality.py`
- **Functions the pull request changed** (a hint): `validate_entity_slug`, `validate_entity_tag`, `_tokens`, `_canonicalize_slug`, `_looks_like_unicode_escape_slug`, `_contains_unicode_escape_token`, `_looks_like_duration_or_count_slug`, `_looks_like_action_status_slug`, `_looks_like_abstract_singleton_slug`, `_looks_like_generated_fragment_slug`, `_looks_like_markdown_or_code_fragment`, `_looks_like_generated_phrase_slug`, `_has_internal_camelcase`, `_looks_tool_or_org_like`, `_has_person_name_shape`
- **Gain of the merged pull request on this task's workload:** 1.98x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** hard
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
