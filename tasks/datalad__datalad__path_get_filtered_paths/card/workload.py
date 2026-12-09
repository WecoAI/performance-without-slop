"""Workload for datalad/datalad::get_filtered_paths_.

Mirrors datalad/support/tests/test_path.py::test_get_filtered_paths_ and the
GitRepo.get_submodules_ use (repo-relative POSIX paths constrained by the
user-given paths, include_within_path=True).  The bulk of the time is the
8000-path / 20-filter call; smaller cases cover the other semantics
(include_within_path=False, '.', Path objects, nested filters, errors).
"""
import random
from pathlib import PurePosixPath

TARGET_MODULES = ["datalad.support.path"]   # diagnostic only

N_FILES = 8000


def setup():
    global target
    from datalad.support.path import get_filtered_paths_ as target
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    paths = [f"d{i // 100}/s{i // 10}/f{i}.txt" for i in range(N_FILES)]
    r.shuffle(paths)
    filters = [f"d{i}" for i in range(0, 80, 4)]
    r.shuffle(filters)
    cases = [
        # main hot case (intake benchmark, get_submodules_ shape)
        (paths, filters, True),
        (paths, filters, False),
        # deeper filters: files, subdirs, paths under files, non-matching
        (paths[:2000],
         [f"d{i // 100}/s{i // 10}" for i in r.sample(range(N_FILES), 200)]
         + [p + "/sub/file" for p in r.sample(paths, 50)]
         + [f"zz{i}" for i in range(20)] + ["d1", "d10/s100/f1000.txt"],
         True),
        (paths[:2000],
         [f"d{i // 100}/s{i // 10}" for i in r.sample(range(N_FILES), 200)]
         + [p + "/sub/file" for p in r.sample(paths, 50)]
         + ["d10/s100/f1000.txt"],
         False),
        # submodule-like: paths are directories, filters are inside them
        ([f"sub{i}" for i in range(300)] + [f"sub{i}/nested" for i in range(0, 300, 7)],
         [f"sub{i}/a/b" for i in range(0, 300, 3)] + [f"sub{i}" for i in range(1, 300, 11)],
         True),
        # test_path.py cases
        (['a', 'b'], ['a', 'c'], False),
        (['a', 'b'], ['b'], False),
        (['a', 'b'], ['c'], False),
        (['a', 'b'], ['a/b', 'c'], False),
        (['a', 'b'], ['a/b', 'c'], True),
        (['a', 'b', '1/2/3', 'abc'], ['.'], False),
        (['a', 'b', '1/2/3', 'abc'], sorted(['a', 'b', '1/2/3', 'abc']), False),
        (['a', 'b', '1/2/3', 'abc'], sorted(['a', 'b', '1/2/3', 'abc']), True),
        ([PurePosixPath('a'), 'b', '1/2/3', 'abc'], ['.'], False),
        ([PurePosixPath('x/y'), 'x/./z', 'x//w', 'x/', 'a-b', 'a.b', 'a/b'],
         [PurePosixPath('x'), 'a'], False),
        (['a', 'b', '1/2/3', 'abc'], [], False),
        ([], ['a'], True),
        (['.', 'a'], ['a/b'], True),
        (['a/b', 'a'], ['.'], True),
        (['/a'], [], False),
        ([PurePosixPath('/a')], [], False),
        (['a'], ['/a'], False),
        (['../a'], ['a'], False),
        (['a'], ['../a'], True),
        (['a/../b'], ['a'], False),
    ]
    # duplicates in paths and filters
    cases.append((paths[:500] + paths[:500], filters + filters, True))
    return cases


def run(inputs):
    out = []
    for paths, filters, within in inputs:
        try:
            res = list(target(paths, filters, include_within_path=within))
        except Exception as e:  # record the raised error as observable output
            out.append(("raise", type(e).__name__, str(e)))
        else:
            out.append(("ok", res))
    return out


def normalize(out):
    norm = []
    for item in out:
        if item[0] == "ok":
            norm.append(["ok", [[type(p).__name__, p] for p in item[1]]])
        else:
            norm.append(list(item))
    return norm
