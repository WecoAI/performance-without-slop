"""Python-backend batch benchmark of levenshtein_distance, plus exact output checks after the timed region.

Timed: only the call pattern of the upstream benchmark (trailofbits/graphtage#217) and of
test/test_batch_distance.py, all_pairs(..., backend="python"), which calls levenshtein_distance once
per pair. Three batches:
  * the TestLengthSkew batch, widened so that no single input shape decides the score: three
    4096-character strings with different relations to the short targets (same alphabet, half
    alphabet, partly non-ASCII) plus 60 short strings of 3 to 8 characters, against 24 short targets;
  * five strings of 64 to 256 characters against four, two of them edited copies;
  * the cross product of a corpus built like mixed_corpus() in test/test_batch_distance.py (the PR's
    second benchmark): empty and one-character strings, a 200-character string and a copy with one
    substitution, non-ASCII text with a combining mark, characters outside the BMP, and short random
    strings.
String lengths are the same for every seed; only the characters change.

Output checks (after the timed region, in normalize; not timed, but compared with the baseline oracle
like the timed results): about 870 scalar levenshtein_distance calls (empty, equal, repeated,
equal-length small-alphabet, Unicode, bytes, mixed str/bytes, random and unequal-length pairs), a tiny
numpy-backend batch, and public all_pairs/all_flat error and ordering cases. No upstream caller makes
these calls in a loop, so they are not timed. The parent owns all timing.
"""
import itertools
import random

TARGET_MODULES = ["graphtage.levenshtein", "graphtage.batch_distance"]


def setup():
    global all_pairs, all_flat, distance, np
    import numpy as np
    from graphtage.batch_distance import all_pairs, all_flat
    from graphtage.levenshtein import levenshtein_distance as distance
    all_pairs(["kitten"], ["sitting"], backend="python")
    all_pairs(["kitten"], ["sitting"], backend="numpy")


def make_inputs(seed, split="dev"):
    rng = random.Random(1861 + seed + (100_000 if split == "test" else 0))
    alphabet = "abcdefghijklmnopqrstuvwxyz"

    def words(count, shortest, longest, symbols=alphabet):
        return ["".join(rng.choices(symbols, k=rng.randint(shortest, longest)))
                for _ in range(count)]

    def sized(sizes, symbols=alphabet):
        return ["".join(rng.choices(symbols, k=size)) for size in sizes]

    def targets(sizes):
        # One of "aei" and one consonant from n-z in every short target.
        out = []
        for word in sized(sizes):
            chars = list(word)
            first, second = rng.sample(range(len(chars)), 2)
            chars[first] = rng.choice("aei")
            chars[second] = rng.choice("npqrstvwxyz")
            out.append("".join(chars))
        return out

    def edited(text, edits):
        # Each edit is a substitution, or one deletion plus one insertion, so
        # the length stays the same.
        chars = list(text)
        for _ in range(edits):
            if rng.randrange(2):
                chars[rng.randrange(len(chars))] = rng.choice(alphabet)
            else:
                del chars[rng.randrange(len(chars))]
                chars.insert(rng.randrange(len(chars) + 1), rng.choice(alphabet))
        return "".join(chars)

    # Every seed draws new characters but keeps the same string lengths, so the
    # amount of work, and with it the paired time ratio, does not move with the seed.
    # Three long outliers. Every short target is a subsequence of the first; it
    # is never a subsequence of the second or the third, and it always shares at
    # least one letter with each. No seed lets one shortcut answer more pairs
    # than another seed does.
    longs = ["".join(rng.choices(symbols, k=4096))
             for symbols in (alphabet, alphabet[:13], "aeiouéüñ漢字😀 ")]
    short_sizes = (3, 4, 5, 6, 7, 8)
    left = [*longs, *sized(short_sizes * 10)]
    right = targets(short_sizes * 4)
    mid_left = sized((64, 112, 160, 208, 256))
    mid_right = [edited(mid_left[0], 12), edited(mid_left[1], 40), *sized((96, 192))]
    tiny = ["".join(chars) for size in range(4)
            for chars in itertools.product("ab", repeat=size)]
    corpus = ["", "a", "b", "aa", "ab", "ba", "kitten", "sitting",
              "é", "e\u0301", "漢字", "😀𐌰", "\x00a", "a\x00", "abc" * 20]
    blobs = [b"", b"a", b"\x00\xff", b"abc", bytes(range(32))]
    cases = list(itertools.product(tiny, repeat=2))
    cases += list(itertools.product(corpus + blobs, repeat=2))
    cases += list(zip(words(48, 0, 80, "abé漢😀"), words(48, 0, 80, "abé漢😀")))
    # Equal-length pairs over small alphabets: many repeats and near-matches.
    for index in range(200):
        size = 2 + index % 15
        symbols = "abcde"[:2 + index % 4]
        cases.append(("".join(rng.choices(symbols, k=size)),
                      "".join(rng.choices(symbols, k=size))))
    cases += [(left[0], right[0]), (right[0], left[0]),
              ("prefix" + right[0] + "suffix", "prefix" + right[1] + "suffix")]
    # Built like mixed_corpus() in test/test_batch_distance.py, with fixed lengths. Drawn last, so the
    # inputs above are the same as before this batch was added.
    long_text = "".join(rng.choices(alphabet, k=200))
    corpus = ["", "a", "b", "a", "ab", long_text, long_text[:100] + "Z" + long_text[101:],
              "h\u00e9llo w\u00f6rld", "h\u00e9llo world", "e\u0301clair", "\u00e9clair",
              "\U0001F600\U0001F601\U0001F602", "\U0001F600x\U0001F602", "\U00010330\U00010331",
              *sized((3, 5, 6, 8, 9, 11, 12, 14)),
              *sized((2, 3, 5, 6, 8, 9), "a\u00e9\u6f22\u00df\u0301\U0001F600\U00010330")]
    return left, right, mid_left, mid_right, corpus, cases


