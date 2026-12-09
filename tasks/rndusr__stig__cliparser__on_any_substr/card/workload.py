"""Workload for rndusr/stig::_on_any_substr.

Mirrors tests/utils_test/cliparser_test.py (Test_plaintext::test_mixed_quotes and siblings):
plaintext()/quote()/escape()/tokenize() over mixed-quote/escape command lines, with the
cursor at every position, plus multi-character delimiters/escapes/quotes. All of these reach
_on_any_substr through _parse().
"""
import random

TARGET_MODULES = ["stig.utils.cliparser"]   # diagnostic only

FIXED = [
    r"""'\'foo\' "bar" \'baz\''""",
    r'''"'foo' \"bar\" 'baz'"''',
    '''foo 'bar' "baz"''',
    r'''f'oo\'s "bar"''',
    r'''"foo bar's''',
    r"""'f\oo' bar""",
    '''"'foo' 'bar' 'baz'"''',
    r'''foo\ bar\\ "baz \" qux" 'a\'b' ''',
    '''  ls   -l  "my dir"  ''',
    r'''torrent\ name\\\" "x y" z''',
]

MULTI = [
    # (delims, escapes, quotes)
    (('STOP',), ('\\',), ('"', "'")),
    ((' ',), ('NO',), ('"', "'")),
    ((' ',), ('\\',), (':::',)),
    ((' ', '!!'), ('\\', '%%'), ('"', "'", '<<')),
]


def _rand_string(r, alphabet, n):
    return ''.join(r.choice(alphabet) for _ in range(n))


def setup():
    global cliparser
    from stig.utils import cliparser            # imported from the tree the parent selected
    run(make_inputs(0, split="dev"))


def _as_arg(text, curpos):
    """Arg is the str subclass plaintext/quote/_parse actually receive. Slices keep curpos."""
    return cliparser.Arg(text, curpos=curpos)


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    cases = []
    for s in FIXED:
        cases.append((s, None))
        # Cursor at the start, the middle and the end, including inside quotes.
        cases.append((_as_arg(s, 0), None))
        cases.append((_as_arg(s, max(0, len(s) // 2)), None))
        cases.append((_as_arg(s, len(s)), None))
    alphabet = 'abcfo ' + ' "\'\\'
    for i in range(14):
        text = _rand_string(r, alphabet, r.randint(8, 28))
        if i % 2:
            text = _as_arg(text, r.randrange(len(text) + 1))
        cases.append((text, None))
    malpha = 'abSTOPNO:<!%' + ' "\'\\'
    for specials in MULTI:
        for j in range(3):
            text = _rand_string(r, malpha, r.randint(8, 24))
            if j == 0:
                text = _as_arg(text, len(text) // 3)
            cases.append((text, specials))
    return cases


def _call(fn, *args, **kwargs):
    try:
        return ['ok', fn(*args, **kwargs)]
    except Exception as e:                      # record exception type + message
        return ['err', type(e).__name__, str(e)]


def run(inputs):
    cp = cliparser
    out = []
    for string, specials in inputs:
        kw = {} if specials is None else dict(zip(('delims', 'escapes', 'quotes'), specials))
        rec = {'s': string}
        rec['plain'] = _call(cp.plaintext, string, **kw)
        rec['plain_cur'] = [_call(cp.plaintext, string, curpos=i, **kw) for i in range(len(string) + 2)]
        rec['quote'] = _call(cp.quote, string, **kw)
        rec['quote_cur'] = [_call(cp.quote, string, curpos=i, **kw) for i in range(0, len(string) + 1, 3)]
        rec['escape'] = _call(cp.escape, string, **kw)
        rec['escaped'] = _call(cp.is_escaped, string, **kw)
        tkw = {} if specials is None else {'delims': specials[0], 'escapes': specials[1], 'quotes': specials[2]}
        rec['tokens'] = _call(cp.tokenize, string, **tkw)
        rec['tokens2'] = _call(cp.tokenize, string, maxdelims=2, **tkw)
        chars = list(cp._parse(string, **kw))
        rec['chars'] = [(str(c), type(c).__name__, c.string, c.delim, c.escape, c.quote,
                         c.is_special, c.is_delim, c.is_escaped, c.is_quoted) for c in chars]
        out.append(rec)
    return out


def _norm(x):
    if isinstance(x, (list, tuple)):
        return [type(x).__name__] + [_norm(v) for v in x]
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items()}
    if type(x).__name__ == "Arg":
        # curpos is part of Arg equality. A plain str compare would hide a broken slice.
        return ["Arg", str(x), getattr(x, "curpos", None)]
    if isinstance(x, str):
        return [type(x).__name__, str(x)]
    return [type(x).__name__, x]


def normalize(out):
    return _norm(out)
