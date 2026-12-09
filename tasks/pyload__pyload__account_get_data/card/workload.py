"""Scaled six-thread account regression workload, with exact observable results."""
import copy
import random
import threading
from types import SimpleNamespace

TARGET_MODULES = ["pyload.plugins.base.account"]


class FakeReq:
    def close(self):
        pass


class FakeRequestFactory:
    def get_request(self, *args, **kwargs):
        return FakeReq()


class FakeLog:
    def debug(self, *args, **kwargs):
        pass
    info = warning = error = debug


class TrackingLock:
    """Check that accessor reads remain protected and exceptions release the lock."""
    def __init__(self):
        self.inner = threading.RLock()
        self.depth = 0
        self.used = False

    def acquire(self, *args, **kwargs):
        result = self.inner.acquire(*args, **kwargs)
        if result:
            self.depth += 1
            self.used = True
        return result

    def release(self):
        self.depth -= 1
        self.inner.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *args):
        self.release()


class GuardedDict(dict):
    def get(self, *args):
        if not self.guard.depth:
            raise RuntimeError("account data read without lock")
        return ("guarded-get", super().get(*args))


class InfoDict(dict):
    pass


class FalseyDict(dict):
    def __bool__(self):
        return False


def setup():
    global DummyAccount, manager
    # Match the native benchmark suite import order (parse has a circular import).
    from pyload.plugins.base.extractor import BaseExtractor
    from pyload.plugins.base.account import BaseAccount

    class DummyAccount(BaseAccount):
        def periodical_task(self):
            pass
        def signin(self, user, password, data):
            pass
        def grab_info(self, user, password, data):
            return {}

    core = SimpleNamespace(
        _=lambda s: s, request_factory=FakeRequestFactory(), log=FakeLog(),
        debug=0, version="test", tempdir=".",
        config=SimpleNamespace(get=lambda *args, **kwargs: False),
    )
    manager = SimpleNamespace(pyload=core)
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    account_specs = []
    # The original test leaves user unset. Alternate this with selected users,
    # exercising the same entry points with actual login and account data.
    for i in range(1, 4):
        user = f"user{i}"
        data = {
            "password": f"secret_{i}_{rng.randrange(10000)}",
            "options": {"limit": [str(i)]}, "plugin": None,
            "premium": i % 2 == 0, "stats": [i, 0],
            "timestamp": 1000 * i, "valid": True, "type": "TestPlugin",
            "token": f"token_{i}_{rng.randrange(10000)}",
        }
        account_specs.append((user, data, bool(seed % 2)))

    probes = []
    states = [None, False, [], "invalid", {}, {"login": {}},
              {"data": None}, {"data": {}}, {"data": []},
              {"data": False}, {"data": 7}, {"data": [1]},
              {"data": {"token": "", "premium": False, "n": 0}},
              {"data": {"token": [1, None], "premium": True, "nested": {"a": (1, 2)}}}]
    states.extend([InfoDict(data={"token": "subclass-info"}),
                   {"data": FalseyDict(token="falsey-nonempty")},
                   {"data": InfoDict(token="subclass-data")}])
    keys = [None, "token", "absent", "", 0, False, (), ("tuple",), [], ["unhashable"]]
    # Adjacent repetition seeds cycle through all keys for every state.
    # Every sample has >= len(keys) repetitions, covering the complete matrix.
    for state in states:
        key = keys[seed % len(keys)]
        probes.append(("normal", state, key, {"fallback": [seed % 17]}))
    probes.append(("missing", None, "token", "missing"))
    probes.append(("guarded", {"token": "guarded"}, "token", None))
    return account_specs, probes


def run(inputs):
    account_specs, probe_specs = inputs
    accounts = []
    for user, data, selected in account_specs:
        acc = DummyAccount(manager, {user: copy.deepcopy(data)})
        if selected:
            acc.user = user
        acc.sync()
        accounts.append(acc)
    probes = []
    for mode, state, key, default in probe_specs:
        acc = DummyAccount(manager, {})
        acc.lock = TrackingLock()
        if mode == "missing":
            del acc.info
        elif mode == "guarded":
            data = GuardedDict(state)
            data.guard = acc.lock
            acc.info = {"data": data}
        else:
            acc.info = copy.deepcopy(state)
        probes.append((acc, key, default))
    records = [None] * 6

    def worker(index, acc, writer):
        values = []
        error = None
        try:
            for i in range(1000):
                if writer and i % 3 == 0:
                    acc.sync()
                password = acc.get_login("password")
                premium = acc.premium
                if writer:
                    values.append((password, premium))
                else:
                    values.append((password, premium, acc.get_data("token")))
        except Exception as exc:
            error = (type(exc).__module__, type(exc).__qualname__, exc.args)
        records[index] = (values, error)

    threads = [threading.Thread(target=worker, args=(2 * i + w, acc, bool(w)))
               for i, acc in enumerate(accounts) for w in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    probe_results = []
    for acc, key, default in probes:
        try:
            result = acc.get_data(key, default)
            info = getattr(acc, "info", None)
            data = info.get("data") if isinstance(info, dict) else None
            outcome = ("return", result, result is data, result is default)
        except Exception as exc:
            outcome = ("raise", type(exc).__module__, type(exc).__qualname__, exc.args)
        lock_state = (acc.lock.used, acc.lock.depth) if isinstance(acc.lock, TrackingLock) else None
        probe_results.append((outcome, getattr(acc, "info", None), key, default, lock_state))
    return records, [(acc.info, acc.accounts, acc.user) for acc in accounts], probe_results


def _tag(out):
    """Tag all types; preserve mapping insertion order and every per-thread result."""
    cls = type(out)
    tag = cls.__module__ + "." + cls.__qualname__
    if isinstance(out, dict):
        return [tag, [[_tag(k), _tag(v)] for k, v in out.items()]]
    if isinstance(out, (list, tuple)):
        return [tag, [_tag(v) for v in out]]
    if out is None or isinstance(out, (bool, int, float, str)):
        return [tag, out]
    raise TypeError(f"Uncaptured output type: {tag}")


def normalize(out):
    """Lossless run-length encoding retains every result while limiting JSON cost."""
    records, states, probes = out
    encoded = []
    for values, error in records:
        runs = []
        cache = {}
        for row in values:
            # Only primitive rows are memoized, with types included in the key.
            # Other outputs still get the full structural normalization.
            if all(type(v) in (str, int, float, bool, type(None)) for v in row):
                key = (type(row), tuple((type(v), v) for v in row))
                if key not in cache:
                    cache[key] = _tag(row)
                value = cache[key]
            else:
                value = _tag(row)
            if runs and runs[-1][1] == value:
                runs[-1][0] += 1
            else:
                runs.append([1, value])
        encoded.append([runs, _tag(error)])
    return {"worker_runs": encoded, "states": _tag(states), "probes": _tag(probes)}
