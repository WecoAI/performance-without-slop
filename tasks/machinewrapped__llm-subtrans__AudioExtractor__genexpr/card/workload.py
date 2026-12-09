"""Workload for machinewrapped/llm-subtrans::AudioExtractor.IsSilent (peak genexpr).
Mirrors tests/PySubtransTests/test_Transcription.py::TestSilenceGate::test_silent_audio_detected:
silent, tone and garbage chunks go through the production silence gate, plus realistic
chunk lengths, quiet room tone, fades, full-scale/negative-extreme peaks and odd WAV formats."""
import array
import io
import math
import random
import wave

TARGET_MODULES = ["PySubtrans.Transcription.AudioExtractor"]   # diagnostic only


def setup():
    global extractor
    from PySubtrans.SettingsType import SettingsType
    from PySubtrans.Transcription.AudioExtractor import AudioExtractor
    extractor = AudioExtractor(SettingsType())
    run(make_inputs(0, split="dev"))


def _wav(samples, rate=16000, width=2, channels=1):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        if width == 2:
            wav.writeframes(array.array('h', samples).tobytes())
        else:
            wav.writeframes(bytes(samples))
    return buffer.getvalue()


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    n = 16000 * 6
    chunks = []
    chunks.append((_wav([0] * n), None))                                    # digital silence
    tone = [int(10000 * math.sin(2.0 * math.pi * 440.0 * t / 16000)) for t in range(n)]
    chunks.append((_wav(tone), None))                                       # tone
    chunks.append((b"not-a-wav", None))                                     # garbage
    room = [r.randint(-60, 60) for _ in range(n)]
    chunks.append((_wav(room), None))                                       # room tone, below -40 dB
    chunks.append((_wav(room), -60.0))                                      # same, stricter threshold
    fade = [int(3000 * (1 - t / n) ** 4 * math.sin(t / 7.0)) for t in range(n)]
    chunks.append((_wav(fade), None))                                       # fade out
    neg = [r.randint(-200, 200) for _ in range(n)]
    neg[r.randrange(n)] = -32768                                            # negative extreme peak
    chunks.append((_wav(neg), None))
    neg2 = list(neg); neg2[r.randrange(n)] = 32767
    chunks.append((_wav(neg2), 0.0))
    near = [r.choice((-327, 327, 0)) for _ in range(n)]                     # exactly around -40 dB
    chunks.append((_wav(near), None))
    chunks.append((_wav(near), -40.0))
    chunks.append((_wav([0] * 8000 + [1] + [0] * 8000), -100.0))            # single tiny click
    chunks.append((_wav([-1] * 4000), -90.0))
    chunks.append((_wav([], rate=16000), None))                             # no frames
    chunks.append((_wav([0, 128, 255] * 100, width=1), None))               # 8-bit -> unreadable
    chunks.append((_wav([r.randint(-500, 500) for _ in range(2 * 16000)], rate=8000, channels=2), -35.0))
    chunks.append((_wav([0] * n)[:-1], None))                               # truncated
    for _ in range(8):                                                      # seed-dependent levels
        amp = r.choice((0, 1, 30, 100, 320, 330, 1000, 32767))
        chunks.append((_wav([r.randint(-amp, amp) for _ in range(16000)]),
                       r.choice((None, -80.0, -60.0, -40.0, -30.0, -10.0))))
    r.shuffle(chunks)
    return chunks


def run(inputs):
    out = []
    for audio, threshold in inputs:
        try:
            res = extractor.IsSilent(audio, threshold) if threshold is not None else extractor.IsSilent(audio)
            out.append(("ok", res))
        except Exception as e:  # noqa: BLE001 - exceptions are observable behaviour
            out.append(("err", type(e).__name__, str(e)))
    return out


def normalize(out):
    return [[item[0], type(item[1]).__name__ if item[0] == "ok" else item[1], item[1] if item[0] == "ok" else item[2]]
            for item in out]
