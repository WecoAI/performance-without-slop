"""Scalar pages plus the offline converters and serialization-contract scenarios.

Input construction and normalization are outside the measured region. Every cell
is retained, including its concrete type; mapping order and exception args are
observable. Imports select the implementation tree provided by the parent.
"""
import gc
import json
import random
import struct
import uuid
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum, IntEnum, StrEnum

TARGET_MODULES = ["office365.runtime.converters.value"]


class Number(IntEnum):
    zero = 0
    two = 2


class Text(StrEnum):
    word = "wire"
    ordinal = "2"


class Plain(Enum):
    number = 7
    text = "sent"
    ordinal = "03"


class IntHook(int):
    def to_json(self, profile):
        return ["int-hook", int(self), profile is None]


class StrHook(str):
    def to_json(self, profile):
        return ["str-hook", str(self), profile is None]


class FloatHook(float):
    def to_json(self, profile):
        return ["float-hook", float(self), profile is None]


class ListHook(list):
    def to_json(self, profile):
        return {"list-hook": tuple(self), "no-profile": profile is None}


class DictHook(dict):
    def to_json(self, profile):
        return ["dict-hook", tuple(self.items()), profile is None]


class PlainInt(int):
    pass


class PlainStr(str):
    pass


class Opaque:
    def __init__(self, label):
        self.label = label


class JsonProbe:
    """Observe both attribute lookups and the profile handed to a hook."""
    def __init__(self):
        self.trace = []

    @property
    def to_json(self):
        self.trace.append("lookup")
        def convert(profile):
            self.trace.append("called")
            return (b"hook output is not recursively converted", profile is None)
        return convert


class BrokenJson:
    def to_json(self, profile):
        raise ValueError("invalid model", 17)


class MissingJson:
    @property
    def to_json(self):
        raise AttributeError("missing")


class BrokenLookup:
    @property
    def to_json(self):
        raise RuntimeError("lookup failed")


class NonCallableJson:
    to_json = None


