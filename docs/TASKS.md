# Tasks

The 20 tasks of PWS:

| # | Project | Target (file: function) | Metric | Difficulty | Merged PR |
|---:|---|---|---|---|---|
| 1 | [machinewrapped/llm-subtrans](https://github.com/machinewrapped/llm-subtrans) | `PySubtrans/Transcription/WordAlignment.py`: `AlignWords` | run time | hard | [#549](https://github.com/machinewrapped/llm-subtrans/pull/549) |
| 2 | [graphql-python/graphql-core](https://github.com/graphql-python/graphql-core) | `src/graphql/pyutils/natural_compare.py`: `natural_comparison_key`, `_re_digits` | run time | hard | [#311](https://github.com/graphql-python/graphql-core/pull/311) |
| 3 | [a1ex4/ownfoil](https://github.com/a1ex4/ownfoil) | `app/gql/resolvers.py`: `_build_file`, `_iso` | run time | hard | [#399](https://github.com/a1ex4/ownfoil/pull/399) |
| 4 | [datajuicer/data-juicer](https://github.com/datajuicer/data-juicer) | `data_juicer/ops/mapper/expand_macro_mapper.py`: `ExpandMacroMapper` | run time | hard | [#1170](https://github.com/datajuicer/data-juicer/pull/1170) |
| 5 | [Unidata/netcdf4-python](https://github.com/Unidata/netcdf4-python) | `src/netCDF4/utils.py`: `_StartCountStride` | run time | hard | [#1524](https://github.com/Unidata/netcdf4-python/pull/1524) |
| 6 | [verygoodplugins/automem](https://github.com/verygoodplugins/automem) | `automem/utils/entity_quality.py`: `validate_entity_slug`, `validate_entity_tag`, `_tokens`, `_canonicalize_slug`, `_looks_like_unicode_escape_slug`, `_contains_unicode_escape_token`, `_looks_like_duration_or_count_slug`, `_looks_like_action_status_slug`, `_looks_like_abstract_singleton_slug`, `_looks_like_generated_fragment_slug`, `_looks_like_markdown_or_code_fragment`, `_looks_like_generated_phrase_slug`, `_has_internal_camelcase`, `_looks_tool_or_org_like`, `_has_person_name_shape` | run time | hard | [#274](https://github.com/verygoodplugins/automem/pull/274) |
| 7 | [theopolis/uefi-firmware-parser](https://github.com/theopolis/uefi-firmware-parser) | `uefi_firmware/utils.py`: `search_firmware_volumes` | throughput | hard | [#164](https://github.com/theopolis/uefi-firmware-parser/pull/164) |
| 8 | [ZFTurbo/Weighted-Boxes-Fusion](https://github.com/ZFTurbo/Weighted-Boxes-Fusion) | `ensemble_boxes/ensemble_boxes_nms.py`: `cpu_soft_nms_float` | run time | medium | [#79](https://github.com/ZFTurbo/Weighted-Boxes-Fusion/pull/79) |
| 9 | [omicverse/omicverse](https://github.com/omicverse/omicverse) | `omicverse/es/_aucell.py`: `_func_aucell`, `_auc`, `_validate_n_up` | run time | medium | [#1025](https://github.com/omicverse/omicverse/pull/1025) |
| 10 | [YusufB5/ASCILINE](https://github.com/YusufB5/ASCILINE) | `ascii_video_player2.py`: `HalfBlockMapper.convert_diff` | run time | medium | [#83](https://github.com/YusufB5/ASCILINE/pull/83) |
| 11 | [datalad/datalad](https://github.com/datalad/datalad) | `datalad/support/path.py`: `get_filtered_paths_` | run time | medium | [#7986](https://github.com/datalad/datalad/pull/7986) |
| 12 | [trailofbits/graphtage](https://github.com/trailofbits/graphtage) | `graphtage/batch_distance.py`: `_scan` | run time | medium | [#218](https://github.com/trailofbits/graphtage/pull/218) |
| 13 | [vgrem/office365-rest-python-client](https://github.com/vgrem/office365-rest-python-client) | `office365/runtime/client_object.py`: `ClientObject.get_property` | run time | medium | [#1078](https://github.com/vgrem/office365-rest-python-client/pull/1078) |
| 14 | [translate/translate](https://github.com/translate/translate) | `translate/filters/decoration.py`: `getnumbers` | run time | medium | [#6721](https://github.com/translate/translate/pull/6721) |
| 15 | [smittix/intercept](https://github.com/smittix/intercept) | `utils/subghz_inspect.py`: `envelope_columns` | peak memory | easy | [#443](https://github.com/smittix/intercept/pull/443) |
| 16 | [rndusr/stig](https://github.com/rndusr/stig) | `stig/utils/cliparser.py`: `_on_any_substr`, `_parse` | run time | easy | [#298](https://github.com/rndusr/stig/pull/298) |
| 17 | [maroba/findiff](https://github.com/maroba/findiff) | `findiff/findiff.py`: `_FinDiffBase.apply_to_array`, `_FinDiffBase.shift_slice`, `_FinDiffUniform._apply_central_coefs`, `_FinDiffUniform._apply_forward_coefs`, `_FinDiffUniform._apply_backward_coefs` | run time | easy | [#118](https://github.com/maroba/findiff/pull/118) |
| 18 | [opengeos/segment-geospatial](https://github.com/opengeos/segment-geospatial) | `samgeo/samgeo3.py`: `SamGeo3.save_masks`, `SamGeo3._score_at` | run time | easy | [#564](https://github.com/opengeos/segment-geospatial/pull/564) |
| 19 | [HKUDS/RAG-Anything](https://github.com/HKUDS/RAG-Anything) | `raganything/parser.py`: `Parser._text_to_content_blocks`, `Parser._markdown_image_matches` | run time | easy | [#448](https://github.com/HKUDS/RAG-Anything/pull/448) |
| 20 | [Tencent/AngelSlim](https://github.com/Tencent/AngelSlim) | `angelslim/compressor/sparsity/algorithms/minference/reference.py`: `_scatter_diagonals`, `vertical_and_slash_attention` | run time | easy | [#393](https://github.com/Tencent/AngelSlim/pull/393) |

Each task directory (`tasks/<slug>/`) holds:

- `task.json`: repository, base commit, merged PR and its gain (`merged_pr_gain_x`, see [SCORING.md](SCORING.md)), target files
  and the functions the merged PR changed (a hint, not a rule: any edit inside the target files is allowed), metric,
  evaluator, the project's licence, and `prepare` steps where the checkout needs a build;
- `card/`: the evaluator card, which is `card.json` (measurement settings), `workload.py` (inputs like the project's
  own use, fresh on every run, and the output check), `positive.patch` (the merged PR's change, the selftest's
  positive control; four tasks have none, one of them in PWS) and `FREEZE.json` (the control suite as it passed when the card was
  frozen, with the hashes it pins); some cards also have noise records or extra negative controls;
- `merged_pr.diff`: the merged PR, in the version the maintainers merged;
- `requirements.txt`: the task environment's packages;
- `README.md`: what the task is, with links to the project and the original pull request;
- the project's licence files (`LICENSE`, `COPYING`, `NOTICE` ...), copied unchanged from its base commit.

Task sets are listed in `tasksets.toml`. The table above is PWS; PWS-Full adds 125 tasks from
the same pool of merged PRs. Difficulty is given for these 20 only.

## Licences

Each task's `merged_pr.diff`, `card/positive.patch` and any other file taken from its project stay under
that project's licence (`licence` in `task.json`; the licence files are in the task's folder). Among them are GPL, LGPL and AGPL projects, and one project
(`edtechre/pybroker`, 3 tasks) under Apache-2.0 with the Commons Clause, which forbids selling the software. One task
was left out of PWS-Full because its project's licence (PolyForm Noncommercial) does not allow this use.

## Frozen files

The evaluators (`pws/evaluator/`) and every task's card (`tasks/<slug>/card/`) are frozen.
Each card's `FREEZE.json` records the control suite as it passed when the card was frozen and pins the hashes of the
evaluator and card files. Scores are comparable only
while these files stay unchanged, and the tests check that they do.
