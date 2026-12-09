"""Properties parsing workload based on test_properties' dialect and parsing cases."""
import gc
import json
import random

TARGET_MODULES = ['translate.storage.properties']


def setup():
    global properties
    from translate.storage import properties
    # Catalogs contain store/unit cycles. Reclaim each catalog explicitly in run
    # so automatic collection does not charge earlier parses to later samples.
    gc.disable()


def make_inputs(seed, split='dev'):
    rng = random.Random(seed)
    lines = []
    for i in range(50000):
        key = f'app.window.action.{i}'
        value = f'Open document {rng.randrange(100000)} and save your changes before continuing.'
        sep = rng.choice([' = ', '=', ': ', ' ', '\t'])
        if i % 17 == 0:
            key += r'\:escaped\=key'
        lines.append(key + sep + value)
    cases = ['', ' ', '\t', 'key', '= value', ':', 'key=value:value',
             'key:value=value', 'key value=value', 'key = value', 'key\tvalue',
             r'key\:=value', r'key\=: value', r'key\ key\: = value',
             r'key\=\:\ ', '"ke=y" = "value";', '"unterminated',
             '"a\\"b" = "x";', '=abc\\', 'key\u2003value', 'key\f:value']
    alphabet = 'ab =:\\\t\"\u2003'
    cases += [''.join(rng.choices(alphabet, k=rng.randrange(60))) for _ in range(400)]
    return ('\n'.join(lines).encode('ascii'), cases)


def run(inputs):
    document, cases = inputs
    store = properties.propfile()
    store.parse(document)
    results = []
    for name in ('java', 'strings', 'mozilla', 'skype', 'joomla'):
        dialect = properties.get_dialect(name)
        for line in cases:
            try:
                results.append(('return', dialect.find_delimiter(line)))
            except Exception as exc:
                results.append(('exception', type(exc).__module__, type(exc).__qualname__, exc.args))
    output = json.dumps(snapshot((store, results)), ensure_ascii=True, separators=(",", ":"))
    del store
    gc.collect()
    return output


def typed(value):
    if isinstance(value, (tuple, list)):
        return [type(value).__name__, [typed(v) for v in value]]
    if isinstance(value, bytes):
        return ['bytes', value.hex()]
    return [type(value).__module__ + '.' + type(value).__qualname__, value]


def snapshot(out):
    store, results = out
    return {
        'store_type': type(store).__module__ + '.' + type(store).__qualname__,
        'encoding': typed(store.encoding),
        'units': [[type(u).__module__ + '.' + type(u).__qualname__,
                   typed(u.getid()), typed(u.source), typed(u.target),
                   typed(u.delimiter), typed(u.comments), typed(u.getoutput())]
                  for u in store.units],
        'serialized': typed(bytes(store)),
        'delimiters': typed(results),
    }


def normalize(out):
    return out
