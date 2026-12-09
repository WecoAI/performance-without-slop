"""Workload for vgrem/office365-rest-python-client::coerce_records.

Mirrors tests/unit/test_data_pipeline.py (TestCsvRecords, TestImportPipeline::test_from_csv_queues_creates):
CSV/JSON user records are normalized by ``coerce_records`` before ``from_csv``/``queue_records``
turn them into entities. The main block is a bulk directory-user import (declared columns, a
``passwordProfile/...`` dotted header, a ``"; "``-joined ``businessPhones`` collection, and the
``id``/``@odata.type`` cells an export leaves behind). Smaller side cases cover unknown columns
(warnings), ``None`` cells, ``coerce`` converters, ``allow_unknown`` (SharePoint list items),
heterogeneous header sets/orders and the bad-``coerce`` error.
"""
import hashlib
import io
import random
import warnings

TARGET_MODULES = ["office365.runtime.converters.csv_reader"]  # diagnostic only

_FIRST = ["Jordan", "Alex", "Sam", "Taylor", "Morgan", "Casey"]
_CITIES = ["Redmond", "Seattle", "Oslo", "Berlin", "Lyon"]


def setup():
    global coerce_records, read_csv_records, User, ListItem
    from office365.directory.users.user import User
    from office365.runtime.converters.csv_reader import coerce_records, read_csv_records
    from office365.sharepoint.listitems.listitem import ListItem

    run(make_inputs(0, split="dev"))


def _user_row(r, i):
    return {
        "userPrincipalName": f"user{i}@contoso.com",
        "givenName": r.choice(_FIRST),
        "displayName": f"{r.choice(_FIRST)} {i}",
        "accountEnabled": r.choice(["True", "False"]),
        "officeLocation": "Seattle",
        "jobTitle": "Engineer",
        "department": "Retail",
        "city": r.choice(_CITIES),
        "mobilePhone": "+1-555-0199",
        "companyName": "Contoso",
        "usageLocation": "US",
        "passwordProfile/password": f"S3cret!{i}",
        "passwordProfile/forceChangePasswordNextSignIn": "True",
        "businessPhones": "; ".join(f"+1-555-{r.randint(100, 999):04d}" for _ in range(r.randint(1, 3))),
        "id": str(i),
        "@odata.type": "#microsoft.graph.user",
    }


def _csv_text(rows):
    cols = list(rows[0])
    lines = [",".join(cols)]
    for row in rows:
        lines.append(",".join(row.get(c, "") for c in cols))
    return "\n".join(lines) + "\n"


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    cases = []
    # 1. bulk import, JSON-shaped records (same header set on every row)
    cases.append(("bulk_json", "user", [_user_row(r, i) for i in range(600)], {}))
    # 2. the same through read_csv_records (empty cells dropped -> per-row header sets differ)
    rows = [_user_row(r, i) for i in range(600, 1000)]
    for row in rows:
        if r.random() < 0.2:
            row["city"] = ""
        if r.random() < 0.1:
            row["businessPhones"] = ""
    cases.append(("bulk_csv", "user", ("csv", _csv_text(rows)), {}))
    # 3. heterogeneous rows: shuffled key order, None cells, already-split collections, unknown columns
    het = []
    for i in range(300):
        row = _user_row(r, 2000 + i)
        if r.random() < 0.3:
            row["businessPhones"] = ["+1-555-0001", "+1-555-0002"]
        if r.random() < 0.2:
            row["jobTitle"] = None
        if r.random() < 0.15:
            row["noSuchColumn"] = "x"
        if r.random() < 0.1:
            row["noSuchNav/child"] = "y"
        if r.random() < 0.1:
            row["@odata.etag"] = 'W/"1"'
        if r.random() < 0.1:
            row["otherMails"] = "a@x.com; b@x.com"
        if r.random() < 0.1:
            row["passwordProfile/password"] = None
        items = list(row.items())
        r.shuffle(items)
        het.append(dict(items))
    cases.append(("heterogeneous", "user", het, {}))
    # 4. converters (record keys, dotted ones included)
    conv = [_user_row(r, 3000 + i) for i in range(300)]
    for row in conv:
        row["employeeId"] = str(r.randint(1, 10_000))
    cases.append(
        (
            "coerce",
            "user",
            conv,
            {"coerce": {"accountEnabled": "bool", "passwordProfile/forceChangePasswordNextSignIn": "bool", "employeeId": int}},
        )
    )
    # 5. schema-flexible target (SharePoint list items)
    li = []
    for i in range(300):
        li.append(
            {
                "Title": f"row {i}",
                "CustomColumn": str(r.randint(0, 99)),
                "Tags": "a; b; c",
                "Lookup/Id": str(i),
                "Nested/a/b": "deep",
                "id": str(i),
                "@odata.etag": "x",
                "Empty": None,
            }
        )
    cases.append(("allow_unknown", "listitem", li, {"allow_unknown": True}))
    # 6. a coerce key the type does not declare
    cases.append(("bad_coerce", "user", [_user_row(r, 9)], {"coerce": {"noSuchColumn": "int"}}))
    return cases


def run(inputs):
    types = {"user": User, "listitem": ListItem}
    out = []
    for name, tname, records, kwargs in inputs:
        if isinstance(records, tuple):
            records = read_csv_records(io.StringIO(records[1]))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                res = ("ok", coerce_records(types[tname], records, **kwargs))
            except Exception as exc:  # noqa: BLE001
                res = ("err", type(exc).__name__, str(exc))
        out.append((name, res, [(w.category.__name__, str(w.message), w.lineno) for w in caught]))
    return out


def normalize(out):
    """repr() pins values, container kinds, bool/str/int and key order exactly; the digest keeps it small."""
    result = []
    for name, res, caught in out:
        if res[0] == "ok":
            records = res[1]
            text = repr(records)
            body = [
                "ok",
                type(records).__name__,
                len(records),
                hashlib.sha256(text.encode()).hexdigest(),
                sorted({type(rec).__qualname__ for rec in records}),
                [repr(rec) for rec in records[:3]],
            ]
        else:
            body = list(res)
        result.append([name, body, [list(w) for w in caught]])
    return result