def setup():
    global target, V4JsonFormat, JsonLightFormat
    global PasswordProfile, UserProfile, User, ClientObjectCollection
    global ClientValueCollection, ClientResult, EmailAddress, Event, FieldType
    from office365.runtime.converters.value import serialize_value as target
    from office365.runtime.odata.v4.json_format import V4JsonFormat
    from office365.runtime.odata.v3.json_light_format import JsonLightFormat
    from office365.directory.users.password_profile import PasswordProfile
    from office365.directory.users.profile import UserProfile
    from office365.directory.users.user import User
    from office365.runtime.client_object_collection import ClientObjectCollection
    from office365.runtime.client_value_collection import ClientValueCollection
    from office365.runtime.client_result import ClientResult
    from office365.outlook.calendar.email_address import EmailAddress
    from office365.outlook.calendar.events.event import Event
    from office365.sharepoint.fields.type import FieldType
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    rng = random.Random(seed + (100000 if split == "test" else 0))
    profiles = (None, V4JsonFormat(), JsonLightFormat(), V4JsonFormat("none"))
    cells = []
    for index in range(4000):
        number = rng.randrange(-1000000, 1000000)
        cells.extend((f"Task {seed}/{index}", number, True, None,
                      f"person{number}@example.test", "Retail α", rng.randrange(50), False))
    rng.shuffle(cells)
    cases = []
    for profile in profiles:
        scalar_cases = [None, True, False, 0, -1, 2**90, "", "λ😀\x00", 0.0, -0.0,
                        1.25, float("inf"), float("-inf"), float("nan"), b"", "café".encode(),
                        b"\xff", uuid.UUID(int=rng.getrandbits(128)), date(2024, 2, 29),
                        datetime(2025, 1, 2, 3, 4, 5, 123456),
                        datetime(2025, 1, 2, tzinfo=timezone(timedelta(hours=5, minutes=30))),
                        timedelta(0), timedelta(days=-2, microseconds=123),
                        Number.zero, Number.two, Text.word, Text.ordinal, Plain.number,
                        Plain.text, Plain.ordinal, FieldType.Text, IntHook(3), StrHook("s"),
                        FloatHook(2.5), PlainInt(9), PlainStr("kept"), Decimal("1.230"),
                        2+3j, bytearray(b"raw"), Opaque("untouched"), MissingJson(),
                        BrokenJson(), BrokenLookup(), NonCallableJson(), JsonProbe(),
                        ListHook([b"still bytes", 2]), DictHook(a=b"still bytes"),
                        [], {}, (), {2: b"two", "one": (Number.two, None)},
                        OrderedDict([("z", [b"ok", {"when": date(2024, 1, 1)}]), ("a", ())])]
        cases.extend((value, profile) for value in scalar_cases)
        ctx = None  # Serialization is local; no transport context is needed.
        password = PasswordProfile(password=f"p{seed}", forceChangePasswordNextSignIn=True)
        user_profile = UserProfile()
        user_profile.set_property("accountEnabled", True)
        user_profile.set_property("passwordProfile", {"password": f"p{seed}", "forceChangePasswordNextSignIn": True})
        user_profile.set_property("__etag", 'W/"1"')
        user_profile.set_property("displayName", f"Person {seed}")
        user = ClientObjectCollection(ctx, User, None).create_typed_object(
            {"__etag": 'W/"1"', "__deferred": {"uri": "unused"}, "accountEnabled": True})
        email = EmailAddress("a@example.test", "A")
        event = Event(ctx).hydrate({"subject": f"S{seed}", "categories": ["b", "a"]})
        roundtrip = Event(ctx).hydrate(event.to_json())
        cases.extend((value, profile) for value in (
            password, user_profile, user, email, EmailAddress().hydrate(email.to_json()),
            ClientResult(ctx, email), ClientResult(ctx, "text"),
            ClientResult(ctx, EmailAddress()).hydrate({"address": "b@example.test"}),
            ClientValueCollection(str, ["b", "a"]), ClientValueCollection(str, []),
            ClientValueCollection(EmailAddress, [email]), event, roundtrip,
            {"nested": [password, {"id": uuid.UUID(int=seed % (2**128))}], "last": None}))
    # Match the reference benchmark: collect outside the measured call.
    gc.collect()
    return cells, profiles[1], cases


def run(inputs):
    cells, profile, cases = inputs
    bulk = [target(value, profile) for value in cells]
    checks = []
    for value, active_profile in cases:
        if isinstance(value, JsonProbe):
            value.trace.clear()
        try:
            result = target(value, active_profile)
            checks.append(("return", result, result is value,
                           list(value.trace) if isinstance(value, JsonProbe) else None))
        except Exception as exc:
            checks.append(("raise", type(exc).__module__, type(exc).__qualname__, exc.args, str(exc)))
    return bulk, checks


def normalize(out):
    """Type-tag all values and preserve insertion/sequence order, without repr addresses."""
    def pack(value):
        cls = type(value)
        if cls is str:
            return "s:" + value
        if cls is int:
            return "i:" + str(value)
        if cls is bool:
            return "b:1" if value else "b:0"
        if value is None:
            return "n:"
        tag = cls.__module__ + "." + cls.__qualname__
        if value is None:
            payload = None
        elif isinstance(value, Enum):
            payload = [value.name, pack(value.value)]
        elif isinstance(value, bool):
            payload = value
        elif isinstance(value, int):
            payload = str(value)
        elif isinstance(value, float):
            payload = struct.pack(">d", value).hex()
        elif isinstance(value, str):
            payload = str(value)
        elif isinstance(value, (bytes, bytearray)):
            payload = bytes(value).hex()
        elif isinstance(value, dict):
            payload = [[pack(k), pack(v)] for k, v in value.items()]
        elif isinstance(value, (list, tuple)):
            payload = [pack(v) for v in value]
        elif isinstance(value, (Decimal, complex, uuid.UUID, date, timedelta)):
            payload = str(value)
        elif hasattr(value, "__dict__"):
            payload = pack(vars(value))
        else:
            raise TypeError("Uncovered normalized type: " + tag)
        return [tag, payload]
    return json.dumps(pack(out), ensure_ascii=True, separators=(",", ":"))
