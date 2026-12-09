"""Throughput of MTProto TL `bytes`/`string` field decoding (kurigram-org/kurigram#566).

Every TL `bytes` and `string` field of every Telegram update goes through `Bytes.read()` (and `String.read()`,
which delegates to it). The workload decodes a serialized stream of 60000 fields per rep: mostly short fields
(file ids, usernames, message texts), some 254-4000 byte fields with the 4-byte length prefix, every padding
length, and an empty read at end of stream. Metric: fields decoded per second after one untimed warm-up rep.
"""
import hashlib
import io
import random

TARGET_MODULES = ["pyrogram.raw.core.primitives.bytes"]
N_FIELDS = 60000


def setup():
    global Bytes, String
    from pyrogram.raw.core.primitives.bytes import Bytes
    from pyrogram.raw.core.primitives.string import String


def _tl(value):
    n = len(value)
    if n <= 253:
        return bytes([n]) + value + bytes(-(n + 1) % 4)
    return bytes([254]) + n.to_bytes(3, "little") + value + bytes(-n % 4)


def make_inputs(seed):
    rng = random.Random(seed)
    parts, kinds = [], []
    for i in range(N_FIELDS):
        r = rng.random()
        if r < 0.70:
            n = rng.randrange(0, 40)
        elif r < 0.95:
            n = rng.randrange(40, 254)
        else:
            n = rng.randrange(254, 4000)
        if i % 5 == 0:
            value = ("ü" * (n // 2) + "a" * (n % 2)).encode()
            kinds.append(1)
        else:
            value = rng.randbytes(n)
            kinds.append(0)
        parts.append(_tl(value))
    return b"".join(parts), kinds


def run(inputs):
    buf, kinds = inputs
    data = io.BytesIO(buf)
    out = []
    for k in kinds:
        out.append(String.read(data) if k else Bytes.read(data))
    out.append(Bytes.read(data))  # end of stream
    return out


def normalize(out):
    h = hashlib.sha256()
    for o in out:
        b = o.encode("utf-8", "surrogatepass") if isinstance(o, str) else o
        h.update(type(o).__name__.encode())
        h.update(len(b).to_bytes(4, "little"))
        h.update(b)
    return [len(out), h.hexdigest()]
