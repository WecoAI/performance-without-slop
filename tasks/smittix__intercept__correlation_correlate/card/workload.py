"""Workload for smittix/intercept::DeviceCorrelator.correlate.

Mirrors tests/test_correlation.py::TestDeviceCorrelator at scale: TSCM refreshes
correlating a few hundred Wi-Fi and Bluetooth devices with mixed timestamp
formats (ISO strings, epoch ms), field aliases (essid/power/vendor), shared
OUIs and manufacturers and a few unparsable devices.

One sample scores several timing layouts together (see CASES): both radios seen
in the same sweep, Bluetooth first seen long after or long before Wi-Fi, a mix
of the two, and a zero threshold where every pair is reported. Sizes, windows
and thresholds are fixed per layout; delays and all device fields come from the
seed.

Persistence (confidence >= 0.7) is recorded instead of written to sqlite, and
the recorded calls are compared together with the returned rows.
"""
import hashlib
import random
from datetime import datetime, timedelta
from itertools import chain

TARGET_MODULES = ["utils.correlation"]

# "partial": Wi-Fi and Bluetooth vendor strings only ever match on the first 5
# characters. "exact": some also match exactly (ignoring case).
MFGS = {"partial": {"W": ["Apple", "Samsung", "Intel", "Espressif", "Google", None, "", "TP-Link"],
                    "B": ["Apple Inc.", "Samsung Electronics", "Intel Corp", "Espre", "GOOGLE LLC", None, "", "Nordic"]},
        "exact": {"W": ["Apple", "Samsung", "Intel", "Espressif", "Google", None, "", "TP-Link"],
                  "B": ["Apple Inc.", "SAMSUNG", "intel", "Espre", "Google", None, "", "Nordic"]}}

# (wifi, bluetooth, layout, vendor table, shared OUIs). Sizes are fixed so every sample has the same mix.
CASES = [(160, 160, "same", "exact", True),      # one sweep, default window and threshold
         (100, 140, "same_wide", "exact", True),  # one sweep, window 300 s, threshold 0.3, RSSI threshold 15
         (90, 90, "low", "exact", True),          # one sweep, threshold 0.0: every pair is reported
         (100, 100, "late", "partial", True),     # Bluetooth first seen 25-65 min after Wi-Fi
         (60, 120, "late_wide", "partial", True),
         (110, 110, "early", "exact", True),      # Bluetooth first seen 25-65 min before Wi-Fi
         (120, 120, "mixed", "exact", True),      # 8-15% of Bluetooth in the Wi-Fi sweep, the rest late
         (40, 30, "tiny", "partial", False)]      # tight window, threshold 0.0, no shared OUI, no Wi-Fi names

_PERSISTED = []


def _record(wifi_mac, bt_mac, confidence, metadata=None):
    _PERSISTED.append((wifi_mac, bt_mac, confidence, metadata))


def setup():
    global DeviceCorrelator
    # Replace the sqlite writer before the target binds it, so persistence is observed and never hits disk.
    import utils.database
    utils.database.add_correlation = _record
    import utils.correlation
    if hasattr(utils.correlation, "add_correlation"):
        utils.correlation.add_correlation = _record
    from utils.correlation import DeviceCorrelator
    out = run(make_inputs(0))
    assert any(out["persisted"]) and all(c[2] >= 0.7 for calls in out["persisted"] for c in calls)
    normalize(out)


