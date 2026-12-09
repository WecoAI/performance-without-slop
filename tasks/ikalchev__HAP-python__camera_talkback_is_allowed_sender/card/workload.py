"""Workload for ikalchev/HAP-python::is_allowed_sender.

Timed: mirrors tests/test_camera_talkback.py and the intake benchmark: a stream of talkback
source checks against the negotiated controller address (called once per received
talkback RTP packet in TalkbackReceiver._run). Most packets come from the controller
itself; the rest cover the cases the native tests exercise (other sources, IPv6,
legacy None controller, hostname fallback) plus equivalent-but-differently-spelled
addresses, scoped IPv6 and malformed literals.

Output checks (after the timed region, in normalize; not timed, but compared with the
baseline like the timed results): inputs the one upstream caller can pass. The source is
addr[0] of socket.recvfrom() on the talkback socket (a numeric IPv4 literal, or an IPv6
literal in getnameinfo's spelling, "%<interface>" or "%<index>" on a scoped address,
::ffff:a.b.c.d on a dual-stack socket) or a hostname as in the project's tests. The
controller address is the text of the SetupEndpoints "Controller Address" TLV, which
pyhap/camera.py decodes with .decode("utf8") and does not validate: any str, or None.
Each such source is checked against other spellings, malformed literals (bad scope ids,
"/" suffixes, embedded NUL, extra digits, brackets, spaces) and seeded random text.
Values that are not str are outside the signature and the caller never passes them, so
they are not checked.
"""
import random

TARGET_MODULES = ["pyhap.camera_talkback"]   # diagnostic only

N_CHECKS = 160_000

# (source ip, controller address) pairs that are not the plain IPv4 controller match.
_EDGE = [
    ("10.0.0.1", "192.168.1.20"),
    ("192.168.1.21", "192.168.1.20"),
    ("::1", "192.168.1.20"),
    ("::1", "::1"),
    ("0:0:0:0:0:0:0:1", "::1"),
    ("::1", "0000::0001"),
    ("fe80::1", "FE80::1"),
    ("fe80::1%eth0", "fe80::1"),
    ("fe80::1%eth0", "fe80::1%eth0"),
    ("fe80::1%eth0", "fe80::1%eth1"),
    ("::ffff:192.168.1.20", "192.168.1.20"),
    ("::ffff:192.168.1.20", "::ffff:c0a8:114"),
    ("2001:db8::1", "2001:db8:0:0:0:0:0:1"),
    ("2001:db8::1", "2001:db8::2"),
    ("10.0.0.1", None),
    ("192.168.1.20", None),
    ("homekit.local", "homekit.local"),
    ("other.local", "homekit.local"),
    ("homekit.local", "192.168.1.20"),
    ("192.168.1.20", "homekit.local"),
    ("192.168.001.020", "192.168.1.20"),
    ("192.168.001.020", "192.168.001.020"),
    ("", ""),
    ("", "192.168.1.20"),
    ("192.168.1.20 ", "192.168.1.20"),
    ("256.1.1.1", "256.1.1.1"),
    ("256.1.1.1", "256.1.1.2"),
    ("1.2.3.4", "1.2.3.4"),
    ("127.0.0.1", "127.0.0.1"),
    ("127.0.0.1", "127.000.0.1"),
]

# ---- output checks (not timed) -------------------------------------------------------
# Sources a real caller passes: what recvfrom() returns, and the hostnames of the tests.
_SOURCES = [
    "192.168.1.20", "192.168.1.21", "192.168.1.114", "10.0.0.1", "127.0.0.1", "0.0.0.0", "255.255.255.255",
    "::1", "::", "2001:db8::1", "2001:db8::2", "2001:db8:0:1:2:3:4:5", "1:2:3:4:5:6:7:8", "64:ff9b::c0a8:114",
    "fe80::1%eth0", "fe80::1%eth1", "fe80::1%2", "fe80::1%e", "fe80::aabb:ccff:fedd:eeff%wlan0", "fe80::1%en0",
    "fe80::1", "::ffff:192.168.1.20", "::ffff:10.0.0.1",
    "homekit.local", "other.local",
]

