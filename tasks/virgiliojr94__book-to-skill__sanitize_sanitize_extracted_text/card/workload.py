"""Seeded extraction mirroring test_metadata_records_sha256_per_source.

Includes the exact 500-line fixture and synthetic Unicode security cases.
"""
import contextlib
import io
import random
import tempfile
from pathlib import Path

TARGET_MODULES = ["book_to_skill.sanitize", "book_to_skill.utils"]


def setup():
    global extract, sanitize, predicate, fold, fixture_dir
    from book_to_skill.utils import extract_single_file
    from book_to_skill.sanitize import (
        sanitize_extracted_text, is_invisible_codepoint, fold_cjk_radicals,
    )
    extract = extract_single_file
    sanitize = sanitize_extracted_text
    predicate = is_invisible_codepoint
    fold = fold_cjk_radicals
    fixture_dir = tempfile.TemporaryDirectory(prefix="book-sanitize-")
    run(make_inputs(0))


def make_inputs(seed):
    rng = random.Random(seed)
    # Literal sets are independent of the candidate implementation.
    singles = [0xAD, 0x34F, 0x61C, 0x115F, 0x1160, 0x17B4, 0x17B5,
               0x180B, 0x180C, 0x180D, 0x180E, 0x180F, 0x3164, 0xFEFF,
               0xFFA0, 0x1BCA0, 0x1BCA1, 0x1BCA2, 0x1BCA3]
    ranges = [(0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
              (0xFFF9, 0xFFFB), (0x1D173, 0x1D17A), (0xFE00, 0xFE0F),
              (0xE0000, 0xE007F), (0xE0100, 0xE01EF)]
    points = set(singles)
    for low, high in ranges:
        points.update(range(low - 1, high + 2))
    for cp in singles:
        points.update([cp - 1, cp + 1])
    security = "".join(map(chr, sorted(points)))
    radicals = "".join(map(chr, range(0x2EFF, 0x2FE1)))
    visible = "العربية עברית 日本語 中文 한글 café naïve ﬁ Ａ ① ⠀ ⻫ 😀\t\n"
    words = ["body", "text", "chapter", "study", "example", "reader"]
    ascii_text = "Chapter 1: Study\n" + "".join(
        " ".join(rng.choices(words, k=5)) + ".\n" for _ in range(180)
    )
    mixed = "Chapter 2: Languages\n" + "".join(
        visible + rng.choice(security) + rng.choice(radicals) for _ in range(100)
    )
    documents = [
        "chapter one\n" + "body text.\n" * 500,
        ascii_text, mixed,
        "Chapter 3: Unicode\n" + security + radicals + visible,
        "\u200b\u202e\ufe0f\U000e0061",  # empty after sanitizing
        "", " \t\r\n",
    ]
    paths = []
    for index, text in enumerate(documents):
        path = Path(fixture_dir.name) / f"doc-{index}.txt"
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    probes = ["", "ordinary text\r\n\t\x00", documents[4], security, radicals,
              visible, "\ud800a\udfff", "".join(rng.sample(security, len(security)))]
    # The separately public scanner predicate must retain its contract as well.
    predicate_points = sorted(points | set(range(128)) | {0x2F00, -1, 0x110000})
    return paths, probes, predicate_points


def _call(fn, *args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            result = ("return", fn(*args))
        except Exception as exc:
            result = ("raise", type(exc).__module__, type(exc).__qualname__,
                      str(exc), exc.args)
    return result, stdout.getvalue(), stderr.getvalue()


def run(inputs):
    paths, probes, points = inputs
    return ([_call(extract, path, "auto", "ask") for path in paths],
            [_call(sanitize, text) for text in probes],
            [predicate(cp) for cp in points],
            [_call(fold, text) for text in probes])


def normalize(out):
    # Preserve values, types, dictionary insertion order, streams, and errors.
    # Only the process-specific generated temporary root is canonicalized.
    def encode(value):
        kind = type(value)
        tag = kind.__module__ + "." + kind.__qualname__
        if kind is str:
            return [tag, value.replace(fixture_dir.name, "<fixture-root>")]
        if kind is dict:
            return [tag, [[encode(k), encode(v)] for k, v in value.items()]]
        if kind in (tuple, list):
            return [tag, [encode(v) for v in value]]
        if value is None or kind in (bool, int, float):
            return [tag, value]
        raise TypeError("Unhandled observable type: " + tag)
    return encode(out)
