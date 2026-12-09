# Setup

PWS runs from a clone of this repository; it is not a PyPI package.

## Requirements

- Linux, git, `patch` and [uv](https://docs.astral.sh/uv/).
- gcc, for the memory and allocation counters.
- [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`). See [SANDBOX.md](SANDBOX.md) for what it needs
  and where it does not work.
- For agent runs: Node.js with [Pi](https://github.com/earendil-works/pi)
  (`npm install -g @earendil-works/pi-coding-agent`).

## The machine

The benchmark measures run time and memory, so the machine matters more than for most benchmarks.

- **x86_64 Linux.** The cards were frozen on Ubuntu 24.04, and some tasks pin packages that have no wheel for
  other architectures.
- **At least 4 CPU cores and 8 GB of memory.** Each measurement is pinned to two cores, and the agent and its
  commands run on the others.
- **Nothing else running.** Use a dedicated server or a cloud VM, not a laptop or a shared machine: other load makes
  timings noisy, and the evaluator rejects a noisy measurement ([Measure on quiet cores](#measure-on-quiet-cores)).
- **Disposable.** Setup and runs execute code you did not write ([SANDBOX.md](SANDBOX.md)).

The published results were measured on AWS EC2 virtual machines running Ubuntu 24.04, with each measurement pinned
to two cores of its own.

## One task

```bash
git clone https://github.com/WecoAI/performance-without-slop.git && cd performance-without-slop
uv sync
uv run pws list                                 # the 20 tasks of PWS
uv run pws list pws-full               # all 145 tasks

# check out the repository at its base commit and build its uv environment (Python 3.12)
uv run pws setup maroba__findiff__findiff_apply_to_array

```

## Check a machine or a task

You do not need this to get a score: `run` and `score` reject a noisy measurement themselves. `eval` is the tool for
finding out why a machine gives rejected measurements, or for checking a task's card:

```bash
T=maroba__findiff__findiff_apply_to_array
uv run pws eval $T --cores 2,3              # one measurement of the merged PR (the reference)
uv run pws eval $T --cores 2,3 --noise      # the original code against itself: the machine's noise
uv run pws eval $T --cores 2,3 --selftest   # the evaluator's control suite for the task
```

`eval` prints the cost ratio of one measurement (merged PR / original, lower is better) and `improvement_x` (its
inverse). It is one check of the machine or the card, not a way to score code: to score a change of your own, give
it to `score` ([SCORING.md](SCORING.md#score-a-change-you-already-have)).

## Measure on quiet cores

The evaluator times ABAB pairs on the cores you give it with `--cores TIMED,CHECK` and rejects a measurement whose
spread is above the task's noise limit (`gate=noise`). On a busy or shared machine many measurements are rejected;
give it two otherwise idle physical cores. The default harness pins the agent and every command it starts to the
other cores of the machine, so they never run on the timed ones (the `aide-85` and `pi` harnesses do not, and nor
can it when `--cores` names every CPU). Nothing waits for the machine to become idle:
`pws run` prints a warning at the start of a run when the load is above half the CPUs.

## All tasks

Setting up all 20 tasks: `uv run pws setup pws` (all 145: `pws-full`). A task that fails to
set up is named at the end and the others continue. A task's
`prepare` steps in `task.json` build what a plain checkout lacks (a C extension, generated modules, a data directory);
`Unidata/netcdf4-python` needs `libnetcdf-dev` and `libhdf5-dev` (it builds with Ubuntu 24.04's; Debian 12's
libnetcdf 4.9.0 does not compile it). Some task environments are large (PyTorch).
`requirements.txt` lists the packages of the environment the card was frozen with, except the project itself, which
the evaluator imports from the task tree.
