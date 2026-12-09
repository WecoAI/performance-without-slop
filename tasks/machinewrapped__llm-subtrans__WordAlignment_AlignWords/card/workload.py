"""Workload for machinewrapped/llm-subtrans::AlignWords.

Mirrors tests.PySubtransTests.test_Transcription.TestDerivedParts: a transcript segment with words but
no provider parts goes through TranscriptionLineBuilder.LinesForSegment, which cuts it into parts via
TranscriptCutter.Cut -> WordAlignment.AlignWords. The timed case is one long (~10 minute) near-verbatim
chunk, the size a Gemini/ElevenLabs request returns. Smaller noisy chunks (words dropped, inserted,
misspelt, recased, speaker changes, CJK) are aligned directly with AlignWords and also cut into lines,
so the exact matching blocks (not only the verbatim case) are checked.
"""
import random
from datetime import timedelta

TARGET_MODULES = ["PySubtrans.Transcription.WordAlignment"]   # diagnostic only

WORDS = (
    "the", "a", "of", "to", "and", "in", "is", "that", "it", "for", "was", "on",
    "are", "with", "as", "his", "they", "be", "at", "one", "have", "this", "from",
    "or", "had", "by", "not", "but", "what", "all", "were", "we", "when", "your",
    "can", "said", "there", "use", "an", "each", "which", "she", "do", "how",
    "their", "if", "will", "up", "other", "about", "out", "many", "then", "them",
    "these", "so", "some", "her", "would", "make", "like", "him", "into", "time",
    "has", "look", "two", "more", "write", "go", "see", "number", "no", "way",
    "could", "people", "my", "than", "first", "water", "been", "call", "who",
    "oil", "its", "now", "find", "long", "down", "day", "did", "get", "come",
    "made", "may", "part", "over", "new", "sound", "take", "only", "little",
    "work", "know", "place", "year", "live", "me", "back", "give", "most", "very",
    "after", "thing", "our", "just", "name", "good", "sentence", "man", "think",
    "say", "great", "where", "help", "through", "much", "before", "line", "right",
    "too", "mean", "old", "any", "same", "tell", "boy", "follow", "came", "want",
    "show", "also", "around", "form", "three", "small", "set", "put", "end",
    "does", "another", "well", "large", "must", "big", "even", "such", "because",
    "turn", "here", "why", "ask", "went", "men", "read", "need", "land",
    "different", "home", "us", "move", "try", "kind", "hand", "picture", "again",
    "change", "off", "play", "spell", "air", "away", "animal", "house", "point",
    "page", "letter", "mother", "answer", "found", "study", "still", "learn",
    "should", "world", "Dr", "Smith", "don't", "it's", "3.5", "100", "café",
)
CJK = "你好我们走吧朋友杀精人细佬今天天气很好他说不知道"


def setup():
    import logging
    logging.disable(logging.WARNING)            # long-line warnings are noise for timing
    global LineSettings, TranscriptionLineBuilder, TranscriptionSegment, WordTiming, AlignWords
    from PySubtrans.Transcription.LineSettings import LineSettings
    from PySubtrans.Transcription.TranscriptionLines import TranscriptionLineBuilder
    from PySubtrans.Transcription.TranscriptionSegment import TranscriptionSegment
    from PySubtrans.Transcription.WordTiming import WordTiming
    from PySubtrans.Transcription.WordAlignment import AlignWords
    run(make_inputs(0, split="dev"))


def _verbatim_chunk(r, count, step_ms=260):
    """Spoken words in order; the transcript is the same words with sentence stops every ~18 words."""
    offset = r.randrange(len(WORDS))
    parts, words = [], []
    for index in range(count):
        token = WORDS[(offset + index) % len(WORDS)]
        stop = index and index % 18 == 0
        parts.append((token.capitalize() if index % 18 == 1 else token) + ("." if stop else ""))
        start = step_ms * index
        words.append((token, start, start + 240, None))
    return " ".join(parts), words


