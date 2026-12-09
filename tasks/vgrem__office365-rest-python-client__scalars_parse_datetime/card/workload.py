"""Scalar datetime conversions exercised by TestScalarConverters.

Batch distinct Graph/SharePoint wire values, including seven-digit .NET
fractions. Keep construction and complete output normalization outside run().
"""
import json
import random
from datetime import date, datetime, timedelta, timezone

TARGET_MODULES = ["office365.runtime.converters.scalars"]


class DateTimeSubclass(datetime):
    pass


def setup():
    global parse_datetime, wall_clock, iso_z
    from office365.runtime.converters.scalars import parse_datetime, wall_clock, iso_z
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed + (100000 if split == "test" else 0))
    values = []
    # Equal representation of UTC, fractional UTC, offsets and naive stamps.
    for i in range(4900):
        stamp = datetime(rng.randrange(1990, 2036), rng.randrange(1, 13),
                         rng.randrange(1, 29), rng.randrange(24),
                         rng.randrange(60), rng.randrange(60))
        text = stamp.isoformat()
        fraction = f"{rng.randrange(10000000):07d}"
        family = i % 7
        if family == 0:
            text += "Z"
        elif family in (1, 2, 6):
            text += "." + fraction + "Z"
        elif family == 3:
            text += "." + fraction + "+00:00"
        elif family == 4:
            text += "." + fraction + rng.choice(("-08:00", "+02:00", "+05:30", "-03:30"))
        values.append(text)
    # Native test literals plus boundary/compatibility cases for both parsers.
    values.extend([
        "2025-01-15T12:34:56.123456+00:00",
        "2026-10-21T09:05:30.0000000+02:00",
        "2026-10-21T09:05:30.1234567Z",
        None, datetime(2024, 2, 29, 1, 2, 3, 4),
        datetime(2024, 2, 29, 1, 2, 3, 4, timezone.utc),
        datetime(2024, 2, 29, 1, 2, 3, 4, timezone(timedelta(hours=5, minutes=30), "custom"), fold=1),
        DateTimeSubclass(2024, 2, 29, fold=1), datetime.min, datetime.max,
        "", "not a date", "2023-02-29", "2024-02-30", "2024-13-01",
        "0000-01-01", "0001-01-01", "9999-12-31", "2024-02-29",
        "2024-1-2T3:4:5Z", "2024-1-2", "2024-01-02t03:04:05z",
        "2024-01-02t03:04:05Z", "2024-01-02T03:04:05z",
        "2024-01-02 03:04:05", "2024-01-02T03:04", "2024-01-02T03",
        "20240102T030405", "2024-W01-2T03:04:05", "2024-01-02X03:04:05",
        "2024-01-02T03:04:05,123Z", "2024-01-02T03:04:05.Z",
        " 2024-01-02T03:04:05Z", "2024-01-02T03:04:05Z\n",
        "2024-01-02T24:00:00Z", "2024-01-02T03:04:60Z",
        "2024-01-02T03:04:05+24:00", "2024-01-02T03:04:05+00:60",
        0, 1, False, 3.25, b"2024-01-02", [], {}, date(2024, 1, 2),
    ])
    for digits in (0, 1, 2, 3, 5, 6, 7, 8, 12):
        frac = "".join(str(rng.randrange(10)) for _ in range(digits))
        for suffix in ("", "Z", "z", "+00:00", "-00:00", "+0530", "-08:00", "+02:30:15", "+02:30:15.25"):
            values.append("2024-02-29T03:04:05." + frac + suffix)
    for suffix in ("", "Z", "z", "+00:00", "-00:00", "+0530", "+02", "+02:30:15.25"):
        values.append("2024-02-29T03:04:05" + suffix)
    # Truncation has observable semantics even when characters after six digits
    # are malformed; changing accepted syntax would be a compatibility change.
    for frac in ("123456junk", "12345junk", "1234567.9", "abc", "0000000", "9999999"):
        for suffix in ("Z", "+01:00", ""):
            values.append("2024-02-29T03:04:05." + frac + suffix)
    rng.shuffle(values)
    wrappers = [
        "2026-10-21T09:05:30.0000000+02:00", "2026-10-21T09:05:30Z",
        "2026-10-21T09:05:30+02:00", "2026-10-21", None, "not a date",
        "2021-01-01T00:00:00+00:00", "2021-01-01T00:00:00",
        "2021-01-01T00:00:00.123Z", "", "2024-02-29T03:04:05-08:00",
    ]
    return values, wrappers


def run(inputs):
    values, wrappers = inputs
    output = []
    for function, items in ((parse_datetime, values), (wall_clock, wrappers), (iso_z, wrappers)):
        results = []
        for value in items:
            try:
                result = function(value)
                results.append(("return", result, result is value if isinstance(value, datetime) else None))
            except Exception as error:
                results.append(("raise", error, None))
        output.append(results)
    return output


def _type(value):
    cls = type(value)
    return cls.__module__ + "." + cls.__qualname__


def _value(value):
    if isinstance(value, datetime):
        zone = value.tzinfo
        return {"type": _type(value), "iso": value.isoformat(), "fold": value.fold,
                "fields": [value.year, value.month, value.day, value.hour, value.minute, value.second, value.microsecond],
                "zone_type": None if zone is None else _type(zone),
                "zone_repr": repr(zone), "zone_name": value.tzname(),
                "offset": _value(value.utcoffset()), "dst": _value(value.dst()),
                "utc_singleton": zone is timezone.utc}
    if isinstance(value, timedelta):
        return {"type": _type(value), "parts": [value.days, value.seconds, value.microseconds]}
    if isinstance(value, BaseException):
        return {"type": _type(value), "args": [_value(arg) for arg in value.args], "message": str(value)}
    if value is None or isinstance(value, (str, bool, int, float)):
        return {"type": _type(value), "value": value}
    raise TypeError("Unexpected output type: " + _type(value))


def normalize(out):
    # A single JSON string preserves the full typed structure while avoiding
    # hundreds of thousands of writes in the parent's streaming JSON encoder.
    values = [[[kind, _value(value), same] for kind, value, same in results] for results in out]
    return json.dumps(values, ensure_ascii=True, separators=(",", ":"))
