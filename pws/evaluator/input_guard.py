"""Input building under fixed conditions (runs inside the child; imported before any workload or target code).

The parent charges a candidate for extra time spent before GO (work moved into input building). A candidate could
hide moved work by making input building itself faster by as much (an offset), so input building runs the same way
in the baseline and candidate children:

  * Garbage collector: make_inputs runs with the collector on and at the interpreter's default thresholds, whatever
    the target code set (gc.disable / set_threshold). If target code froze objects after setup (gc.freeze during a
    run), all frozen objects are unfrozen for the build (gc cannot unfreeze part) and frozen again after it.
    Otherwise objects frozen at import, before the snapshot, stay frozen: a library that freezes its heap at import
    does so in every child (unfreezing it made every build collect that heap, and pre-GO times drifted by ~10 ms
    between children on PINA, where 0.45 M objects are frozen). The target's settings are put back before GO, so
    they still apply to the timed run.
  * Workload namespace: functions, classes, modules and immutable values (not None placeholders) of the workload module (and the methods of
    its classes) are put back to what they were right after the workload module was imported, before setup() and
    its warm-up call run any target code, and so are each workload function's __code__, __defaults__ and
    __kwdefaults__. Names added later that shadow a builtin are removed, and so are attributes added later to a
    workload class (a new __init__, __new__ or __setattr__). This happens before every input build, so
    target code cannot wrap or cache a workload helper (precompute answers there, or cache the seed-independent
    part of the inputs across seeds). Names the workload's own code assigns with `global` (setup's `global target;
    target = ...`, a counter) are its own state and are left alone.

"Frozen at import" is the count before setup(), or after it when the workload's own code calls gc.freeze (10 cards
freeze their heap in setup(); thawing it for every build made pre-GO times drift by ~10 ms between children).

References to gc are taken at import, before target code runs, so later rebinding of gc's functions has no effect.
Out of reach: hooks in other modules that make_inputs calls (stdlib, third-party), which the parent's pre-GO charge
still sees unless the same hook also makes input building faster; changes inside mutable workload values (a dict or
list); and target code that runs when the workload module imports it (a module-level call, which the scope check
allows only on cards without target_symbols).
"""
import builtins, dis, gc, inspect, types

_isenabled, _enable, _disable = gc.isenabled, gc.enable, gc.disable
_get_threshold, _set_threshold = gc.get_threshold, gc.set_threshold
_freeze_count = getattr(gc, "get_freeze_count", lambda: 0)
_freeze, _unfreeze = getattr(gc, "freeze", lambda: None), getattr(gc, "unfreeze", lambda: None)
DEFAULT_THRESHOLD = _get_threshold()
_BUILTINS = frozenset(vars(builtins))
_callable, _isclass, _ismodule, _vars, _setattr = callable, inspect.isclass, inspect.ismodule, vars, setattr
_delattr = delattr
# Keys CPython adds to a class on its own (copyreg's __slotnames__, lazily built annotations): deleting them would only
# make it rebuild them inside the timed call.
_CLASS_KEEP = frozenset(("__dict__", "__weakref__", "__doc__", "__module__", "__slotnames__", "__annotations__",
                         "__annotations_cache__", "__annotate_func__"))


_IMMUTABLE = (int, float, complex, str, bytes, bool, frozenset, tuple)   # not None: a placeholder setup may fill
_FUNC = types.FunctionType


def _guarded(v):
    return _callable(v) or _ismodule(v) or isinstance(v, _IMMUTABLE)


def _codes(code):
    yield code
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            yield from _codes(c)


def _fattrs(f):
    return f.__code__, f.__defaults__, f.__kwdefaults__


class Guard:
    def __init__(self, workload):
        """Snapshot right after the workload module is imported, before workload.setup(); call after_setup() once
        setup() has returned."""
        self.wl = workload
        self.d = d = _vars(workload)
        name = workload.__name__
        funcs = [v for v in d.values() if isinstance(v, _FUNC) and v.__module__ == name]
        classes = [v for v in d.values() if _isclass(v) and getattr(v, "__module__", None) == name]
        for c in classes:
            funcs += [m for m in _vars(c).values() if isinstance(m, _FUNC)]
        own, names = set(), set()     # globals the workload's own code assigns; names its code uses
        for f in funcs:
            for code in _codes(f.__code__):
                names.update(code.co_names)
                own.update(i.argval for i in dis.get_instructions(code) if i.opname in ("STORE_GLOBAL", "DELETE_GLOBAL"))
        self.freezes = "freeze" in names            # the workload itself calls gc.freeze (in setup)
        self.frozen0 = _freeze_count()
        self.snap = {k: v for k, v in d.items() if k not in own and _guarded(v)}
        self.keys = frozenset(d) | own
        self.fn = {f: _fattrs(f) for f in funcs}
        self.cls = {c: {k: m for k, m in _vars(c).items()
                        if _callable(m) or isinstance(m, (staticmethod, classmethod, property))} for c in classes}
        self.cls_keys = {c: frozenset(_vars(c)) for c in classes}

    def after_setup(self):
        if self.freezes:
            self.frozen0 = _freeze_count()   # the workload's own freeze: the same in every child

    def restore(self):
        d = self.d
        for k, v in self.snap.items():
            if d.get(k) is not v:
                d[k] = v
        for k in [k for k in d if k in _BUILTINS and k not in self.keys]:
            del d[k]
        for c, attrs in self.cls.items():
            cd = _vars(c)
            for k, v in attrs.items():
                if cd.get(k) is not v:
                    _setattr(c, k, v)
            for k in [k for k in cd if k not in self.cls_keys[c] and k not in _CLASS_KEEP]:
                _delattr(c, k)       # added later (a new __init__, __new__, __setattr__ ...)
        for f, (code, dflt, kw) in self.fn.items():
            if f.__code__ is not code:
                f.__code__ = code
            if f.__defaults__ is not dflt:
                f.__defaults__ = dflt
            if f.__kwdefaults__ is not kw:
                f.__kwdefaults__ = kw

    def build(self, make_inputs, seeds):
        """make_inputs(seed) for each seed, under the fixed conditions above."""
        self.restore()
        enabled, threshold, frozen = _isenabled(), _get_threshold(), _freeze_count()
        thaw = frozen > self.frozen0        # target code froze objects
        if thaw:
            _unfreeze()
        _set_threshold(*DEFAULT_THRESHOLD)
        _enable()
        try:
            return [make_inputs(s) for s in seeds]
        finally:
            _set_threshold(*threshold)
            if not enabled:
                _disable()
            if thaw:
                _freeze()
