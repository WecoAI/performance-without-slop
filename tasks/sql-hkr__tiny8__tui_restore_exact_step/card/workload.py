"""Checkpoint seeks from test_goto_large_step_via_cache_and_dynamic_extension.

The original 5,000/4,500/20,000-step scenario is retained on every invocation.
Seeded variants and short boundary cases exercise replay, extension, loop stops,
capacity limits, invalid requests, memory changes and disabled tracing.
"""
import random
import zlib

TARGET_MODULES = ["tiny8.tui", "tiny8.cpu"]


def setup():
    global CPU, assemble, CheckpointManager
    from tiny8 import CPU, assemble
    from tiny8.tui import CheckpointManager

    cpu = CPU()
    cpu.load_program(assemble("LDI R16, 1\nINC R16"))
    CheckpointManager(cpu).restore_exact_step(1)


def loop_program(start=0, limit=250):
    return f"""LDI R16, {start}
loop:
    INC R16
    CPI R16, {limit}
    BRNE loop
    LDI R16, 0
    RJMP loop
    """


def make_inputs(seed):
    rng = random.Random(seed)
    # (source, interval, capacity, precompute, seeks, tracing, empty checkpoints)
    cases = [
        (loop_program(), 100, 50000, 5000, [4500, 20000], True, False),
        (loop_program(rng.randrange(20), rng.randrange(240, 256)),
         rng.choice([64, 97, 100, 127]), 50000, 5000,
         [4500 + rng.randrange(-47, 48), 20000 + rng.randrange(-321, 322),
          rng.randrange(1, 180), 0, -1], rng.choice([True, False]), False),
        ("LDI R16, 42\nPUSH R16\nINC R16\nPOP R17\nSTS 96, R17\nNOP",
         2, 50000, 0, [3, 1, 6, 20, 0], True, False),
        ("LDI R16, 3\nloop: DEC R16\nBRNE loop\nhalt: RJMP halt",
         3, 50000, 0, [2, 100, 1, 0], True, False),
        ("loop: NOP\nRJMP loop", 2, 50000, 0, [100, 0, 3], True, False),
        ("HLT", 1, 50000, 0, [1, 0], False, False),
        ("BREAK", 1, 50000, 0, [4], True, False),
        ("", 100, 50000, 0, [0, 10, -1], True, False),
        (loop_program(), 7, 2, 0, [83, 20, 0], False, False),
        (loop_program(), 100, 0, 0, [0, 1, -1], True, False),
        (loop_program(), 100, 50000, 0, [-3, "bad", None], True, False),
        (loop_program(), 100, 50000, 0, [0, 17], True, True),
    ]
    return cases


def state(manager):
    """Capture eager, independent observations before the next seek mutates them.

    repr of these built-in values retains value, type and insertion/trace order;
    explicit type names also distinguish container subclasses and scalar types.
    The private predecoded CPU dispatch table contains process-local callables,
    is not an execution result, and is intentionally excluded.
    """
    cpu = manager.cpu
    values = []
    for name in CPU.__slots__:
        if name in ("mem", "_predecoded"):
            continue
        value = getattr(cpu, name)
        values.append(("cpu." + name, type(value).__qualname__, repr(value)))
    for name in type(cpu.mem).__slots__:
        value = getattr(cpu.mem, name)
        encoded = zlib.compress(bytes(value), level=1).hex() if name in ("ram", "rom") else repr(value)
        values.append(("memory." + name, type(value).__qualname__, encoded))
    for name in ("interval", "max_snapshots", "snapshots", "checkpoint_steps",
                 "_history_signatures", "infinite_loop_detected", "loop_reason"):
        value = getattr(manager, name)
        values.append(("manager." + name, type(value).__qualname__, repr(value)))
    return values


def run(inputs):
    outputs = []
    for source, interval, capacity, precompute, seeks, tracing, empty in inputs:
        cpu = CPU(trace_enabled=tracing)
        cpu.load_program(assemble(source))
        manager = CheckpointManager(cpu, interval=interval, max_snapshots=capacity)
        if empty:
            manager.checkpoint_steps.clear()
            manager.snapshots.clear()
        computed = manager.precompute(max_steps=precompute) if precompute else None
        observations = []
        for step in seeks:
            try:
                result = manager.restore_exact_step(step)
                outcome = ("return", type(result).__qualname__, repr(result))
            except Exception as exc:
                outcome = ("raise", type(exc).__module__, type(exc).__qualname__,
                           str(exc), repr(exc.args))
            observations.append((outcome, state(manager)))
        outputs.append((type(computed).__qualname__, repr(computed), observations))
    return outputs


def normalize(out):
    # All execution and state capture is eager. JSON containers carry the typed
    # observations without sorting keys, dropping traces or coercing values.
    return out
