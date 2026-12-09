"""Workload for smittix/intercept::MorseDecoder.process_block (utils/morse.py).

The measured calls follow the project's own callers of process_block:
  * decode_morse_wav_file (utils/morse.py:806-861; routes/morse.py:957 calls it at 8 kHz):
    the recording is cut into 2048-sample (4096-byte) chunks, one process_block call each,
    then flush();
  * morse_decoder_thread (utils/morse.py:975 CHUNK = 4096, os.read(fd, CHUNK) at :1026,
    process_block(data) at :1147): pipe reads of at most 4096 bytes, at 22050 Hz in Goertzel
    mode and 48000 Hz in envelope mode (routes/morse.py:326-329);
  * tests/test_morse.py:250-284: a few seconds of clean CW handed over in one call.
Timing is dominated by the chunked recordings (noisy keyed CW; text, speed, tone, level, fading,
noise and read sizes come from the per-sample seed). The small clean cases keep the edges
(digital silence, empty input, stray byte, odd byte counts, pending samples, flush) under the oracle.
"""
import numpy as np

TARGET_MODULES = ["utils.morse"]   # diagnostic only

SR = 8000
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def setup():
    global MorseDecoder, CHAR_TO_MORSE
    from utils.morse import MorseDecoder, CHAR_TO_MORSE
    run(make_inputs(0, split="dev"))


def _text(rng, n_words):
    return " ".join("".join(ALPHABET[int(i)] for i in rng.integers(0, len(ALPHABET), int(rng.integers(2, 7))))
                    for _ in range(n_words))


def _keying(text, wpm, sr, rng=None, lead=0.3):
    """On/off keying of `text` as a bool array (standard 1/3/7 dit spacing; hand-keying jitter with rng)."""
    dit = 1.2 / wpm
    parts = [(False, lead)]
    words = text.split()
    for wi, word in enumerate(words):
        for ci, ch in enumerate(word):
            code = CHAR_TO_MORSE[ch]
            for ei, el in enumerate(code):
                parts.append((True, dit if el == "." else 3 * dit))
                if ei < len(code) - 1:
                    parts.append((False, dit))
            if ci < len(word) - 1:
                parts.append((False, 3 * dit))
        if wi < len(words) - 1:
            parts.append((False, 7 * dit))
    parts.append((False, lead))
    out = []
    for on, dur in parts:
        if rng is not None:
            dur *= float(rng.uniform(0.9, 1.1))
        out.append(np.full(int(sr * dur), on, dtype=bool))
    return np.concatenate(out)


