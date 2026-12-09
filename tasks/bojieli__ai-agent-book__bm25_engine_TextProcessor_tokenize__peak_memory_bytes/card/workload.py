"""Measure a single call on one of the repository's English chapters; the seed picks the chapter."""
import gc
import logging
import os
from pathlib import Path

TARGET_MODULES = ["bm25_engine"]


def setup():
    global processor
    import bm25_engine

    bm25_engine.logger.setLevel(logging.WARNING)
    processor = bm25_engine.TextProcessor()


def make_inputs(seed, reps=1, split="dev"):
    chapters = sorted((Path(os.environ["PERFORMBENCH_TREE"]) / "book-en").glob("chapter*.md"))
    offset, index = divmod(seed, len(chapters))
    # The measured text: one whole chapter, a different one for each seed.
    text = chapters[index].read_bytes().decode("utf-8")
    # The passage comes from another chapter and is only used by the output check.
    others = chapters[:index] + chapters[index + 1:]
    lines = others[offset % len(others)].read_text(encoding="utf-8").splitlines(keepends=True)
    start = (offset // len(others)) % max(1, len(lines) - 23)
    passage = "".join(lines[start:start + 24])
    gc.collect()
    return text, passage


def run(inputs):
    chapter, passage = inputs
    return processor.tokenize(chapter), passage


def checked_tokens(tokens):
    if type(tokens) is not list or any(type(token) is not str for token in tokens):
        raise TypeError("expected a list of strings")
    return tokens


def normalize(result):
    chapter_tokens, passage = result
    # The harness stops tracing before normalization. The passage is tokenized with both stop-word settings. It is
    # short on purpose: the evaluator limits the time a candidate may spend after the measured call.
    return [checked_tokens(chapter_tokens), checked_tokens(processor.tokenize(passage)),
            checked_tokens(processor.tokenize(passage, remove_stop_words=False))]


def evaluate_outputs(inputs, outputs, expected_outputs=None):
    """The shared peak_alloc_bytes backend supplies the traced sample in bytes."""
    if expected_outputs is not None and outputs != expected_outputs:
        raise ValueError("token sequence differs")
    return inputs["peak_alloc_bytes"]


def degrade_output(tokens):
    """Extra allocation work preserves the tokenizer's result."""
    return tokens
