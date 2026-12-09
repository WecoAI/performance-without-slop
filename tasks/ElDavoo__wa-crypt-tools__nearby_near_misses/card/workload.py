"""Workload for ElDavoo/wa-crypt-tools::near_misses.

Mirrors tests/lib/key/test_ocr.py::TestAlternativeKeys::test_two_lookalike_digits_at_once_are_reached:
`_read` is replaced by synthetic Readings (as the test's monkeypatch does) and the full
`ocr.alternative_keys` guess stream (GUESS_LIMIT = 20000 guesses, through near_misses) is consumed.
A small direct near_misses call with malformed tier entries keeps the length/hex filter observable.
"""
import hashlib
import random
from collections import Counter

TARGET_MODULES = ["wa_crypt_tools.lib.key.nearby", "wa_crypt_tools.lib.key.ocr"]  # diagnostic only

HEX = "0123456789abcdef"


def setup():
    global ocr, nearby
    from wa_crypt_tools.lib.key import nearby, ocr
    run(make_inputs(0))


def _reading(key, alternatives, span):
    cells = [Counter({key[i * span : (i + 1) * span]: 6}) for i in range(len(key) // span)]
    for cell, text, votes in alternatives:
        cells[cell][key[cell * span : (cell + 1) * span]] = 6 - votes
        cells[cell][text] = votes
    return ocr.Reading(key=key, cells=tuple(cells), span=span)


def make_inputs(seed):
    r = random.Random(seed)
    key = "".join(r.choice(HEX) for _ in range(64))
    alts = []
    for cell in r.sample(range(16), r.randint(1, 5)):
        text = list(key[cell * 4 : cell * 4 + 4])
        for p in r.sample(range(4), r.randint(1, 2)):
            text[p] = r.choice(HEX)
        text = "".join(text)
        if text != key[cell * 4 : cell * 4 + 4]:
            alts.append((cell, text, r.randint(1, 3)))
    readings = [_reading(key, alts, 4)]
    if r.random() < 0.7:
        other = list(key)
        for p in r.sample(range(64), r.randint(1, 3)):
            other[p] = r.choice(HEX)
        readings.append(_reading("".join(other), [], 16))
    # Malformed tier entries: out-of-range position (wrong length), non-hex digit, repeats.
    bad = [{0: "ab"}, {3: ""}, {0: "g"}, {1: "Z"}, {}, {2: key[2]}]
    bad += [{r.randrange(64): r.choice(HEX)} for _ in range(30)]
    bad.insert(r.randrange(len(bad)), {r.randrange(64): "x"})
    # Negative positions index from the end, exactly as list assignment does.
    bad += [{-1: r.choice(HEX)}, {-64: r.choice(HEX)}, {-r.randint(2, 63): r.choice(HEX), r.randrange(64): r.choice(HEX)}]
    bad += [{r.randrange(64): r.choice(HEX), r.randrange(64): r.choice(HEX)} for _ in range(10)]
    # Keys that are not already 64 lowercase hex digits.
    odd_keys = [key.upper(), key[:63], key[:32] + "g" + key[33:]]
    return {"key": key, "readings": tuple(readings), "bad": bad, "small_limit": r.randint(5, 40), "odd_keys": odd_keys}


def run(inputs):
    readings = inputs["readings"]
    ocr._read = lambda file: readings
    guesses = list(ocr.alternative_keys("screenshot.png"))
    key = inputs["key"]
    direct = list(nearby.near_misses(key, (iter(inputs["bad"]), nearby.one_digit(key)), inputs["small_limit"]))
    for odd in inputs["odd_keys"]:
        got = []
        try:
            for guess in nearby.near_misses(odd, (iter(inputs["bad"][:12]), iter([{0: "a"}, {5: "c", 9: "d"}, {63: "b"}])), 20):
                got.append(guess)
        except Exception as e:
            got.append([type(e).__name__, str(e)])
        direct.append(got)
    error = []
    for position in (64, -65):
        try:
            list(nearby.near_misses(key, (iter([{1: "0"}, {position: "a"}]),), 10))
            error.append(None)
        except Exception as e:  # out-of-range position: the raised error is part of the contract
            error.append([type(e).__name__, str(e)])
    return guesses, direct, error


def normalize(out):
    guesses, direct, error = out
    blob = "\n".join(guesses).encode()
    return {
        "n": len(guesses),
        "types": sorted({type(g).__name__ for g in guesses} | {type(g).__name__ for g in direct if not isinstance(g, list)}),
        "sha": hashlib.sha256(blob).hexdigest(),
        "head": guesses[:20],
        "direct": direct,
        "error": error,
    }
