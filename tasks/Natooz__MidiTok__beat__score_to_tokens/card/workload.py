"""BEAT round trip from test_one_track_midi_to_tokens_to_midi[BEAT-Maestro_8.mid]."""
from copy import deepcopy
from pathlib import Path
import json
import random
import sys

TARGET_MODULES = ["miditok.tokenizations.beat"]


def setup():
    global miditok, np, Score, Track, Note, Tempo, TimeSignature, KeySignature
    global tokenizer, variants, source
    import miditok
    import numpy as np
    from symusic import Score, Track, Note, Tempo, TimeSignature, KeySignature

    root = Path(miditok.__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    from tests.test_tokenize import TOK_PARAMS_ONE_TRACK
    from tests.utils_tests import adapt_ref_score_before_tokenize

    params = deepcopy(next(p for name, p in TOK_PARAMS_ONE_TRACK if name == "BEAT"))
    tokenizer = miditok.BEAT(miditok.TokenizerConfig(**params))
    source = Score(root / "tests/MIDIs_one_track/Maestro_8.mid")
    adapt_ref_score_before_tokenize(source, tokenizer)
    variants = [
        miditok.BEAT(miditok.TokenizerConfig(
            use_velocities=velocities, use_pitchdrum_tokens=drums,
            use_tempos=True, use_key_signatures=True,
            time_signature_range={2: [2], 4: [3, 4], 8: [3, 6], 16: [3]},
        ))
        for velocities in (False, True) for drums in (False, True)
    ]
    run(make_inputs(0))
    # Outputs contain no reference cycles. Avoid GC phase shifts between samples.
    import gc
    gc.collect()
    gc.disable()


def make_inputs(seed):
    rng = random.Random(seed)
    # Keep the complete named benchmark, plus short seeded regression cases.
    cases = [(tokenizer, source.copy())]
    for i, tok in enumerate(variants):
        score = Score(480)
        score.time_signatures = [TimeSignature(0, 3, 16), TimeSignature(360, 2, 2),
                                 TimeSignature(2280, 3, 8)]
        score.tempos = [Tempo(0, 120), Tempo(240, 90), Tempo(300, 100)]
        score.key_signatures = [KeySignature(0, -1, 0), KeySignature(240, 2, 1),
                                KeySignature(2500, -3, 0)]
        pitch = rng.randrange(55, 73)
        score.tracks = [
            Track(program=24, notes=[Note(0, 3600, pitch, rng.randrange(40, 121))]),
            Track(notes=[Note(330, 270, pitch + 3, 80), Note(360, 240, pitch + 3, 90),
                         Note(2040, 300, pitch - 4, 65)]),
            Track(notes=[Note(480, 240, pitch - 7, 70), Note(3000, 120, pitch, 100)]),
            Track(is_drum=True, notes=[Note(0, 120, 36, 100), Note(2280, 60, 42, 60)]),
            Track(is_drum=True, notes=[Note(480, 120, 38, 90)]),
        ]
        if i % 2:
            rng.shuffle(score.tracks)
        cases.append((tok, score))
    cases.append((variants[seed % len(variants)], Score(480)))
    return cases


def run(inputs):
    outputs = []
    for tok, score in inputs:
        try:
            sequence = tok(score)
            decoded = tok(sequence)
            errors = tok.tokens_errors(sequence)
            outputs.append(("ok", sequence, decoded, errors, score))
        except Exception as exc:
            outputs.append(("exception", type(exc).__module__, type(exc).__qualname__, str(exc), score))
    return outputs


def _type(value):
    cls = type(value)
    return f"{cls.__module__}.{cls.__qualname__}"


def normalize(out):
    """Preserve all sequence fields, event fields, scalar types, and score contents."""
    def norm(value):
        tag = _type(value)
        if value is None or type(value) in (str, int, float, bool):
            return [tag, value]
        if isinstance(value, np.generic):
            return [tag, value.item()]
        if isinstance(value, (list, tuple)):
            if not value:
                return [tag, []]
            first_type = type(value[0])
            if first_type in (str, int, float, bool, type(None)) and all(
                type(item) is first_type for item in value
            ):
                return [tag, _type(value[0]), list(value)]
            if isinstance(value[0], np.generic) and all(
                type(item) is first_type for item in value
            ):
                return [tag, _type(value[0]), [item.item() for item in value]]
            if isinstance(value[0], miditok.Event) and all(
                type(item) is first_type for item in value
            ):
                names = tuple(vars(value[0]))
                if all(tuple(vars(item)) == names for item in value):
                    return [tag, _type(value[0]), list(names),
                            [norm([getattr(item, name) for item in value]) for name in names]]
            return [tag, [norm(item) for item in value]]
        if isinstance(value, dict):
            return [tag, [[norm(k), norm(v)] for k, v in value.items()]]
        if isinstance(value, (miditok.TokSequence, miditok.Event)):
            return [tag, norm(vars(value))]
        if tag.startswith("symusic."):
            if hasattr(value, "ticks_per_quarter"):
                names = ("ticks_per_quarter", "ttype", "tempos", "time_signatures",
                         "key_signatures", "markers", "tracks")
            elif hasattr(value, "program"):
                names = ("name", "program", "is_drum", "ttype", "notes", "controls",
                         "pedals", "pitch_bends", "lyrics")
            elif hasattr(value, "__iter__"):
                if len(value) and hasattr(value[0], "time"):
                    names = tuple(name for name in ("time", "duration", "pitch", "velocity",
                        "qpm", "mspq", "numerator", "denominator", "key", "tonality",
                        "number", "value", "text", "ttype") if hasattr(value[0], name))
                    return [tag, norm([_type(item) for item in value]), list(names),
                            [norm([getattr(item, name) for item in value]) for name in names]]
                return [tag, [norm(item) for item in value]]
            elif hasattr(value, "time"):
                names = tuple(name for name in ("time", "duration", "pitch", "velocity",
                    "qpm", "mspq", "numerator", "denominator", "key", "tonality",
                    "number", "value", "text", "ttype") if hasattr(value, name))
            else:
                return [tag, str(value)]
            return [tag, [[name, norm(getattr(value, name))] for name in names]]
        raise TypeError(f"Unsupported observable result: {tag}")
    # Keep the complete typed representation, encoded losslessly in one string.
    # This avoids the harness writer visiting every nested scalar in Python.
    return json.dumps(norm(out), ensure_ascii=True, separators=(",", ":"))
