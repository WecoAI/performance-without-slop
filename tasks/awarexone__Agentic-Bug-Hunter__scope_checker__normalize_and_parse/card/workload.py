"""CIDR non-execution benchmark plus scope parser regression observations.

The measured hot path is the repository's run_recon(domain-only scope, /24).
No scanner is launched: Popen has the same exploding guard as the native test.
Additional public-API observations retain parser behavior beyond the CIDR case.
"""
import contextlib
import io
import random

TARGET_MODULES = ["tools.scope_checker", "tools.hunt"]


def setup():
    global hunt, scope, domain_checker, mixed_checker
    from tools import hunt, scope_checker as scope
    domain_checker = scope.ScopeChecker(["example.com", "*.example.com"])
    mixed_checker = scope.ScopeChecker(
        ["target.com", "*.target.com", "api.example.com:8443/api/",
         "cdn.example.com/assets/", "10.0.0.0/24", "2001:db8::/32"],
        ["blog.target.com", "10.0.0.5"],
    )

    def forbidden_spawn(*args, **kwargs):
        raise AssertionError("subprocess spawned for a blocked target")

    hunt.subprocess.Popen = forbidden_spawn
    run(make_inputs(0))


def make_inputs(seed):
    rng = random.Random(seed)
    cidrs = ["10.0.0.0/24"] + [
        f"10.{rng.randrange(1, 255)}.{rng.randrange(256)}.0/24"
        for _ in range(3)
    ]
    urls = [
        "https://target.com", "https://API.TARGET.COM:8443/x", "target.com.",
        "https://sub.target.com", "https://evil-target.com", "https://target.com.evil.com",
        "https://blog.target.com", "https://cdn.blog.target.com", "https://api.example.com:8443/api/x",
        "http://api.example.com:8443/api", "https://api.example.com/api/x",
        "https://api.example.com:8443/apix", "https://cdn.example.com/assets",
        "https://cdn.example.com/assets/app.js", "https://cdn.example.com/assetsxyz",
        "https://user:pass@target.com:443/p;a?b=c#frag", "HTTP://TARGET.COM:80/",
        "https://target.com:0", "https://target.com:65535", "https://target.com:",
        "https://target.com:00080", "https://target.com:99999", "https://target.com:abc",
        "http://10.0.0.1/", "https://10.0.0.5/", "https://10.0.1.1/",
        "https://[2001:db8::1]:8080/x", "https://[2001:db9::1]/", "https://[::1]/",
        "https://[fe80::1%eth0]/", "https://[::ffff:192.0.2.1]/", "https://[:::1]/",
        "https://2130706433/", "https://0x7f000001/", "https://0177.0.0.1/",
        "https://1.2.3", "https://999.999.999.999/", "https://a.123/", "https://a.0xabc/",
        "https://target.com..", "https://sub..target.com", "https://.target.com",
        "https://-a.target.com", "https://a_.target.com", "https://tаrget.com",
        "https://target.com\\@evil.com", "https://target.com\t.evil.com",
        "https://target.com\n.evil.com", "https://target.com\x00", "https://target.com\x7f",
        "https://target.com\x85", "https://%74arget.com", "https:// target.com",
        "ftp://target.com", "file:///tmp/x", "javascript:alert(1)", "://broken",
        "https://", "/just/a/path", "", None, 123, False, [], {}, b"target.com",
    ]
    for _ in range(16):
        n = rng.randrange(1, 255)
        urls.extend([
            f"https://h{rng.randrange(1000000)}.target.com:{rng.choice([80, 443, 8443])}/p/{n}",
            f"http://10.0.0.{n}/p?q={rng.randrange(1000000)}",
            f"https://[2001:db8::{n:x}]/p/{n}",
        ])
    rng.shuffle(urls)
    return cidrs, urls


def observe(fn, *args):
    try:
        return ("return", fn(*args))
    except Exception as exc:
        return ("raise", type(exc).__module__, type(exc).__qualname__, str(exc), exc.args)


def run(inputs):
    cidrs, urls = inputs
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        hunt.set_scope_checker(domain_checker)
        recon = [observe(hunt.run_recon, cidr) for cidr in cidrs]
        decisions = [
            (observe(mixed_checker.explain, url),
             observe(mixed_checker.is_in_scope, url),
             observe(scope.extract_host_port, url))
            for url in urls
        ]
        filtered = observe(mixed_checker.filter_urls, urls)
    return recon, decisions, filtered, stdout.getvalue(), stderr.getvalue()


def normalize(out):
    """Retain scalar types, container types, dict iteration order, and errors."""
    kind = type(out).__name__
    if isinstance(out, dict):
        return [kind, [[normalize(k), normalize(v)] for k, v in out.items()]]
    if isinstance(out, (list, tuple)):
        return [kind, [normalize(v) for v in out]]
    if isinstance(out, bytes):
        return [kind, out.hex()]
    if out is None or isinstance(out, (bool, int, float, str)):
        return [kind, out]
    raise TypeError(f"unhandled observable type: {kind}")
