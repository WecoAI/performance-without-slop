"""Workload for a1ex4/ownfoil::_build_file.

Mirrors tests/test_gql_graph.py::test_a_files_apps_carry_their_versions: the `files`
GraphQL resolver over a seeded library. Calls the production resolver `resolve_files`
(the `files { items { ... } }` path of app/gql/schema.py `Query.files`), which turns
every page row into a `File` through `_build_file`. The library is larger than the test
fixture so the per-row builder dominates, and its columns cover NULL / falsy / truthy /
datetime variants.

The table is rewritten from the sample seed before every sample (in make_inputs, outside
the clock) and one sample reads every row exactly once, in pages of the resolver's
maximum size. A File remembered from an earlier sample is therefore stale (the row with
that id has other values now) and no row repeats inside a sample.
"""
import datetime
import gc
import os
import random
import sys
import tempfile

TARGET_MODULES = ["gql.resolvers"]   # diagnostic only

N_FILES = 12600      # rows built per sample: the same number as before (3 reps x 4200 rows)
PAGE_SIZE = 1000     # resolve_files caps page_size at 1000
_ctx = None
_lib_ids = None

_COLS = ("id", "library_id", "filepath", "folder", "filename", "extension", "size", "compressed",
         "multicontent", "nb_content", "download_count", "identified", "identification_type",
         "identification_error", "identification_attempts", "organized", "signature_valid",
         "hash_valid", "hash_modified", "verification_error", "verified_at", "mtime", "added_at")
_INSERT = "INSERT INTO files (%s) VALUES (%s)" % (", ".join(_COLS), ", ".join(":" + c for c in _COLS))
_DT = "%Y-%m-%d %H:%M:%S.%f"         # how SQLAlchemy stores a DateTime in SQLite


def _fill(r):
    """Replace every row of `files` with rows drawn from `r` (ids stay 1..N_FILES)."""
    from sqlalchemy import text
    lib, lib2 = _lib_ids
    base = datetime.datetime(2024, 1, 1, 12, 0, 0)
    rows = []
    for i in range(N_FILES):
        tri = lambda: r.choice([None, True, False])
        ext = r.choice(["nsp", "nsz", "xci", "xcz", None])
        tag = r.randrange(1 << 32)
        verified_at = r.choice([None, base + datetime.timedelta(seconds=r.randrange(10**7),
                                                                microseconds=r.randrange(10**6))])
        added_at = base + datetime.timedelta(seconds=r.randrange(10**8))
        rows.append(dict(
            id=i + 1,
            library_id=lib if i % 3 else lib2,
            filepath=f"/games/f{i:05d}/Game {i} [{tag:016X}][v{i % 7}].{ext}",
            folder=r.choice([None, "", f"f{i:05d}", "dlc/sub"]),
            filename=f"Game {i} [{tag:016X}][v{i % 7}].{ext}",
            extension=ext,
            size=r.choice([None, 0, r.randrange(1, 1 << 36)]),
            compressed=r.choice([None, True, False]),
            multicontent=r.choice([None, True, False]),
            nb_content=r.choice([None, 0, 1, 3]),
            download_count=r.choice([None, 0, r.randrange(1, 500)]),
            identified=r.choice([None, True, False]),
            identification_type=r.choice([None, "cnmt", "filename"]),
            identification_error=r.choice([None, None, "bad header"]),
            identification_attempts=r.choice([None, 0, 1, 5]),
            organized=r.choice([None, True, False]),
            signature_valid=tri(),
            hash_valid=tri(),
            hash_modified=tri(),
            verification_error=r.choice([None, "", "nca hash mismatch"]),
            verified_at=None if verified_at is None else verified_at.strftime(_DT),
            mtime=r.choice([None, 0.0, 1.7e9 + r.random() * 1e7]),
            added_at=None if r.randrange(5) == 0 else added_at.strftime(_DT),
        ))
    from db import db
    db.session.execute(text("DELETE FROM files"))
    db.session.execute(text(_INSERT), rows)
    db.session.commit()


def setup():
    global _ctx, _lib_ids, resolve_files, Selection, SelectedField, GraphQLContext, OrderBy
    sys.argv = sys.argv[:1]          # nsz parses argv at import
    tmp = tempfile.mkdtemp(prefix="ownfoil-wl-")
    os.environ["OWNFOIL_CONFIG_DIR"] = os.path.join(tmp, "config")
    os.makedirs(os.environ["OWNFOIL_CONFIG_DIR"], exist_ok=True)
    import db as db_mod
    import titledb
    db_file = os.path.join(tmp, "config", "ownfoil.db")
    db_mod.DB_FILE = db_file
    db_mod.TITLES_DB_FILE = os.path.join(tmp, "config", "titles.db")
    titledb.store.TITLES_DB_FILE = db_mod.TITLES_DB_FILE
    titledb.store.DB_FILE = db_file
    from app import create_app
    from db import Libraries, db, init_db
    from strawberry.types.nodes import SelectedField
    from gql.context import GraphQLContext
    from gql.filters import OrderBy
    from gql.resolvers import resolve_files
    from gql.selection import Selection
    globals().update(SelectedField=SelectedField, GraphQLContext=GraphQLContext,
                     OrderBy=OrderBy, resolve_files=resolve_files, Selection=Selection)
    app = create_app(f"sqlite:///{db_file}")
    init_db(app)
    _ctx = app.app_context()
    _ctx.push()
    lib = Libraries(path="/games")
    lib2 = Libraries(path="/games2")
    db.session.add_all([lib, lib2])
    db.session.commit()
    _lib_ids = (lib.id, lib2.id)
    run(make_inputs(0, split="dev"))
    # Long-lived app/ORM state out of the cyclic GC's scans, so collections triggered
    # by the per-call File objects cost the same in every sample.
    gc.collect()
    gc.freeze()


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    _fill(r)                         # new table contents for this sample, outside the clock
    pages = [(p, PAGE_SIZE) for p in range(1, -(-N_FILES // PAGE_SIZE) + 1)]
    r.shuffle(pages)
    gc.collect()                     # the garbage of _fill is not collected inside the clock
    return pages


def _sel():
    items = SelectedField(name="items", directives={}, arguments={}, selections=[])
    return Selection([items])


def run(inputs):
    ctx = GraphQLContext(user=None, can_admin=True, can_shop=True)
    out = []
    for page, size in inputs:
        conn = resolve_files(filter=None, page=page, page_size=size, ctx=ctx, info=None, sel=_sel())
        out.append(conn)
    return out


def normalize(out):
    # One repr per File: every instance attribute in insertion order. repr keeps
    # float bits and tells bool/int/float/str/None apart; exotic value types are
    # named explicitly.
    def item(f):
        d = vars(f)
        odd = [(k, type(v).__qualname__) for k, v in d.items() if type(v) not in _PLAIN]
        return repr((type(f).__name__, tuple(d.items()), odd))
    files = [f for conn in out for f in conn.items]
    # Every row must get its own File object: the callers write to it afterwards.
    shared = len(files) - len({id(f) for f in files})
    return [[type(conn).__name__, repr(conn.total), [item(f) for f in conn.items]]
            for conn in out] + [["shared_file_objects", shared]]


_PLAIN = (str, int, bool, float, type(None))