def _to_pcm(audio):
    return (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def _recording(rng, seconds, sr, wpm, tone, noise, carrier=False):
    """Noisy keyed CW (or, with carrier=True, the AM-demodulated on/off level) of exactly `seconds`."""
    n = int(sr * seconds)
    key = _keying(_text(rng, int(seconds * wpm / 40) + 4), wpm, sr, rng)
    key = np.resize(key, n) if len(key) < n else key[:n]
    t = np.arange(n, dtype=np.float64) / sr
    level = float(rng.uniform(0.25, 0.6)) * (1.0 + 0.3 * np.sin(2.0 * np.pi * float(rng.uniform(0.05, 0.3)) * t))
    wave_ = 1.0 if carrier else np.sin(2.0 * np.pi * tone * t + float(rng.uniform(0.0, 6.28)))
    return _to_pcm(level * wave_ * key + rng.normal(0.0, noise, n))


def _clean(text, wpm, tone):
    """tests/test_morse.py generate_morse_audio: pure tone and digital silence. Callers pass a tone a few Hz off
    the nominal one: at exactly 700 Hz a 160-sample block holds whole cycles, the side-band magnitudes cancel to
    about 1e-5 and the "snr" the decoder reports is then rounding noise in its last digits."""
    key = _keying(text, wpm, SR)
    t = np.arange(len(key), dtype=np.float64) / SR
    return (0.8 * 32767 * np.sin(2 * np.pi * tone * t) * key).astype("<i2").tobytes()


def _split(pcm, step):
    return [pcm[j:j + step] for j in range(0, len(pcm), step)]


def _pipe_reads(pcm, rng):
    """os.read(fd, 4096) on a pipe: mostly full reads, some short ones (odd sizes too)."""
    out, j = [], 0
    while j < len(pcm):
        k = 4096 if rng.random() < 0.8 else int(rng.integers(1, 4096))
        out.append(pcm[j:j + k])
        j += k
    return out


def make_inputs(seed, split="dev"):
    s = seed if split == "dev" else seed + 100_000
    rng = np.random.default_rng(s)
    cases = []

    def gate():      # the route's "signal_gate" setting (routes/morse.py:945, 971); without it the decoder
        # keys on the noise between elements
        return round(float(rng.uniform(0.4, 0.6)), 2)

    # decode_morse_wav_file with the route's default tone tracking and auto WPM; tone off the nominal 700 Hz.
    wpm = int(rng.integers(14, 27))
    pcm = _recording(rng, 60, SR, wpm, 700.0 + float(rng.uniform(-45.0, 45.0)), float(rng.uniform(0.03, 0.08)))
    cases.append({"cfg": dict(tone_freq=700.0, wpm=15, min_signal_gate=gate()), "chunks": _split(pcm, 4096),
                  "flush": True})
    # decode_morse_wav_file with the tone and speed set and locked by the user, weaker signal.
    wpm = int(rng.integers(12, 25))
    tone = float(rng.integers(500, 901))
    pcm = _recording(rng, 60, SR, wpm, tone, float(rng.uniform(0.08, 0.16)))
    cases.append({"cfg": dict(tone_freq=tone, wpm=wpm, auto_tone_track=False, tone_lock=True, wpm_mode="manual",
                              wpm_lock=True, min_signal_gate=gate()), "chunks": _split(pcm, 4096), "flush": True})
    # morse_decoder_thread, Goertzel mode: 22050 Hz, pipe reads.
    wpm = int(rng.integers(14, 27))
    pcm = _recording(rng, 20, 22050, wpm, 700.0 + float(rng.uniform(-30.0, 30.0)), float(rng.uniform(0.03, 0.1)))
    cases.append({"cfg": dict(sample_rate=22050, tone_freq=700.0, wpm=15, min_signal_gate=gate()),
                  "chunks": _pipe_reads(pcm, rng)})
    # morse_decoder_thread, envelope mode: 48000 Hz AM-demodulated on/off level.
    wpm = int(rng.integers(12, 23))
    pcm = _recording(rng, 8, 48000, wpm, 0.0, float(rng.uniform(0.01, 0.04)), carrier=True)
    cases.append({"cfg": dict(sample_rate=48000, tone_freq=700.0, wpm=wpm, detect_mode="envelope",
                              min_signal_gate=gate()),
                  "chunks": _pipe_reads(pcm, rng)})

    def off():       # operator tone a few Hz off the nominal one (see _clean)
        return float(rng.choice((-1.0, 1.0)) * rng.uniform(6.0, 22.0))

    # tests/test_morse.py: a short clean clip in one call (auto WPM from a wrong start value).
    cases.append({"cfg": dict(tone_freq=700.0, wpm=12, wpm_mode="auto"),
                  "chunks": [_clean(_text(rng, 3), int(rng.integers(15, 23)), 700.0 + off())], "flush": True})
    # Clean clips through the file decoder's chunking, with the edge inputs.
    for i, tone in enumerate((700.0, 650.0)):
        wpm = int(rng.integers(13, 23))
        pcm = _clean(_text(rng, 5), wpm, tone + off())
        chunks = _split(pcm, 4096)
        chunks.insert(1, b"")          # empty input
        chunks.insert(2, b"\x01")      # single stray byte (dropped)
        chunks.append(pcm[:333])       # odd byte count, partial block left pending
        cfg = dict(tone_freq=tone, wpm=wpm, auto_tone_track=(i == 1), wpm_mode=("auto" if i == 1 else "manual"))
        cases.append({"cfg": cfg, "chunks": chunks, "flush": True})
    return cases


def run(inputs):
    out = []
    for case in inputs:
        cfg = dict(case["cfg"])
        dec = MorseDecoder(sample_rate=cfg.pop("sample_rate", SR), **cfg)
        calls = []
        for chunk in case["chunks"]:
            try:
                calls.append(("ok", dec.process_block(chunk)))
            except Exception as e:  # noqa: BLE001
                calls.append(("err", type(e).__name__, str(e)))
        tail = dec.flush() if case.get("flush") else None
        out.append((calls, tail, dec.get_metrics()))
    return out


def _norm(obj):
    if isinstance(obj, dict):
        return {k: ("<ts>" if k == "timestamp" else _norm(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [type(obj).__name__] + [_norm(v) for v in obj]
    if isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return obj
    if isinstance(obj, (int, float)):
        return [type(obj).__name__, obj]
    return ["<" + type(obj).__module__ + "." + type(obj).__name__ + ">", repr(obj)]


def normalize(out):
    return _norm(out)
