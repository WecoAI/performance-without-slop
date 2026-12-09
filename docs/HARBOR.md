# Running PWS with Harbor

[Harbor](https://docs.harborframework.com) runs agents on tasks in containers. One command writes the tasks of PWS as
Harbor tasks, so you can run them with your own agent and get the benchmark's score as the Harbor reward. A trial follows the default harness of `pws run`
([HARNESS.md](HARNESS.md)): the same task message, the same `measure`, `submit` and `watch` tools, the same hour, and
the same rule for the score. What Harbor makes different is listed in
[section 8](#8-what-is-different-from-the-default-harness).

```bash
git clone https://github.com/WecoAI/performance-without-slop.git && cd performance-without-slop && uv sync
uv run pws harbor-export pws --out harbor-tasks --unconfined-sandbox     # writes the 20 tasks
harbor run -p harbor-tasks -a <agent> -m <model>
```

With `--unconfined-sandbox` the tasks turn off Docker's seccomp, AppArmor and `/proc` masking for their containers, the agent's included,
because the evaluator's sandbox needs it ([section 2](#2-the-tasks)). Run them on a machine you are willing to expose
to the agent's code. Each task starts a second container beside the agent's, so it needs a Harbor environment that
runs Docker Compose (the local Docker environment does).

**Tested with** Harbor 0.28.0 (task schema 1.4). Tasks whose `prepare` steps compile an extension have not been run
in a container: run the checks of [section 3](#3-check-one-task-before-you-spend-anything) on one task first.

## Harbor's words and this benchmark's

Harbor and PWS name the same things differently. This guide uses Harbor's word where you type or read it in Harbor,
and the benchmark's word elsewhere.

| Harbor | PWS | Meaning |
|---|---|---|
| trial | run | One agent working once on one task. |
| job | a set of runs | Everything one `harbor run` command starts; its folder is under `jobs/`. |
| reward | run score | The number a trial returns: how many times better the submitted code is than the original, and 1 for no gain ([section 5](#5-the-reward)). |
| verifier | the evaluator's three checks | What measures the submitted code after the agent has stopped and writes the reward. |
| `oracle` agent | the merged PR | Harbor's built-in agent that applies the task's reference solution, which here is the pull request the maintainers merged. |
| `nop` agent | no change | Harbor's built-in agent that does nothing: it submits nothing, so the reward is 1. |
| instruction | the task message | What the agent is told at the start, the same text as in the default harness. |

The agent itself never sees the word reward. Its tools speak of the **ratio**: your code's time or memory divided
by the original's, so lower is better and 1.0 is the original. The reward is the inverse of the median ratio over
the three checks: a ratio of 0.5 is a reward of 2.

## What a task is

A PWS task is a performance change that an open-source project merged. The agent gets the repository at
the commit just before that change in `/app`, the files that count, and the metric. It must improve the metric
(run time on most tasks; memory, allocations, throughput or output size on the others) without changing any output.

During the run the agent measures its work with `measure` and picks its answer with `submit`, as in the default
harness. These commands talk to a measuring service in a second container, which holds the task's frozen evaluator.
The agent's container holds neither the evaluator nor the workload. After the agent finishes, the verifier measures
the submitted answer against the original code, and that gives the reward. A run that submitted nothing scores 1,
whatever it left in `/app`.

One exported task:

| Harbor file | Content |
|---|---|
| `environment/Dockerfile` | Ubuntu 24.04 and uv, pinned by digest; the repository at the base commit in `/app`; the task environment in `/opt/pws/env`: a uv-managed Python (the task's version, 3.12 by default, with the headers that `prepare` steps compiling an extension need) and the task's `requirements.txt`; the task's `prepare` steps; a read-only copy of the tree in `/opt/pws/baseline`. The agent's image adds the commands `measure`, `submit` and `watch`, puts the task's Python first on `PATH` and makes the tree importable. A separate build stage, `evaluator`, is the image of the measuring service |
| `environment/harness/` | for the measuring service only: the code of the default harness's tools, the task's evaluator and its card |
| `environment/docker-compose.yaml` | the measuring service (`evaluator`, no network) and the folder with the Unix socket that it shares with the agent's container |
| `instruction.md` | the task message of the default harness, and a note on how the three tools are called in the container |
| `tests/` | the verifier (`grade.py`, `eval_launcher.py`), the task's evaluator and its card, copied as they are in this repository |
| `solution/` | the merged PR, for Harbor's `oracle` agent, which applies, measures and submits it |
| `task.toml` | the one artifact is the answer file that the measuring service writes when the agent has finished; a separate verifier container without network; `[metadata]` has the slug, the repository, the merged PR and its gain (`merged_pr_gain_x`) |

## 1. Install

```bash
uv tool install harbor
git clone https://github.com/WecoAI/performance-without-slop.git && cd performance-without-slop
```

You need Docker with Compose for local runs (`harbor run -e docker`, the default), on x86_64 Linux for numbers you
want to compare.

## 2. The tasks

The Harbor tasks are not kept in the repository: `pws harbor-export` writes them from `tasks/` and the evaluators,
each as a self-contained folder (`uv sync` first). The folders are generated, so change the exporter's options, not
the files.

```bash
uv run pws harbor-export pws --out harbor-tasks --unconfined-sandbox                 # the 20
uv run pws harbor-export pws-full --out harbor-tasks-full/ --unconfined-sandbox      # all 145
uv run pws harbor-export pws --out harbor-tasks-own/ --agent-timeout-s 7200          # the 20, other options
```

`EXPORT.json` in the folder lists the exported tasks and the reason for each task that was not exported. Use an empty
folder for each export: the exporter refuses a folder that holds tasks of another export, so that `harbor run -p`
never runs a stale task, and it never deletes a folder it did not write (exporting into `tasks/`, say, stops with an
error). Exporting again into a folder replaces its tasks, so repeat `--unconfined-sandbox` if you used it.
`harbor lint harbor-tasks/*/` checks the tasks.

**The sandbox option.** The evaluator runs every timed process in a [bubblewrap](https://github.com/containers/bubblewrap)
sandbox, and Docker's default security settings stop bubblewrap. So export the tasks
with `--unconfined-sandbox`: it turns off seccomp, AppArmor and the `/proc` masking for the task's containers in
`environment/docker-compose.yaml`. Harbor starts the agent's container and the verifier's from the same file, so the
agent's container gets these settings too. Use the option only on a machine you are willing to expose to the agent's
code. Without it, a trial where bubblewrap cannot run does not start: the measuring service stops at its first step
and Harbor reports that the environment failed. In the agent's container the agent is root and has the network, so
with these settings its code has a much wider reach into the Docker host's kernel interfaces than in a default
container.

**Other options.** `--agent-timeout-s` (default 3600, the default harness's hour; it also sets the tools' clock and
the budget named in the instruction), `--cpus` (4) and `--memory-mb` (8192) for the containers,
`--agent-network no-network` for agents whose model calls are made outside the container (the tools do not use the
network), and `--verifier-network public` for Harbor environments that cannot give a container no network.

**The instruction.** It is the task message that `pws run` sends its agent, rendered from the same template
([`pws/prompt_template/goal.md`](../pws/prompt_template/goal.md)) with the same fields, followed by a short note:
the three tools are shell commands here, and nobody reads a `DONE` reply. PWS does not include the prompts used for
its published results. To use your own, pass `--prompt-dir <dir>` (or set `PWS_PROMPT_DIR`), as for `pws run`:
`goal.md` replaces the template and `tasks/<slug>.md` replaces the generated description of the task
([HARNESS.md](HARNESS.md#prompts)). The workload is never shown to the agent.

**The agent's tools.** In the agent's container:

| Command | What it does |
|---|---|
| `measure` | sends the files that count, as they are in `/app`, to the measuring service. The service compares them with the original code on the task's evaluator, runs the project's tests, and saves the result as a numbered snapshot. It prints the ratio, the noise, the tests and whether the snapshot can be submitted |
| `submit N` | makes snapshot N the answer. The last accepted submit counts. A snapshot the evaluator rejected, or whose tests newly fail, is refused |
| `watch` | time used and left |

The rules are the default harness's, because the service runs its code: a measurement rejected for noise is
repeated up to two more times, and if the time runs out, a snapshot measured after the last submit replaces the
answer when it is valid and its ratio is lower. One `measure` can take several minutes.

## 3. Check one task before you spend anything

```bash
T=harbor-tasks/maroba__findiff__findiff_apply_to_array
harbor run -p $T -a oracle        # submits the merged PR: reward near the task's merged_pr_gain_x (1.33 here)
harbor run -p $T -a nop           # submits nothing: reward 1.0
```

The first build of a task takes a few minutes: it installs the project's pinned packages, and some tasks compile an
extension. The trial's `agent/oracle.txt` has what `measure` and `submit` printed. If `oracle` gives
`checks_passed` below 3 with gate `noise` in `verifier/result.json`, or its `measure` was rejected for noise, the
machine is too busy for stable timing (see [Comparable numbers](#6-comparable-numbers)).

## 4. Run your agent

```bash
harbor run -p harbor-tasks -a claude-code -m anthropic/<model> -n 1 -k 3 -o jobs
harbor run -p harbor-tasks -a <module.path:YourAgent> -n 1 -o jobs          # your own agent
harbor run -p harbor-tasks -i '<task name>' -a terminus-2 -m <model>       # some tasks only
```

`-k 3` runs each task three times; these are the runs (seeds) of the scoring. `-n 1` runs one trial at a time.
The agent gets one hour per task, as in the default harness. Harbor has no cost limit
([section 8](#8-what-is-different-from-the-default-harness)). To change the time limit, export the tasks with
`--agent-timeout-s`: the tools' clock is set at export, so a timeout changed on the `harbor run` command line would
leave the two limits unequal.

## 5. The reward

The reward of a trial is the **run score** of [SCORING.md](SCORING.md), by the rule the default harness applies
after a run:

- The answer is the snapshot of the last accepted `submit`, or the snapshot that replaces it when the time ran out.
  With no answer the reward is 1 and nothing is measured.
- The verifier measures the answer three times. Each check is the evaluator call that `pws score` makes,
  and gives a cost ratio (agent's code / original code, lower is better).
- A check rejected only because the timing was too noisy is measured again, up to three more checks per trial.
- With at least two passing checks, `reward = max(1, 1 / median ratio)`. Otherwise the reward is 1.
- A check fails when an output differs from the original code's, when the timing is too noisy, and for the
  evaluator's other gates. A reward of 1 is the same as changing nothing.

| `verifier/reward.json` | Meaning |
|---|---|
| `reward` | the run score |
| `improvement` | `1 / median ratio` of the passing checks, not raised to 1; 0 with fewer than two passing checks |
| `checks_passed` | how many of the three checks passed |

`verifier/result.json` has the submitted snapshot's number, every check (gate, ratio, base and candidate time,
spread), the checks that were repeated for noise, the CPUs used and whether the base commit's hash equals the one in
the card's `FREEZE.json`. `verifier/check<N>.log` has the evaluator's output. `artifacts/opt/pws/run/answer.json` is
the measuring service's record of the run: every `measure` and `submit`, why the session ended, and the answer's
files.

**No reward.** When fewer than two checks pass and one of them failed for a reason that says nothing about the
agent's code, the verifier writes no reward and exits 1, so Harbor records a verifier error instead of a score of 1.
These reasons are: the evaluator crashed (`rc_*`), the base commit failed (`baseline_*`), one of the evaluator's own
setup gates (`config_*`, `freeze_*`; a `config_*` gate raised in the agent's own process is reported as
`candidate_config_*` and counts as a failed check), `sandbox_unavailable`, `answer_missing` (the measuring service
left no record of the run), and `integrity` (the tests or the base commit changed during the measurement, or the
verifier is not root). Run such a trial again.

## 6. Comparable numbers

- **One trial at a time** (`-n 1`), on a machine with nothing else running. The evaluator times on two CPUs and
  rejects a check whose spread is above the task's limit. Trials that run in parallel on one machine slow each other
  down, and more measurements and checks fail as `noise`. Harbor's `cpus` setting is a quota, not a pinning.
- **x86_64 Linux.** The cards were frozen there.

## 7. From rewards to the benchmark's two numbers

`pws score` reads rows of `model,task,seed,score`. One command writes them from a Harbor job folder:

```bash
uv run python -m pws.harbor.runs jobs/<job> > runs.csv        # add --model NAME to set the model column
uv run pws score runs.csv --set pws
```

It prints, per model, the **performance gain alone** (each run's gain as a share of the merged PR's gain, with a 95%
interval) and the **Score (x)** (geometric mean of the run scores). Four things to know:

- A score needs every task of the set. A trial with no reward is left out and named on stderr; run it again.
- A single `pws eval` prints one check's `improvement_x`, not a run score: do not use it as a row.
- Harbor's own summary is the arithmetic mean of the rewards. It is neither of the two numbers above.
- The model column is the model Harbor recorded for the trial, or the agent's name when there is none.

## 8. What is different from the default harness

A Harbor trial uses the default harness's task message, tools, snapshot and submit rules, time limit, evaluators,
cards and run-score rule. These differences remain:

| Difference | Reason |
|---|---|
| **The agent.** The default harness runs Pi, with a reasoning level set per model, and each time Pi ends its turn with budget left it sends a reminder, until Pi replies `DONE`. A Harbor trial runs your agent, and the run ends when your agent stops. | Harbor owns the agent and its loop. A task cannot send it messages. |
| **No money limit.** The default harness stops a run at $5 at list price. A Harbor trial has only the time limit, and the instruction names only that budget. `watch` reports the time only. | Harbor has no cost limit, and the model calls are made by Harbor's agent, where a task cannot count them. If you want the limit, enforce it in your agent. |
| **When the clock starts.** The tools' clock starts when the measuring service is ready, which is before Harbor installs and starts the agent. So the tools stop taking submits a little before Harbor stops the agent: by the time the agent's setup took. | Harbor's time limit runs from the agent's start, and a task cannot see that moment. Starting early keeps the tools' hour inside Harbor's. |
| **The clock does not pause.** In the default harness the clock pauses while a measurement waits for another run's measurement to finish, and while a measurement rejected for noise is repeated. Here that time counts. | Harbor's time limit cannot be paused. With one trial at a time there is no waiting for another run. |
| **`measure` does not list other edits.** In the default harness `measure` also names the files the agent changed outside the files that count (they are left out of the score in both). | The measuring service receives only the files that count. |
| **Where the agent runs.** The default harness runs the agent without root in a sandbox that shows it only its tree and the task's Python, and `--cores` can keep it off the CPUs used for timing. In Harbor the agent is root in its container, has the network unless you export with `--agent-network no-network`, and shares the machine's CPUs with the measuring service. | Harbor's agents are installed and run in the task's container. |
| **Where the checks run.** The default harness runs the three checks on the machine of the run. Harbor runs them in a fresh container, as an unprivileged user, and stops once two checks can no longer pass. | Harbor's verifier is a separate container. The score is the same: a test compares the two rules on every sequence of check results. |

The published numbers also used prompts that are not published ([HARNESS.md](HARNESS.md#prompts)); that holds for
`pws run` and for Harbor alike. So a Harbor trial with the generic prompts follows the published procedure, but its
numbers are not guaranteed to match the published table.

The projects and their merged PRs are public, so an agent with network access could look the merged PR up. If that
matters to you, read the trajectories, or run an agent whose model calls are made outside the container with
`--agent-network no-network`.

## How the agent is kept from the evaluator

- **Nothing to read.** The agent's image is the last build stage of `environment/Dockerfile`: the base commit, the
  task's packages, its `prepare` steps and the three commands. The evaluator, the card (with the workload) and the
  merged PR are not in it. The measuring service's image is another stage of the same file, built from
  `environment/harness/`, which no stage of the agent's image copies. Harbor uploads `tests/` to the verifier
  container only, after the agent has finished, and `solution/` only for the `oracle` agent. Neither `tests/` nor
  `environment/` contains the merged PR. `tests/test_harbor.py` checks all of this on the exported files.
- **The measuring service is another container.** It has no network and publishes no port. The two containers share
  one folder, which holds the service's Unix socket and is read-only in the agent's container. Over the socket the
  agent can send the content of the files that count, submit a snapshot number, ask for the time, and end its own
  session (what Harbor does when the agent has finished). The replies are the default harness's tool replies: the
  ratio, the noise, the evaluator's gate with a short detail, the test summary and the names of newly failing
  tests.
- **The agent's code runs in the measuring service as it does in the default harness.** The service runs as an
  unprivileged user. The evaluator runs each timed process in its sandbox: the filesystem is read-only, there is no
  network, and the folder with the socket is hidden. The project's tests run in a sandbox that holds only the
  system folders, the task's Python and the tree under test, without the card. While it is timed, that code can
  read the service's files, the card included, as on the machine of a default-harness run
  ([SANDBOX.md](SANDBOX.md#what-the-agents-code-can-reach)); what goes back to the agent is the tool reply. Nothing
  the agent's code does there decides the reward: the verifier measures the answer again.
- **The answer does not pass through the agent's container.** When the agent has finished, Harbor stops its
  container, runs `finish` in the measuring service, and copies the answer file from the service's filesystem.
- **A fresh container.** The verifier runs in a new container of the agent's image, without network and without the
  measuring service. Harbor copies in only the answer file. The verifier writes the answer's files over the base
  commit, so edits elsewhere, installed packages or a changed interpreter in the agent's container never reach the
  measurement. Harbor also copies the agent's `/logs/artifacts` folder; the verifier empties it before it measures.
- **The agent's code still runs in the verifier**, because the evaluator imports it. So the verifier, as root, makes
  `/tests` and `/logs/verifier` root-owned, builds what the evaluator would build on first use (the allocation
  counters), and then runs the evaluator as the unprivileged user `pws-eval`,
  as a non-dumpable process. After every check it kills that user's processes and compares the hashes of `/tests`
  and the base commit with their values at the start; a change is an `integrity` error. The score is read only from
  the evaluator's stdout (one PASS line and exactly one metric line), and root writes the reward.
- The evaluator's own rules apply as in every PWS measurement: see
  [`pws/evaluator/README.md`](../pws/evaluator/README.md).

## If something goes wrong

| What you see | Cause | What to do |
|---|---|---|
| The environment does not start; the `evaluator` container stopped or is unhealthy | bubblewrap cannot create its sandbox in this container, or the project's tests did not run on the original code. The container's log says which | For bubblewrap, export with `--unconfined-sandbox` ([section 2](#2-the-tasks)) |
| No reward; gate `sandbox_unavailable` | bubblewrap cannot create its sandbox in the verifier's container | Export with `--unconfined-sandbox` ([section 2](#2-the-tasks)) |
| No reward; gate `answer_missing` | the measuring service did not write the run's answer (it stopped, or `finish` did not end in time) | Run the trial again; if it stays, open an issue with the trial's `trial.log` |
| `reward` 1.0, `submitted_snapshot` is null | the agent submitted nothing, or every submit was refused | This is the agent's result. `answer.json` lists its measures and submits |
| No reward; gate `rc_*`, `baseline_*`, `config_*`, `freeze_*` or `integrity` | the measurement failed for a reason that is not the agent's change | Run the trial again; if it stays, open an issue with `verifier/result.json` and `check1.log` |
| `reward` 1.0, gate `semantic` | the agent's code gives a different output | This is the agent's result |
| `reward` 1.0, gate `scope_*` or `native_escape` | the agent's edit breaks one of the evaluator's rules for the target files | This is the agent's result |
| `reward` 1.0, gate `noise` | timing still too unstable after the repeated checks | [Section 6](#6-comparable-numbers) |
| The build fails on `uv pip install` | a pinned package has no wheel for your CPU architecture | Use an x86_64 machine |
| Harbor refuses `network_mode = "no-network"` | this Harbor environment cannot give a container no network | Export with `--verifier-network public` |
