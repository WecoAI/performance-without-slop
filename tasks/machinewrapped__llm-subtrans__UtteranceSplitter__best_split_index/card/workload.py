"""Workload for machinewrapped/llm-subtrans::UtteranceSplitter._best_split_index.

Mirrors tests.PySubtransTests.test_Transcription.TestOverlongUtteranceSplitting: timed words with no
transcript go through TranscriptionLineBuilder.LinesForSegment, which splits each over-long utterance
with UtteranceSplitter.FitUtterance -> _best_split_index. Chunks are ~50s of speech (180 words at 0.28s,
under the 60s local chunk cap) with no sentence ends, so each chunk is one utterance cut at a 42-char limit.
Some chunks carry clause commas, straight/curly quotes, apostrophes, dashes, Spanish marks, CJK tokens,
punctuation-only tokens and irregular pauses so the joined lengths and boundary scores stay exercised.
"""
import random
from datetime import timedelta

TARGET_MODULES = ["PySubtrans.Transcription.UtteranceSplitter"]   # diagnostic only

WORDS = (
    "the", "a", "of", "to", "and", "in", "is", "that", "it", "for", "was", "on",
    "are", "with", "as", "his", "they", "be", "at", "one", "have", "this", "from",
    "or", "had", "by", "not", "but", "what", "all", "were", "we", "when", "your",
    "can", "said", "there", "use", "an", "each", "which", "she", "do", "how",
    "their", "if", "will", "up", "other", "about", "out", "many", "then", "them",
    "these", "so", "some", "her", "would", "make", "like", "him", "into", "time",
    "has", "look", "two", "more", "write", "go", "see", "number", "no", "way",
    "could", "people", "my", "than", "first", "water", "been", "call", "who",
)

# Tokens that change spacing or scoring without ending a sentence
EXTRAS = (
    "word,", "clause;", "list:", "dash-", "—", "\"quoted", "words\"", "\"", "it's", "l'", "don’t",
    "(aside", "note)", "¿what", "¡oh", "“fancy", "quote”", ",", "你好", "世界",
    "こんにちは", "、", "x", "Mr.", "e.g.", "…and", "'tis",
)

# Short tokens for utterances whose split hinges on joined lengths near min_split_chars
EDGE_TOKENS = (
    "\"", "\"a", "b\"", "ab", "x", "yz", "abc", "a,", ",", "'", "it's", "-", "\u2014", " ", "", " a", "b ",
    "\u00bf", "\u00a1", "(", ")", "\u201c", "\u201d", "\u4f60", "\u597d", "\u3002", "\u3001", "...", "go.", "Mr.",
)
EDGE_COUNT = 1000

CHUNK_WORDS = 180
CHUNK_COUNT = 24
STEP_MS = 280


def setup():
    global LineSettings, TranscriptionLineBuilder, TranscriptionSegment, WordTiming
    from PySubtrans.Transcription.LineSettings import LineSettings
    from PySubtrans.Transcription.TranscriptionLines import TranscriptionLineBuilder
    from PySubtrans.Transcription.TranscriptionSegment import TranscriptionSegment
    from PySubtrans.Transcription.WordTiming import WordTiming
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    chunks = []
    for chunk_index in range(CHUNK_COUNT):
        origin = chunk_index * CHUNK_WORDS * STEP_MS
        mixed = chunk_index % 3 != 0          # a third are plain, like the intake benchmark
        words = []
        t = origin
        for index in range(CHUNK_WORDS):
            if mixed and r.random() < 0.18:
                text = r.choice(EXTRAS)
            else:
                text = WORDS[(chunk_index + index + seed) % len(WORDS)]
            gap = 0
            if mixed and r.random() < 0.2:
                gap = r.choice((10, 40, 120, 250, 450))   # all below the 0.5s hard-boundary gap
            start = t + gap
            dur = STEP_MS if not mixed else r.choice((200, 240, 280, 300))
            words.append((text, start, start + dur))
            t = start + dur
        chunks.append((origin, t, words))

    # Short utterances spread over more than the 8s limit, so each must split however short its text
    edges = []
    for _ in range(EDGE_COUNT):
        words = []
        t = 0
        for _ in range(r.randint(2, 9)):
            start = t + r.choice((0, 0, 100, 300, 700, 1500))
            end = start + r.choice((500, 1000, 2000, 3000))
            words.append((r.choice(EDGE_TOKENS), start, end))
            t = end
        if t <= 8000:
            words.append(("end", t, 8500))
        edges.append(words)
    return {"chunks": chunks, "edges": edges}


def run(inputs):
    builder = TranscriptionLineBuilder(LineSettings(max_line_chars=42, max_line_seconds=8.0, min_split_chars=4))
    out = []
    for origin, finish, words in inputs["chunks"]:
        timings = [WordTiming(text=text, start=timedelta(milliseconds=s), end=timedelta(milliseconds=e))
                   for text, s, e in words]
        segment = TranscriptionSegment(start=timedelta(milliseconds=origin), end=timedelta(milliseconds=finish + 2000),
                                       language="English", words=timings)
        out.append(builder.LinesForSegment(segment))
    pieces = []
    for words in inputs["edges"]:
        timings = [WordTiming(text=text, start=timedelta(milliseconds=s), end=timedelta(milliseconds=e))
                   for text, s, e in words]
        position = {id(word): i for i, word in enumerate(timings)}
        pieces.append([[position.get(id(word), repr(word)) for word in piece]
                       for piece in builder.splitter.FitUtterance(timings)])
    return out, pieces


def normalize(result):
    out, pieces = result
    def td(v):
        return None if v is None else [type(v).__name__, v.days, v.seconds, v.microseconds]
    return [[[type(line).__name__, line.text, td(line.start), td(line.end), line.speaker, line.language,
              repr(getattr(line, "confidence", None)), len(getattr(line, "words", None) or [])]
             for line in lines] for lines in out] + [pieces]
