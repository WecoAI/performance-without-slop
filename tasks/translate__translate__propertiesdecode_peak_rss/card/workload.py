"""Peak memory of Java .properties value decoding (translate/translate#6692).

`propertiesdecode()` decodes every .properties value. The workload decodes the PR's main case (a long help text
with no escapes, here 4 M characters), a second long help text of the same size with one \\uXXXX escape in the
middle, a 400 KB mixed value with one \\uXXXX escape per ~60 characters, a value made only of escapes, and 3000
short typical values (English, CJK escapes, trailing backslash continuations, \\N{...} names).
The evaluator reports the rise of the process peak RSS while the values are decoded.

Why the second long value is there: a value with no escapes can be returned without any new memory, so with only
that value the memory left to measure was 1-2 MiB, which is the size of the allocator jitter between samples
(the noise gate then rejected most correct patches). A long value with one escape must be decoded into a new
string, so every correct patch keeps a rise of at least the size of that string (about 7.6 MiB; about 15 MiB for
the merged change, which also holds the two slices). That is large enough to measure.

card.json also fixes two glibc malloc settings for the measured processes (MALLOC_MMAP_THRESHOLD_ and
MALLOC_TRIM_THRESHOLD_, both 128 KiB). With glibc's default (thresholds that move with the allocation history),
memory freed while the inputs are built stays resident and is reused during decoding without counting as a rise,
by an amount that changes from sample to sample: on a benchmark host the same patch read 1, 8 or 16 MiB. With
fixed thresholds every large block comes from the OS and goes back to it, so the reading is the same each time.
"""
import hashlib
import random

TARGET_MODULES = ["translate.misc.quote"]


def setup():
    global quote
    from translate.misc import quote


WORDS = ["the", "file", "menu", "open", "Save", "preferences", "über", "naïve", "window", "dialog", "café",
         "settings", "account", "password", "export", "import", "Ελληνικά", "ok"]
LONG_ESCAPED = 4_000_000   # characters in the long value that holds one escape


def _plain(rng, n):
    parts, size = [], 0
    while size < n:
        w = rng.choice(WORDS)
        parts.append(w)
        size += len(w) + 1
    return " ".join(parts)[:n]


def make_inputs(seed):
    rng = random.Random(seed)
    values = [_plain(rng, 4_000_000)]
    # long text with a single escape: the decoded value has to be a new string
    half = LONG_ESCAPED // 2
    values.append(_plain(rng, half) + "\\u%04x" % rng.choice([0x00E9, 0x4E2D, 0x0416, 0x2014]) + _plain(rng, half))
    mixed = []
    for _ in range(400_000 // 64):
        mixed.append(_plain(rng, 58))
        mixed.append("\\u%04x" % rng.choice([0x00E9, 0x4E2D, 0x6587, 0x0416, 0x00FC, 0x2014]))
    values.append("".join(mixed))
    values.append("".join("\\u%04x" % rng.randrange(0x20, 0xD7FF) for _ in range(20_000)))
    for i in range(3000):
        k = i % 6
        if k == 0:
            values.append(_plain(rng, rng.randrange(20, 80)))
        elif k == 1:
            values.append("".join("\\u%04x" % rng.randrange(0x4E00, 0x9FFF) for _ in range(4)))
        elif k == 2:
            values.append(_plain(rng, 30) + "\\")
        elif k == 3:
            values.append(_plain(rng, 20) + "\\t\\n\\r\\f" + _plain(rng, 10) + "\\\\x\\:\\=")
        elif k == 4:
            values.append("\\u00e9\\u12" + _plain(rng, 12) + "\\uZZ")
        else:
            values.append("caf\\N{LATIN SMALL LETTER E WITH ACUTE} " + _plain(rng, 15))
    return values


def run(values):
    out = []
    for v in values:
        try:
            out.append(quote.propertiesdecode(v))
        except Exception as e:  # errors are part of the observable behaviour
            out.append(("error", type(e).__name__, str(e)))
    return out


def normalize(out):
    res = []
    for o in out:
        if isinstance(o, str):
            res.append([len(o), hashlib.sha256(o.encode("utf-8", "surrogatepass")).hexdigest()])
        else:
            res.append(list(o))
    return res