def _noisy_chunk(r, count, step_ms=280):
    """Transcript and words disagree here and there: dropped, inserted, misspelt and recased words, speakers."""
    parts, words = [], []
    speaker = "A"
    t = 0
    for index in range(count):
        token = r.choice(WORDS)
        if r.random() < 0.03:
            speaker = "B" if speaker == "A" else "A"
        roll = r.random()
        text_token = token
        word_token = token
        if roll < 0.04:
            word_token = None                       # words missed it
        elif roll < 0.07:
            text_token = None                       # transcript left it out
        elif roll < 0.10:
            word_token = token[:-1] + r.choice("xyzq") if len(token) > 1 else "q"
        elif roll < 0.13:
            word_token = token.upper()
        elif roll < 0.15:
            word_token = r.choice(CJK)
        if text_token is not None:
            end_mark = r.choice([".", "?", "!", ",", ""]) if r.random() < 0.08 else ""
            parts.append(text_token + end_mark)
        if word_token is not None:
            gap = 1500 if r.random() < 0.02 else 0
            t += gap
            words.append((word_token, t, t + 240, speaker))
            t += step_ms
        if r.random() < 0.01:
            words.append((r.choice([".", "?", "，"]), t, t + 60, speaker))
    return " ".join(parts), words


def _cjk_chunk(r, count):
    chars = [r.choice(CJK) for _ in range(count)]
    text, words, t = [], [], 0
    for index, char in enumerate(chars):
        text.append(char)
        if r.random() < 0.06:
            text.append(r.choice("。，？！"))
        if r.random() < 0.05:
            continue
        words.append((char if r.random() > 0.05 else r.choice(CJK), t, t + 200, None))
        t += 200 + (2000 if r.random() < 0.03 else 0)
    return "".join(text), words


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    big_text, big_words = _verbatim_chunk(r, 2400)
    noisy = [_noisy_chunk(r, n) for n in (150, 300)]
    cjk = [_cjk_chunk(r, n) for n in (60, 200)]
    small = [
        ("Dr. Smith arrived. He sat down.", [(w, i * 400, (i + 1) * 400, None) for i, w in
                                              enumerate(["Dr", "Smith", "arrived", "He", "sat", "down"])]),
        ("杀精人，细佬。", [("杀", 0, 200, None), ("精", 200, 400, None), ("细", 600, 800, None), ("佬", 800, 1000, None)]),
        ("你好。我们走吧！", [("你", 0, 200, None), ("好", 200, 400, None), ("我", 1500, 1700, None),
                          ("们", 1700, 1900, None), ("走", 1900, 2100, None), ("吧", 2100, 2300, None)]),
        ("你好？走吧。", [("你", 0, 100, None), ("好", 100, 200, None), ("？", 1200, 1300, None),
                       ("走", 3000, 3200, None), ("吧", 3200, 3400, None)]),
        ("", [("x", 0, 100, None)]),
        ("No words here.", []),
        ("!!! ...", [("hello", 0, 100, None)]),
    ]
    return {"segments": [(big_text, big_words)] + noisy + cjk + small,
            "direct": noisy + cjk + small}


def _w(spec):
    text, start, end, speaker = spec
    return WordTiming(text=text, start=timedelta(milliseconds=start), end=timedelta(milliseconds=end), speaker=speaker)


def _line(seg):
    return [seg.start.total_seconds(), seg.end.total_seconds(), seg.text, seg.speaker, seg.language,
            seg.confidence, len(seg.words), len(seg.parts)]


def run(inputs):
    builder = TranscriptionLineBuilder(LineSettings(max_line_chars=120, max_line_seconds=4.0, min_split_chars=3))
    out = {"lines": [], "aligned": []}
    for text, specs in inputs["segments"]:
        segment = TranscriptionSegment(start=timedelta(seconds=100), end=timedelta(seconds=100 + 900),
                                       text=text, language="English", words=[_w(s) for s in specs])
        try:
            out["lines"].append(["ok", [_line(seg) for seg in builder.LinesForSegment(segment)]])
        except Exception as e:
            out["lines"].append(["err", type(e).__name__, str(e)])
    for text, specs in inputs["direct"]:
        words = [_w(s) for s in specs]
        position = {id(w): i for i, w in enumerate(words)}
        try:
            aligned = AlignWords(text, words)
            out["aligned"].append(["ok", [[type(a).__name__, position.get(id(a.word), -1),
                                           a.word.text, a.word.start.total_seconds(), a.word.end.total_seconds(),
                                           a.word.speaker, type(a.start).__name__, a.start, a.end,
                                           type(a.matched).__name__, a.matched] for a in aligned]])
        except Exception as e:
            out["aligned"].append(["err", type(e).__name__, str(e)])
    return out


def normalize(out):
    return out