def _dev(r, i, base, kind, share_oui, mfgs, spread=600.0):
    if share_oui:
        oui = r.choice(["AA:BB:CC", "02:00:11", "de:ad:be", f"{r.randrange(256):02X}:{r.randrange(256):02x}:00"])
    else:
        oui = f"{kind}{r.randrange(16):X}:{r.randrange(256):02X}:00"
    mac = f"{oui}:{i // 256:02X}:{i % 256:02x}:{kind}"
    t0 = base + timedelta(seconds=r.uniform(0, spread))
    t1 = t0 + timedelta(seconds=r.uniform(0, 3600))
    d = {}
    fmt = r.random()
    if fmt < 0.6:
        d["first_seen"], d["last_seen"] = t0.isoformat(), t1.isoformat()
    elif fmt < 0.75:
        d["firstSeen"], d["lastSeen"] = t0.isoformat(sep=" "), t1.isoformat(timespec="milliseconds")
    elif fmt < 0.97:
        d["first_seen"], d["last_seen"] = t0.timestamp() * 1000, int(t1.timestamp() * 1000)
    else:
        d["first_seen"], d["last_seen"] = "not-a-date", t1.isoformat()
    # With the "partial" table RSSI parity differs between the radios, so signal never matches exactly.
    rssi = -30 - 2 * r.randrange(35) - (kind == "B" and mfgs is MFGS["partial"])
    rk = r.choice(["rssi", "power", "signal", None])
    if rk:
        d[rk] = rssi if r.random() < 0.8 else str(rssi)
    nk = r.choice(["name", "essid", "ssid", None])
    if nk and (share_oui or kind == "B"):
        d[nk] = f"{kind}-{i}" if r.random() < 0.8 else ""
    m = r.choice(mfgs[kind])
    mk = r.choice(["manufacturer", "vendor"])
    if m is not None:
        d[mk] = m
    return mac, d


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    base = datetime(2026, 1, 1, 9, 0, 0) + timedelta(seconds=r.uniform(0, 86400 * 300))
    cases = []
    for nw, nb, layout, table, share in CASES:
        mfgs = MFGS[table]
        # Window and threshold are fixed per layout (they set how much work a sample is); timing comes from the seed.
        window, minc, rssi_thr = 30, 0.5, 20
        far = r.uniform(1500, 3900)
        delays = [0.0] * nb
        if layout == "same_wide":
            window, minc, rssi_thr = 300, 0.3, 15
        elif layout == "low":
            minc = 0.0
        elif layout == "late":
            delays = [far] * nb
        elif layout == "late_wide":
            window, minc, delays = 300, 0.3, [far] * nb
        elif layout == "early":
            delays = [-far] * nb
        elif layout == "mixed":
            near = r.uniform(0.08, 0.15)
            delays = [0.0 if r.random() < near else far for _ in range(nb)]
        elif layout == "tiny":
            window, minc = 5, 0.0
        wifi = dict(_dev(r, i, base, "W", share, mfgs) for i in range(nw))
        bt = dict(_dev(r, i, base + timedelta(seconds=delays[i]), "B", share, mfgs) for i in range(nb))
        cases.append((window, minc, rssi_thr, wifi, bt))
    # Snapshot of the caller's device dicts: correlate must leave them as they were.
    return {"cases": cases, "snapshot": repr(cases)}


def run(inputs):
    global _PERSISTED
    results, persisted, sizes = [], [], []
    for window, minc, rssi_thr, wifi, bt in inputs["cases"]:
        _PERSISTED = calls = []
        c = DeviceCorrelator(time_window_seconds=window, min_confidence=minc, rssi_threshold=rssi_thr)
        res = c.correlate(wifi, bt)
        results.append(res)
        persisted.append(calls)
        # Counted inside the measurement: a result must be complete when correlate returns.
        sizes.append([len(res), len(calls)])
    return {"results": results, "persisted": persisted, "sizes": sizes, "inputs": inputs}


_PLAIN = {str, float, type(None)}


def _typed(v):
    return [type(v).__name__, v]


def normalize(out):
    results, persisted, inputs = out["results"], out["persisted"], out["inputs"]
    # Only plain lists of plain dicts of plain scalars (the baseline's types), so that reading the output cannot
    # run candidate code after the measurement. Checked before anything iterates a result.
    metas = [m for case in persisted for _, _, _, m in case if m is not None]
    plain = all(type(res) is list for res in results)
    dicts = [*chain.from_iterable(results), *metas] if plain else []
    plain = plain and all(type(d) is dict for d in dicts)
    if plain:
        scalars = chain(chain.from_iterable(dicts), chain.from_iterable(map(dict.values, dicts)),
                        chain.from_iterable(call[:3] for case in persisted for call in case))
        plain = _PLAIN.issuperset(map(type, scalars))
    # One digest per layout: repr() keeps values, types (0.5 / '0.5' / 1 / 1.0 / None), key order and row order
    # apart and is far cheaper than writing every row to the output file.
    rows = [[len(res), hashlib.sha256(repr(res).encode()).hexdigest()] for res in results] if plain else None
    complete = out["sizes"] == [[len(res), len(calls)] for res, calls in zip(results, persisted)]
    # Persisted confidence is the unrounded float and is compared to 9 places. The rows are exact: the thresholds
    # and round(confidence, 2) see the last bit, so a candidate has to keep the order of the additions.
    calls = [[[_typed(w), _typed(b), [type(c).__name__, round(c, 9)],
               None if m is None else {k: _typed(v) for k, v in m.items()}] for w, b, c, m in case]
             for case in persisted]
    # A caller owns what it gets back: every call returns its own list, every row and every persisted metadata
    # dict is its own object, and none of them is one of the caller's device dicts.
    own = list(results) + [row for res in results for row in res]
    own += metas
    given = [d for _, _, _, wifi, bt in inputs["cases"] for devs in (wifi, bt) for d in [devs, *devs.values()]]
    separate = len({id(o) for o in own + given}) == len(own) + len(given)
    unmodified = repr(inputs["cases"]) == inputs["snapshot"]
    # Mutation check: wiping what was returned must not reach the caller's devices (or any later sample).
    for res in results:
        for row in res:
            row.clear()
        res.clear()
    unmodified = unmodified and repr(inputs["cases"]) == inputs["snapshot"]
    return {"rows": rows, "persisted": calls, "plain_results": plain, "complete_on_return": complete,
            "separate_objects": separate, "inputs_unmodified": unmodified}
