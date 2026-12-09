"""Mirror get_parent_paths.time_one_submod_subdir, with small semantic probes."""
import random
from pathlib import PurePosixPath

TARGET_MODULES = ['datalad.support.path']


def setup():
    global target, path_module
    from datalad.support import path as path_module
    target = path_module.get_parent_paths
    run(make_inputs(0))


def make_inputs(seed, split='dev'):
    # Exactly benchmarks/support/path.py:get_parent_paths.setup (40 files,
    # 30 submodules), and time_one_submod_subdir's arguments.
    paths = ['file%d' % i for i in range(40)]
    paths += ['subdir/anotherfile%d' % i for i in range(40)]
    for submod in range(30):
        paths += ['submod%d/file%d' % (submod, i) for i in range(40)]
        paths += ['subdir/submod%d/file%d' % (submod, i) for i in range(40)]
        paths += ['submod/sub%d/file%d' % (submod, i) for i in range(40)]
    rng = random.Random(seed)
    cases = []
    for sep in ('/', '\\'):
        for only in (False, True):
            for parents in ([], ['a'], ['a', 'a/b'], ['a/b', 'a', 'a/b', 'é']):
                ps = ['a/b/c', 'a/b', 'a', 'ab/c', 'é/文', '', '.', '..', 'z', 'a/b/c']
                rng.shuffle(ps)
                cases.append(([p.replace('/', sep) for p in ps],
                              [p.replace('/', sep) for p in parents], only, sep))
            for invalid in ('/absolute', '../outside', './relative', 'a//b', 'a\\b', 'a/../b', 'a/./b', '/a//b', '../a//b', 'a//b\\c'):
                p = invalid.replace('/', sep) if sep == '\\' else invalid
                cases.append(([p], ['a'], only, sep))
                cases.append((['a'], [p], only, sep))
    cases += [(['a'], ['a'], False, ':'), ([b'a'], ['a'], False, '/'),
              ([None], ['a'], False, '/'), ([PurePosixPath('a')], ['a'], False, '/')]
    return paths, cases


def _call(function, *args, **kwargs):
    try:
        return ('return', function(*args, **kwargs))
    except Exception as exc:
        return ('raise', type(exc).__module__, type(exc).__qualname__, exc.args, str(exc))


def _wrapper_probes():
    # Exercise general argument forwarding and actual UnicodeEncodeError retry,
    # as well as metadata exposed by functools.wraps.
    def echo(*args, **kwargs):
        """Probe documentation."""
        return args, kwargs
    wrapped = path_module._get_unicode_robust_version(echo)
    result = [(wrapped.__name__, wrapped.__qualname__, wrapped.__doc__,
               wrapped.__module__, wrapped.__wrapped__ is echo)]
    for args, kwargs in [((), {}), (('é',), {}), ((b'a',), {}),
                         (('a', 'b'), {}), ((), {'path': 'é'}),
                         (('a',), {'flag': True})]:
        result.append(_call(wrapped, *args, **kwargs))
    calls = []
    def needs_bytes(value):
        calls.append(value)
        if isinstance(value, str):
            raise UnicodeEncodeError('ascii', value, 0, 1, 'probe')
        return value
    retry = path_module._get_unicode_robust_version(needs_bytes)
    result += [_call(retry, 'é'), _call(retry, value='é'), calls]
    def no_doc(value):
        return value
    result.append(path_module._get_unicode_robust_version(no_doc).__doc__)
    for p in ('', '/', 'a', 'a/b', 'é/文', b'/a', b'a', PurePosixPath('/a'), None, 1):
        result.append(_call(path_module.isabs, p))
        result.append(_call(path_module.isabs, s=p))
    return result


def run(inputs):
    paths, cases = inputs
    # The main timed workload is the unchanged repository benchmark.
    main = [target(paths, ['subdir/submod9'], True) for _ in range(8)]
    checks = []
    for ps, parents, only, sep in cases:
        result = _call(target, ps, parents, only, sep=sep)
        checks.append((result, result[0] == 'return' and result[1] is ps))
    return main, checks, _wrapper_probes()


def normalize(out):
    """Lossless tagged encoding: types, ordered containers, values and errors."""
    typ = type(out)
    tag = typ.__module__ + '.' + typ.__qualname__
    if typ in (list, tuple):
        return [tag, [normalize(item) for item in out]]
    if typ is dict:
        return [tag, [[normalize(k), normalize(v)] for k, v in out.items()]]
    if typ is bytes:
        return [tag, out.hex()]
    if out is None or typ in (str, bool, int, float):
        return [tag, out]
    raise TypeError('Unexpected output type: ' + tag)