# Controller text: the sources, other spellings of them, and malformed literals.
_CONTROLLERS = _SOURCES + [
    None, "", " ", "HOMEKIT.LOCAL",
    "FE80::1%eth0", "fe80:0:0:0:0:0:0:1%eth0", "FE80::1", "0:0:0:0:0:0:0:1", "0000::0001", "::0001",
    "::ffff:c0a8:114", "::FFFF:192.168.1.20", "0:0:0:0:0:ffff:192.168.1.20", "2001:DB8::1", "2001:db8:0:0:0:0:0:1",
    "fe80::1%ETH0", "fe80::1%02", "fe80::AABB:CCFF:FEDD:EEFF%wlan0",
    "192.168.001.020", "127.000.0.1", "127.1", "0x7f.0.0.1", "192.168.1.20/32", "256.1.1.1", "1.2.3",
    "fe80::1%", "fe80::1%eth0%x", "fe80::1%eth0/0", "fe80::1%e/0", "FE80::1%e/0", "fe80::1%a%b", "FE80::1%a%b",
    "fe80::1/64", "::1/128", "::\x00", "::1\x00", "\x00", "fe80::1%\x00", "192.168.1.20\x00", "::00001",
    "::ffff:192.168.001.020", "::ffff:192.168.1.020", "::ffff:0192.168.1.20", "::ffff:192.168.1.20.1",
    "::ffff:1.2.3", "::ffff:256.1.1.1", "1:2:3:4:5:6:7:8:9", "1::2::3", ":::", "[::1]", "::1%", "::1%lo",
    "::ffff:192.168.1.20%eth0", "fe80::1%eth0 ", "fe80::1%%eth0", "fe80::1%e%", "2001:db8::1%", "2001:db8::1%eth0",
]


def _derived(src):
    """Other text a controller could send for, or near, one source address."""
    out = [src.upper(), src + "%", src + "%eth0", src + "%2", src + "\x00", " " + src, src + " ", src + "/0",
           "[" + src + "]", src + "%eth0%x", src + "%e/0", "0" + src, src + ".1", src + ":1"]
    if "::" in src:
        out += [src.replace("::", ":0:", 1), src.replace("::", "::0:", 1), src.replace("::", ":::", 1)]
    if "%" in src:
        a, _, z = src.partition("%")
        out += [a, a.upper() + "%" + z, a + "%" + z.upper(), a + "%" + z + "/64", a + "%%" + z, a + "%" + z + "%"]
    return out


def _fuzz(n, seed):
    """Seeded random text from the characters of IP literals, scope ids and separators."""
    r = random.Random(seed)
    alpha = "0123456789abcdefABCDEF:::...%%/ \x00elthw"
    bases = [s for s in _SOURCES if s[0].isdigit() or s[0] in ":f"]
    out = []
    for _ in range(n):
        if r.random() < 0.5:
            s = list(r.choice(bases))
            for _ in range(r.randint(1, 3)):
                op, i = r.randrange(3), r.randrange(len(s) + 1)
                if op == 0:
                    s.insert(i, r.choice(alpha))
                elif op == 1 and s:
                    del s[min(i, len(s) - 1)]
                elif s:
                    s[min(i, len(s) - 1)] = r.choice(alpha)
            out.append("".join(s))
        else:
            out.append("".join(r.choice(alpha) for _ in range(r.randint(0, 16))))
    return out


def _check_pairs():
    ctls = list(_CONTROLLERS)
    for s in _SOURCES:
        ctls += _derived(s)
    ctls = list(dict.fromkeys(ctls))
    pairs = [(s, c) for s in _SOURCES for c in ctls]
    fuzz_sources = ["192.168.1.20", "::1", "fe80::1%eth0", "::ffff:192.168.1.20"]
    pairs += [(s, c) for c in _fuzz(1500, 20261130) for s in fuzz_sources]
    return pairs


_CHECKS = _check_pairs()


def setup():
    global target
    from pyhap.camera_talkback import is_allowed_sender as target
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    ip = "192.168.1.%d" % r.randint(2, 250)
    out = []
    for _ in range(N_CHECKS):
        if r.random() < 0.9:
            # Fresh string objects, as recvfrom() returns, for the controller's own packets.
            out.append((ip, r.randint(1024, 65535), ip))
        else:
            src, ctl = r.choice(_EDGE)
            out.append((src, r.randint(1024, 65535), ctl))
    # Rebuild source strings so they are distinct objects from the controller string.
    return [("".join(list(s)), p, c) for s, p, c in out]


def run(inputs):
    f = target
    res = []
    for src, port, ctl in inputs:
        try:
            res.append(f((src, port), ctl))
        except Exception as e:  # noqa: BLE001
            res.append(type(e).__name__)
    return res


def _seq(out):
    return "".join("1" if x is True else "0" if x is False else "E:%r;" % (x,) for x in out)


def normalize(out):
    types = sorted({type(x).__name__ for x in out})
    checks = run([("".join(list(s)), 40000 + i % 20000, c) for i, (s, c) in enumerate(_CHECKS)])
    return {
        "n": len(out),
        "types": types,
        "true": sum(1 for x in out if x is True),
        "seq": _seq(out),
        "checks": _seq(checks),
    }
