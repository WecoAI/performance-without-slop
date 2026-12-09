"""Replay test_delete_all through the production flair API, plus parser coverage.

Only the HTTP request boundary is replaced. Recorded JSON, pagination, CSV batching,
Objector dispatch, and model construction retain production behavior. All input
payloads are decoded afresh so repeated runs and duplicate-work controls are safe.
"""
import gc
import json
import random
from datetime import datetime
from pathlib import Path

TARGET_MODULES = ["praw.objector"]


class CaseInsensitiveDict(dict):
    """A mapping whose membership semantics differ from key iteration."""

    def __contains__(self, key):
        return any(existing.casefold() == key.casefold() for existing in self)


def setup():
    global reddit, recordings, guards
    # Keep cyclic-GC scheduling from coupling a timed sample to normalization.
    # Reference counting remains active; cycles are collected before each input.
    gc.disable()
    import praw
    reddit = praw.Reddit(client_id="fixture", client_secret="fixture", user_agent="offline harness",
                         username="fixture", password="fixture",
                         check_for_updates=False, check_for_async=False)
    reddit.read_only = False
    root = Path(praw.__file__).resolve().parents[1] / "tests/integration/cassettes"

    def bodies(name):
        cassette = json.loads((root / (name + ".json")).read_text())
        return [(item["request"]["method"], item["response"]["body"]["string"])
                for item in cassette["interactions"]
                if "/api/v1/access_token" not in item["request"].get("uri", "")]

    recordings = bodies("TestSubredditFlair.test_delete_all")
    guards = []
    for name in ["TestModmailConversation.test_reply", "TestSubredditModmail.test_conversations",
                 "TestDraft.test_list", "TestAnnouncementHelper.test_call",
                 "TestSubredditWidgets.fetch_widgets", "TestModNotes.test_create_note__submission"]:
        guards.extend(body for _, body in bodies(name)[:2])
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    gc.collect()  # Input construction is outside the parent-timed region.
    rng = random.Random(seed)
    name = "user_" + str(rng.randrange(100000))
    # Complete shapes, partial shapes, and overlapping shapes preserve precedence.
    cases = [None, True, False, [], {}, {"user": name},
             {"user": name, "status": "ok", "errors": {}, "ok": False},
             {"json": {"errors": None}}, {"json": {"errors": []}},
             {"json": {"errors": [["BAD_NAME", "invalid name", "name"]]}},
             {"kind": "all", "short_name": "rule", "violation_reason": "reason"},
             {"actionTypeId": 1, "author": None, "date": "2020-01-01T00:00:00Z", "id": "a"},
             {"bodyMarkdown": "message", "isInternal": False, "id": "a"},
             {"isAdmin": False, "isDeleted": False, "id": "a", "isMod": True, "name": name},
             {"banStatus": {}, "muteStatus": {}, "recentComments": {}, "created": "yesterday", "name": name},
             {"displayName": "example", "id": "a", "type": "subreddit"},
             {"date": 1, "id": "a", "name": name},
             {"id": "a", "name": name, "permissions": ["all"]},
             {"text": "label", "url": "https://example.org"},
             {"text": "label", "url": "https://example.org", "color": "#ffffff"},
             {"text": "label", "url": "https://example.org", "linkUrl": "https://example.org"},
             {"children": [], "text": "submenu"},
             {"height": 20, "width": 30, "url": "https://example.org/image"},
             {"isSubscribed": True, "name": "example", "subscribers": 12},
             {"authorFlairType": "text", "name": name},
             {"parent_id": "t3_abc", "id": "def", "body": "comment"},
             {"collection_id": "abc", "title": "collection"},
             {"moderators": {"a": {"name": name, "modPermissions": {"all": True}}},
              "moderatorIds": ["a"], "allUsersLoaded": True, "subredditId": "t5_abc"},
             {"username": name}, {"username": name, "name": "old", "user": "other"},
             {"mod_permissions": ["all"], "name": "t5_abc", "sr": "example", "subscribers": 3},
             {"after": None, "before": None, "data": []},
             {"after": None, "before": None, "data": [{"id": "a", "subject": "x", "sent_at": 1}]},
             {"body_html": "<p>x</p>", "permalink": "/a", "sent_at": 1, "subject": "x", "id": "a"},
             {"drafts": [], "subreddits": []},
             {"mod_action_data": {}, "user_note_data": {}, "operator": name, "subreddit": "example", "user": name, "id": "a"},
             {"created": {"mod_action_data": {}, "user_note_data": {}, "operator": name, "subreddit": "example", "user": name, "id": "a"}},
             {"messages": {}, "modActions": {}, "conversation": {"objIds": [], "authors": [], "owner": None, "participant": None, "id": "a"}},
             {"messages": [], "modActions": [], "objIds": [], "authors": [], "owner": None, "participant": None, "id": "a"},
             {"legacyFirstMessageId": "x", "state": "new", "objIds": [], "authors": [], "owner": None, "participant": None, "id": "a"},
             {"conversationIds": [], "conversations": {}, "messages": {}},
             {"messages": {}, "modActions": {}, "conversation": {}, "conversations": {}},
             {"text": "precedence", "url": "https://example.org", "height": 1, "width": 1},
             {"parent_id": "t3_abc", "id": "def", "username": name}]
    # Announcement entries are not guaranteed to be mappings. Preserve both
    # iterable-key dispatch and the precise exceptions for malformed entries.
    for entry in ["id subject sent_at", None, 17, False, [], {},
                  ["id", "subject", "sent_at"], [["id"], "subject", "sent_at"],
                  {"id": "a", "subject": "x"}]:
        cases.append({"after": None, "before": None, "data": [entry]})
    cases.append({"after": None, "before": None,
                  "data": [{"id": "a", "subject": "x", "sent_at": 1}, None]})
    for case in list(cases):
        if isinstance(case, dict) and len(case) > 1:
            for key in case:
                cases.append({k: v for k, v in case.items() if k != key})
    # Exercise arbitrary insertion order as well as values on every evaluator seed.
    for case in cases:
        if isinstance(case, dict):
            items = list(case.items())
            rng.shuffle(items)
            case.clear()
            case.update(items)
    rng.shuffle(cases)
    probes = [(False, raw) for raw in guards + [json.dumps(case) for case in cases]]
    # Set predicates consume keys, even for dict subclasses with custom
    # membership behavior. These are normal objectify API inputs as well.
    for case in [{"Text": "label", "Url": "https://example.org"},
                 {"Parent_ID": "t3_abc", "id": "def"},
                 {"Date": 1, "Id": "a", "Name": name},
                 {"After": None, "Before": None, "Data": []},
                 {"user": name}, {"text": "label", "url": "https://example.org"}]:
        probes.append((True, json.dumps(case)))
    rng.shuffle(probes)
    return recordings, probes


