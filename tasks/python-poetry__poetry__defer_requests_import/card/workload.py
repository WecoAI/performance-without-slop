"""Start-up time of the poetry CLI: the cold import of poetry.console.application in a fresh interpreter.

The card sets fresh_process, so every timed sample is a new process and nothing from poetry is imported before GO.
Each call removes the modules it imported, so repeated calls are cold too.
Output: the public surface the CLI and its callers rely on (Application's public attributes and the download
helpers that other modules import from poetry.utils.helpers), so a candidate cannot speed up the import by
dropping names.
"""
import importlib
import random
import sys

TARGET_MODULES = ["poetry.console.application", "poetry.utils.helpers"]
HELPER_NAMES = ("Downloader", "download_file", "HTTPRangeRequestSupportedError", "get_file_hash",
                "get_highest_priority_hash_type", "pluralize", "extractall", "merge_dicts")


def setup():
    # Deliberately empty: importing poetry here would move the measured work out of the timed region.
    pass


def make_inputs(seed):
    rng = random.Random(seed)
    words = ["package", "file", "dependency", "update", "install", "lock", "source", "group"]
    hashes = ["sha256", "sha384", "sha512", "sha3_256", "sha3_512", "blake2b", "not-a-hash", "md6"]
    calls = [(rng.randrange(0, 4), rng.choice(words)) for _ in range(16)]
    sets = [rng.sample(hashes, rng.randrange(0, 4)) for _ in range(8)]
    return "poetry.console.application", calls, sets


def run(inputs):
    module_name, calls, sets = inputs
    before = set(sys.modules)
    app = importlib.import_module(module_name)
    helpers = importlib.import_module("poetry.utils.helpers")
    out = {
        "application": sorted(n for n in dir(app.Application) if not n.startswith("_")),
        "helpers": [(n, callable(getattr(helpers, n, None))) for n in HELPER_NAMES],
        # A few cheap, seed-dependent calls into the imported helpers (so stale outputs are detected).
        "pluralize": [helpers.pluralize(n, w) for n, w in calls],
        "hash_type": [helpers.get_highest_priority_hash_type(set(h), "pkg-1.0.tar.gz") for h in sets],
    }
    # Forget every module this call imported, so a second call in the same process is cold again.
    for name in set(sys.modules) - before:
        del sys.modules[name]
    importlib.invalidate_caches()
    return out


def normalize(out):
    return out
