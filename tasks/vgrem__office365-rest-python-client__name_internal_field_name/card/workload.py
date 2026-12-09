"""Workload for vgrem/office365-rest-python-client::internal_field_name.

Mirrors tests/unit/test_data_pipeline.py::test_internal_field_name_sanitizes_and_avoids_reserved_titles
and the dataframe/CSV import path: ``List.import_records`` hands each SAFE_PAGE_SIZE chunk to
``records_from_dataframe(chunk, key_fn=internal_field_name)``, which renames every cell key.
"""
import hashlib
import random

TARGET_MODULES = ["office365.sharepoint.fields.name"]   # diagnostic only

_ROWS = 2000
_COLUMNS = (
    "Title", "Name", "Q3 Revenue (USD)", "Owner / Name", "Status", "Due Date", "Customer E-mail",
    "Region-East", "Cost Center #", "Project Code", "Priority", "Percent Complete", "Assigned To",
    "Start Date", "Category", "Department", "External Id", "Notes", "Approval Status", "Fiscal Year",
    "Vendor Name", "PO Number", "Site URL", "Created By", "Modified",
)
# Extra names exercising edge cases (unicode word chars, reserved titles in other cases, empties).
_EXTRA = ("", " ", "ID", "id", "CONTENTTYPE", "Content Type", "File-Leaf-Ref", "Ümlaut Spalte",
          "日本語 列", "tab\tsep", "new\nline", "a__b", "_", "Version", "perMask", "x.y.z", "100%")


class _Frame:
    """Duck-typed DataFrame chunk: records_from_dataframe only needs to_dict('records')."""

    def __init__(self, rows):
        self._rows = rows

    def to_dict(self, orient):
        assert orient == "records"
        return [dict(r) for r in self._rows]


def setup():
    global records_from_dataframe, internal_field_name, is_reserved_field_title
    from office365.runtime.converters.dataframe import records_from_dataframe
    from office365.sharepoint.fields.name import internal_field_name, is_reserved_field_title
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    cols = list(_COLUMNS) + list(r.sample(_EXTRA, 5))
    r.shuffle(cols)
    rows = []
    for i in range(_ROWS):
        rows.append({c: (float("nan") if r.random() < 0.05 else i) for c in cols})
    return {"frame": _Frame(rows), "names": list(_COLUMNS) + list(_EXTRA)}


def run(inputs):
    records = records_from_dataframe(inputs["frame"], key_fn=internal_field_name)
    direct = []
    for n in inputs["names"]:
        try:
            direct.append(("ok", internal_field_name(n), is_reserved_field_title(n)))
        except Exception as e:  # pragma: no cover
            direct.append(("err", type(e).__name__, str(e)))
    return records, direct


def normalize(out):
    # The records are large; digest their exact repr (key types/order, values) to keep
    # post-run serialization small, and keep the first record plus the per-name results verbatim.
    records, direct = out
    return {
        "n_records": len(records),
        "records_sha256": hashlib.sha256(repr(records).encode("utf-8", "surrogatepass")).hexdigest(),
        "first": [[type(k).__name__, k, repr(v)] for k, v in records[0].items()] if records else None,
        "direct": [list(d) for d in direct],
    }
