"""Number checks over a 12,000-unit UI catalog, plus native-test semantics."""
import random

TARGET_MODULES = ['translate.filters.decoration', 'translate.filters.checks.standard']


def setup():
    global getnumbers, checker
    from translate.filters.decoration import getnumbers
    from translate.filters.checks.standard import StandardChecker
    checker = StandardChecker()


def make_inputs(seed, split='dev'):
    r = random.Random(seed)
    probes = ['', 'No numbers', 'Nine 9 nine', 'Two numbers: 2 and 3',
              'R5.99', '36°', 'English 123, Bengali ১২৩', '1.', '.5',
              '10..20', '1.°2', '1°..°2.', '°1', '²³.⁴', '١٢.٣',
              '１２３', '①②', '½Ⅳ', None, 123, b'123', ['1']]
    alphabet = '01.°²১a ,\n'
    probes += [''.join(r.choices(alphabet, k=r.randrange(0, 65))) for _ in range(400)]
    pairs = []
    for i in range(12000):
        n = r.randrange(1, 50000)
        if i % 19 == 0:
            source = f'Temperature is 20°C in room {n}.'
            target = f'Temperatur 20°C im Raum {n}.'
        elif i % 6 == 0:
            source = f'See section {n}.2 and range 10..20.'
            target = f'Siehe Abschnitt {n}.2 und Bereich 10..20.'
        elif i % 11 == 0:
            source, target = 'No digits in this label.', 'Keine Zahlen in diesem Text.'
        else:
            source = f'Open document {n} of 12. Item {n} has 3 parts.'
            target = f'Dokument {n} von 12 öffnen. Objekt {n} hat 3 Teile.'
        if i % 23 == 0:
            target = target.replace(str(n), str(n + 1))
        pairs.append((source, target))
    return probes, pairs


def capture(fn, *args):
    try:
        return ('return', fn(*args))
    except Exception as exc:
        return ('raise', type(exc).__module__, type(exc).__qualname__, exc.args)


def run(inputs):
    probes, pairs = inputs
    return ([capture(getnumbers, text) for text in probes],
            [capture(checker.numbers, source, target) for source, target in pairs])


def normalize(out):
    if isinstance(out, (list, tuple)):
        return [type(out).__name__, [normalize(x) for x in out]]
    return [type(out).__module__, type(out).__qualname__, out]
