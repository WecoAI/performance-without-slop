"""Workload for ashuttl/linecast::char_widths.

Mirrors tests/test_weather_narrative.py::TestNarrativePacking::
test_no_line_ever_overruns_the_terminal: narrative_lines() wrapped at every
width in range(24, 140, 7), each line measured with visible_len().  The same
paragraph is also produced in a few non-Latin languages (CJK wide forms,
Devanagari marks/viramas, Arabic) and a small direct char_widths() pass runs
in both width models, so every branch of char_widths is checked for equality.
"""
from datetime import datetime

TARGET_MODULES = ["linecast.terminal.textwidth"]   # diagnostic only

NOON = datetime(2026, 7, 15, 12, 0)
DAILY = {
    "sunrise": ["2026-07-15T05:40"],
    "sunset": ["2026-07-15T20:55"],
    "temperature_2m_max": [86],
}
DATA = {
    "current": {"temperature_2m": 40, "apparent_temperature": 30,
                "relative_humidity_2m": 70, "wind_speed_10m": 18,
                "weather_code": 3},
    "daily": dict(DAILY, temperature_2m_max=[60, 62, 63]),
    "hourly": {},
}
LANGS = ["en", "en", "en", "ja", "hi", "ar", "zh"]
CORPUS = [
    "plain ascii text, 12m/s #\ufe0f1\ufe0f\t\x7f~",
    "र्षा क्षि नमस्ते",
    "☁️ \U0001f327️ \U0001f311 \U000f0590 ",
    "東京では雨！（午後）",
    "​‌‍⁠﻿­؀‎‏⁦x⁩",
    "สวัสดี مَرْحَبًا",
    "é⃝ ä️️ \U00020000 \U0001fb00 \U0001faff",
    "",
]
REPS = 8


def setup():
    global narrative_lines, WeatherRuntime, tw
    from linecast._runtime import WeatherRuntime
    from linecast.weather.narrative import narrative_lines
    from linecast.terminal import textwidth as tw
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    # Seed 0 / dev is the benchmark's own widths; other seeds shift them.
    off = (seed if split == "dev" else seed + 3) % 7
    return {"widths": list(range(24 + off, 140, 7)), "langs": LANGS, "reps": REPS}


def _runtime(lang):
    return WeatherRuntime(live=False, icons="plain", lang=lang, oneline=False,
                          celsius=False, metric=False, shading=False)


def run(inputs):
    out = []
    rts = [_runtime(lang) for lang in inputs["langs"]]
    for rep in range(inputs["reps"]):
        for rt in rts:
            for width in inputs["widths"]:
                lines = narrative_lines(DATA, NOON, width, rt)
                lens = [tw.visible_len(line) for line in lines]
                if rep == 0:
                    out.append((rt.lang, width, lines, lens))
    direct = []
    for capped in (False, True):
        tw.set_cluster_capped(capped)
        try:
            for s in CORPUS:
                direct.append((capped, s, tw.char_widths(s)))
        finally:
            tw.set_cluster_capped(False)
    out.append(direct)
    return out


def _norm(x):
    if isinstance(x, (list, tuple)):
        return [type(x).__name__, [_norm(v) for v in x]]
    return [type(x).__name__, x]


def normalize(out):
    return _norm(out)