def _call(function, *args, **kwargs):
    try:
        return ("return", function(*args, **kwargs))
    except Exception as error:
        return ("raise", type(error).__module__, type(error).__qualname__,
                error.args, str(error))


def run(inputs):
    """Timed: the upstream call pattern only (all_pairs with the python backend)."""
    left, right, mid_left, mid_right, corpus, _ = inputs
    timed = [_call(all_pairs, left, right, backend="python"),
             _call(all_pairs, mid_left, mid_right, backend="python"),
             _call(all_pairs, corpus, corpus, backend="python")]
    return timed, inputs


def _checks(inputs):
    """Output checks, run after the timed region: calls no upstream caller makes in a loop."""
    left, right, _, _, _, cases = inputs
    results = [_call(all_pairs, left[3:6], right[:3], backend="numpy")]
    results.extend(_call(distance, a, b) for a, b in cases)
    for a, b in (([], []), (["a"], []), ([], ["a"]),
                 (["aa", "b", "aa", ""], ["b", "aa", "b"]),
                 ([b"\xff", b"", b"a"], [b"\x00", b"a"]),
                 (["a"], [b"a"]), ([1], [2])):
        results.append(_call(all_pairs, a, b, backend="python"))
    results.append(_call(all_flat, ["a", "b"], ["a"], backend="python"))
    results.append(_call(all_flat, ["é", b"a", "", b"\x00"],
                         ["e\u0301", b"b", "abc", b"\xff"], backend="python"))
    return results


def normalize(out):
    timed, inputs = out
    return [_normal(timed), _normal(_checks(inputs))]


def _normal(out):
    """Retain scalar types, ndarray dtype/shape/order, and full exception records."""
    kind = [type(out).__module__, type(out).__qualname__]
    if isinstance(out, np.ndarray):
        return [kind, out.dtype.str, list(out.shape), _normal(out.tolist())]
    if isinstance(out, (list, tuple)):
        return [kind, [_normal(item) for item in out]]
    if isinstance(out, bytes):
        return [kind, out.hex()]
    if out is None or isinstance(out, (str, bool, int, float)):
        return [kind, out]
    raise TypeError(f"Unhandled output type: {kind}")