def run(inputs):
    recorded, probes = inputs
    requests = []
    payloads = []
    cursor = 0

    def request(**kwargs):
        nonlocal cursor
        requests.append(kwargs)
        method, raw = recorded[cursor]
        cursor += 1
        if kwargs["method"] != method:
            raise AssertionError("recorded HTTP method mismatch")
        data = json.loads(raw)
        payloads.append(data)
        return data

    reddit.request = request
    result = reddit.subreddit("fixture_subreddit").flair.delete_all()
    if cursor != len(recorded):
        raise AssertionError("not all recorded responses consumed")
    # Accidental lazy model fetches in guard cases must fail, never hit the network.
    def no_network(**kwargs):
        raise RuntimeError("unexpected request during objectification")
    reddit.request = no_network
    outcomes = []
    for subclass, raw in probes:
        data = json.loads(raw)
        if subclass:
            data = CaseInsensitiveDict(data)
        try:
            value = reddit._objector.objectify(data=data)
        except Exception as error:
            outcomes.append(("error", type(error).__module__, type(error).__qualname__, str(error), error.args, data))
        else:
            outcomes.append(("ok", value, data))
    return result, requests, payloads, outcomes


def normalize(out):
    """Lossless record stream with per-output type and string dictionaries.

    Record kinds: 0 scalar, 1 reference, 2 client, 3 datetime, 4 mapping,
    5 sequence, 6 object. Scalars carry a type index and a value (a string
    dictionary index for strings). Containers carry their concrete type and
    length, followed by their ordered contents. Object state and back-references
    retain mutations and aliases. The tables avoid repeatedly serializing long
    type names, mapping keys and response text without dropping any values.
    """
    seen = {}
    records = []
    types = []
    type_ids = {}
    strings = []
    string_ids = {}

    def walk(value):
        typ = type(value)
        tag = type_ids.get(typ)
        if tag is None:
            tag = len(types)
            type_ids[typ] = tag
            types.append(typ.__module__ + "." + typ.__qualname__)
        if value is reddit:
            records.extend((2, tag))
            return
        if typ is str:
            index = string_ids.get(value)
            if index is None:
                index = len(strings)
                string_ids[value] = index
                strings.append(value)
            records.extend((0, tag, index))
            return
        if value is None or typ in (int, float, bool):
            records.extend((0, tag, value))
            return
        if isinstance(value, datetime):
            records.extend((3, tag, value.isoformat(), value.fold))
            return
        oid = id(value)
        if oid in seen:
            records.extend((1, seen[oid]))
            return
        seen[oid] = len(seen)
        if isinstance(value, dict):
            records.extend((4, tag, len(value)))
            for key, item in value.items():
                walk(key)
                walk(item)
        elif isinstance(value, (list, tuple)):
            records.extend((5, tag, len(value)))
            for item in value:
                walk(item)
        elif hasattr(type(value), "__dict__") and hasattr(value, "__dict__"):
            records.extend((6, tag))
            walk(vars(value))
        else:
            raise TypeError("unhandled output type: " + types[tag])

    walk(out)
    del walk  # Break the recursive closure's reference cycle immediately.
    return json.dumps([types, strings, records], ensure_ascii=True, separators=(",", ":"))
