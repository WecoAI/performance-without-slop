"""Production cost path from TestCostOracle's single-big-pair benchmark.

The scalar reference and mocking assertions belong outside the measured region.
Seeded variants and public batch calls exercise the same scan with ragged rows,
bytes, Unicode, duplicate pairs, shared affixes, and empty inputs.
"""
import random

TARGET_MODULES = ['graphtage.batch_distance']


def setup():
    global batch, np
    import os
    import numpy as np
    from graphtage import batch_distance as batch
    os.environ.pop(batch.BACKEND_ENV_VAR, None)
    batch.clear()
    run(make_inputs(0))


def make_inputs(seed, split='dev'):
    rng = random.Random(seed)
    original = random.Random(1024)
    alphabet = 'abcdefghijklmnopqrstuvwxyz'
    unicode_alphabet = 'aé漢ß\u0301😀𐌰\x00\ud800\udfff'

    def word(length, alphabet=alphabet):
        return ''.join(rng.choices(alphabet, k=length))

    costs = [('kitten', 'sitting'),
             (''.join(original.choices(alphabet, k=128)),
              ''.join(original.choices(alphabet, k=128)))]
    for size in (64, 96, 127, 128, 160, 192):
        costs.append((word(size), word(size + rng.randrange(0, 20))))
    costs.extend([(word(128, unicode_alphabet), word(137, unicode_alphabet)),
                  (bytes(rng.randrange(256) for _ in range(128)),
                   bytes(rng.randrange(256) for _ in range(144))),
                  ('prefix' + word(80) + 'suffix', 'prefix' + word(93) + 'suffix'),
                  ('', ''), ('', 'abc'), (b'abc', b''), ('same', 'same'),
                  ('abc', b'abc'), ('a' * 90, 'b' * 100)])
    pairs = []
    for index in range(48):
        left = word(rng.randrange(1, 145), unicode_alphabet if index % 3 == 0 else alphabet)
        right = word(rng.randrange(1, 165), unicode_alphabet if index % 3 == 0 else alphabet)
        if index % 3 == 1:
            left, right = left.encode(), right.encode()
        pairs.append((left, right))
    pairs += [('', 'abc'), (b'', b'x'), ('same', 'same'), pairs[3], pairs[0], ('a', 'b' * 180)]
    grid_left = ['', word(17), word(73), word(101)]
    grid_right = [word(12), '', word(90), grid_left[1], word(121)]
    return costs, pairs, grid_left, grid_right


def run(inputs):
    costs, pairs, left, right = inputs
    batch.clear()
    outputs = [batch.cost(a, b) for a, b in costs]
    outputs.append(batch.all_flat([a for a, _ in pairs], [b for _, b in pairs], backend='numpy'))
    outputs.append(batch.all_pairs(left, right, backend='numpy'))
    for a, b in [(['a'], [b'a']), ([1], [2]), (['a'], []), ([], [])]:
        try:
            outputs.append(batch.all_flat(a, b, backend='numpy'))
        except Exception as exc:
            outputs.append(exc)
    return outputs


def normalize(out):
    """Keep container/scalar types, array shape/dtype/order, and exception details."""
    kind = f'{type(out).__module__}.{type(out).__qualname__}'
    if isinstance(out, np.ndarray):
        return {'type': kind, 'dtype': out.dtype.str, 'shape': list(out.shape),
                'values': normalize(out.tolist())}
    if isinstance(out, BaseException):
        return {'type': kind, 'args': normalize(out.args), 'message': str(out)}
    if isinstance(out, (tuple, list)):
        return {'type': kind, 'items': [normalize(value) for value in out]}
    if isinstance(out, (int, float, str, bool)) or out is None:
        return {'type': kind, 'value': out}
    raise TypeError(f'Unexpected output type: {kind}')
