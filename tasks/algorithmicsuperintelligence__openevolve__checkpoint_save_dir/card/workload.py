"""Workload for algorithmicsuperintelligence/openevolve::database.ProgramDatabase.save (checkpointing).

A population of evolved programs (code, metrics, metadata, logged prompts for most of them) checkpointed to a
fresh directory, as the controller does every checkpoint_interval iterations. The directory lives in /dev/shm
(memory-backed) when available, so disk latency does not drive the timing. Output: every written file's name
and SHA-256.
"""
import gc
import hashlib
import os
import random
import shutil
import tempfile

TARGET_MODULES = ["openevolve.database"]
ROOT = "/dev/shm" if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK) else None


def setup():
    global ProgramDatabase, Program, DatabaseConfig, WORK
    import logging
    from openevolve.config import DatabaseConfig
    from openevolve.database import Program, ProgramDatabase
    logging.disable(logging.CRITICAL)
    WORK = tempfile.mkdtemp(prefix="pb-oe-", dir=ROOT)
    gc.disable()   # timeit-style: keep random gen-2 collections out of the timed region
    run(make_inputs(0)); _clean()


def _clean():
    for name in os.listdir(WORK):
        shutil.rmtree(os.path.join(WORK, name), ignore_errors=True)


def make_inputs(seed):
    _clean()
    r = random.Random(seed)
    db = ProgramDatabase(DatabaseConfig(in_memory=True, log_prompts=True, random_seed=seed % 1000,
                                        population_size=5000, archive_size=200, num_islands=4))
    for i in range(r.randrange(1500, 2200)):
        pid = f"p{seed % 100000}-{i:05d}"
        code = "\n".join(f"def f{j}(x):\n    return x * {r.randrange(100)} + {j}" for j in range(r.randrange(5, 30)))
        prog = Program(id=pid, code=code, generation=r.randrange(50), timestamp=1.7e9 + i, iteration_found=i,
                       parent_id=f"p{seed % 100000}-{r.randrange(max(i, 1)):05d}" if i else None,
                       metrics={"score": round(r.random(), 6), "combined_score": round(r.random(), 6)},
                       metadata={"island": i % 4, "note": "x" * r.randrange(0, 50)})
        db.programs[pid] = prog
        if r.random() < 0.8:
            db.prompts_by_program = db.prompts_by_program or {}
            db.prompts_by_program[pid] = {"diff_user": {"system": "You evolve code.", "user": code[:200]}}
    path = os.path.join(WORK, f"ckpt-{seed}")
    gc.collect()  # input construction is outside the parent-timed region
    return db, path


def run(inputs):
    db, path = inputs
    db.save(path, iteration=len(db.programs))
    return path


def normalize(path):
    out = []
    for dirpath, _, files in sorted(os.walk(path)):
        for fn in sorted(files):
            p = os.path.join(dirpath, fn)
            with open(p, "rb") as f:
                out.append([os.path.relpath(p, path), hashlib.sha256(f.read()).hexdigest()])
    shutil.rmtree(path, ignore_errors=True)
    return out
