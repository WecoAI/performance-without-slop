"""Heap allocations while encoding HomeKit Data Stream frames (ikalchev/HAP-python#552).

Encodes the messages of one simulated HKSV recording session with `Message.encode()` / `hds_protocol.encode()`:
the dataSend open/ack handshake, ~120 dataSend events carrying 4-256 KiB media fragments with their metadata,
large terminated arrays/dicts (> 14 entries), every integer width, floats, None/bools and UTF-8 strings of every
length class. The evaluator counts heap allocation calls (malloc/calloc/realloc/...) made while encoding.
"""
import hashlib
import random

TARGET_MODULES = ["pyhap.hds_protocol"]


def setup():
    global hds
    from pyhap import hds_protocol as hds


def make_inputs(seed):
    rng = random.Random(seed)
    msgs = []
    msgs.append(hds.request("dataSend", "open", {"target": "controller", "type": "ipcamera.recording",
                                                 "streamId": 1, "reason": "motion"}, rng.randrange(1, 2**31)))
    msgs.append(hds.response("dataSend", "open", {"status": 0}, rng.randrange(1, 2**31)))
    seq = 1
    for frag in range(30):
        chunks = rng.randrange(2, 6)
        for c in range(chunks):
            size = rng.choice([4096, 16384, 65536, 131072, 262144])
            data = rng.randbytes(size)
            md = {"dataType": "mediaFragment" if frag else "mediaInitialization", "dataSequenceNumber": seq,
                  "isLastDataChunk": c == chunks - 1, "dataChunkSequenceNumber": c + 1}
            if c == 0:
                md["dataTotalSize"] = size * chunks
            msgs.append(hds.event("dataSend", "data", {"streamId": 1, "packets": [{"data": data, "metadata": md}]}))
        seq += 1
        msgs.append(hds.event("dataSend", "ack", {"streamId": 1, "endOfStream": False}))
    ints = [-1, 0, 38, 39, -128, 127, 128, -32768, 32767, 32768, -(2**31), 2**31 - 1, 2**31, 2**62, -(2**62)]
    big = {f"k{i}": (ints[i % len(ints)], rng.random(), None, i % 2 == 0, "x" * (i * 9 % 300)) for i in range(40)}
    msgs.append(hds.event("control", "stats", {"values": ints * 4, "floats": [rng.random() for _ in range(64)],
                                               "names": ["s" * n for n in (0, 1, 32, 33, 255, 256, 70000)],
                                               "table": big, "blob": bytearray(rng.randbytes(300)),
                                               "nested": [[[1, 2, [3, {"a": [4] * 20}]]] * 3] * 3}))
    msgs.append(hds.event("dataSend", "close", {"streamId": 1, "reason": 0}))
    return msgs


def run(msgs):
    return [m.encode() for m in msgs]


def normalize(out):
    h = hashlib.sha256()
    for b in out:
        h.update(len(b).to_bytes(8, "little"))
        h.update(b)
    return [len(out), sum(len(b) for b in out), h.hexdigest(), [type(b).__name__ for b in out[:3]]]
