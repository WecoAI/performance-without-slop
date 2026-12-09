"""Workload for HKUDS/RAG-Anything::decoded_length (closure in raganything.utils._token_window_spans).

Mirrors tests/test_text_chunk_page_idx.py::test_replayed_positions_match_byte_reference[None-False]:
random MinerU-like documents (multi-byte / replacement / NUL pieces) are joined with page maps,
sanitized, chunked by LightRAG's ``chunking_by_token_size`` with a UTF-8 byte tokenizer
(sep=None, sep_only=False, size 1..24), and the chunk positions are replayed with the
production entry point ``replay_chunk_spans`` (-> _token_window_spans -> decoded_length).
Chunking (LightRAG, not the target) happens in make_inputs, outside the timed region.
"""
import random

TARGET_MODULES = ["raganything.utils"]  # diagnostic only

CASES = 300

PIECES = [
    "Footer. ",
    "ab ",
    "数据 ",
    "😀",
    "𠀀 ",
    "&amp; ",
    "x",
    "�",
    " ",
    "\x00",
    ".",
]


class _ByteTokenizer:
    def encode(self, content):
        return list(content.encode("utf-8"))

    def decode(self, tokens):
        return bytes(tokens).decode("utf-8", errors="replace")


def _document(rng, pages=4):
    return [
        {
            "type": "text",
            "text": "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 14))),
            "page_idx": page,
        }
        for page in range(pages)
        for _ in range(rng.randint(1, 3))
    ]


def setup():
    global replay_chunk_spans, separate_content_with_page_map, build_sanitized_page_map
    global chunking_by_token_size, BYTES
    from lightrag.operate import chunking_by_token_size
    from lightrag.utils import Tokenizer
    from raganything.utils import (
        build_sanitized_page_map,
        replay_chunk_spans,
        separate_content_with_page_map,
    )

    import logging

    logging.getLogger("lightrag").setLevel(logging.WARNING)  # separate_content logs per call
    BYTES = Tokenizer("bytes", _ByteTokenizer())
    run(make_inputs(0))
    # Move import-time objects (lightrag/tiktoken/...) out of the cyclic GC's reach so full
    # collections triggered inside the timed region scan only workload objects.
    import gc

    gc.collect()
    gc.freeze()


def make_inputs(seed):
    rng = random.Random(seed)
    sep, sep_only = None, False
    cases = []
    while len(cases) < CASES:
        size = rng.randint(1, 24)
        overlap = rng.randint(0, size - 1)
        text, _, intervals = separate_content_with_page_map(_document(rng))
        sanitized, _ = build_sanitized_page_map(text, intervals)
        if not sanitized:
            continue
        chunks = chunking_by_token_size(BYTES, sanitized, sep, sep_only, overlap, size)
        cases.append((sanitized, chunks, sep, sep_only, overlap, size))
    # A few deliberately inconsistent cases so the None (disagreement) paths are exercised too.
    for i in range(0, CASES, 25):
        sanitized, chunks, sep, sep_only, overlap, size = cases[i]
        cases.append((sanitized, chunks[:-1], sep, sep_only, overlap, size))
        cases.append((sanitized + "x", chunks, sep, sep_only, overlap, size))
        cases.append((sanitized, chunks, sep, sep_only, size, size))  # step <= 0
    return cases


def run(inputs):
    out = []
    for sanitized, chunks, sep, sep_only, overlap, size in inputs:
        try:
            out.append(
                ("ok", replay_chunk_spans(BYTES, sanitized, chunks, sep, sep_only, overlap, size))
            )
        except Exception as e:  # noqa: BLE001
            out.append(("exc", type(e).__name__, str(e)))
    return out


def normalize(out):
    # Outputs are builtin lists/tuples/ints/None plus ("exc", class, message) records, so repr()
    # is an exact encoding of values, types (list vs tuple, int vs bool, None) and order, and is
    # ~10x cheaper than a nested JSON structure (keeps post-timed-region work small and stable).
    return [repr(r) for r in out]
