# Performance without Slop (PWS)

**How good are agents at shipping mergeable performance optimizations?**

Agents are good at making code faster while the tests still pass. Tests do not say whether the change is worth
having: whether it leaves the code harder to read, or fits how the maintainers want it built. PWS measures how much
performance an agent gains while keeping its changes maintainable to the standard of open-source maintainers.

Since June 2026, Weco's autoresearch system has opened 522 pull requests with performance optimizations in 274
open-source projects, and maintainers merged 286 of them (as of 1 Dec 2026). Each PWS task starts from one of these
merged PRs. The agent gets the project as it was before the PR and must improve the same metric (run time on most
tasks, memory or throughput on the others) while the output stays correct.

A patch's **Mergeable Score** is its performance gain, in units of the merged PR's gain, times the probability that
the project's maintainers would accept it. An acceptance predictor, trained on what maintainers did with our PRs,
estimates that probability ([docs/SCORING.md](docs/SCORING.md)).

| Task set | Tasks | What it is |
|---|---:|---|
| `pws` | 20 | **PWS**, the benchmark and the default set: 20 tasks from 20 projects |
| `pws-full` | 145 | **PWS-Full**: all tasks, from 75 projects, including the 20 of PWS |

<p align="center">
  <a href="https://lab.weco.ai/published/performance-without-slop-how-good-are-agents-at-sh-eb9e877b26c6af91"><img src="docs/media/pws.gif" alt="Performance without Slop in 30 seconds: what the benchmark measures and how the models score" width="560"></a>
</p>

Read the report at weco-lab: [Performance without Slop: How Good Are Agents at Shipping Mergeable Performance Optimizations?](https://lab.weco.ai/published/performance-without-slop-how-good-are-agents-at-sh-eb9e877b26c6af91).

## Quick start

You need Linux, git, [uv](https://docs.astral.sh/uv/) and [bubblewrap](https://github.com/containers/bubblewrap).
To run an agent you also need Node.js and the [Pi](https://github.com/earendil-works/pi) coding agent
(`npm install -g @earendil-works/pi-coding-agent`).

```bash
git clone https://github.com/WecoAI/performance-without-slop.git && cd performance-without-slop
uv sync
cp .env.example .env                       # put your API keys in it
uv run pws setup pws                       # check out the 20 tasks and build their environments
uv run pws run pws --model gpt-6.2-sol     # one run per task, written to runs/
uv run pws score runs/runs.jsonl           # two judges rate each patch, then the scores are printed
```

`.env` needs the key of the model you run (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`), and both
`ANTHROPIC_API_KEY` and `GEMINI_API_KEY` for the two judges. To try one task first, or to use another endpoint or
more seeds, see [docs/RUNNING.md](docs/RUNNING.md).

**Already have a patch or a pull request?** Give `score` its GitHub link or a diff file. It finds the task, sets it
up, measures the patch and has it judged ([docs/SCORING.md](docs/SCORING.md#score-a-change-you-already-have)):

```bash
uv run pws score https://github.com/OWNER/REPO/pull/123    # a pull request on GitHub
# or
uv run pws score my-change.diff                            # a diff file
```

**Before you run.** PWS runs code you did not write: each project's build steps, and whatever the agent writes. Use
a disposable VM or a user account that holds no credentials, and an API key made for the benchmark.
[docs/SANDBOX.md](docs/SANDBOX.md) says what that code can reach.

## Documentation

| | |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | Requirements, setting up tasks, checking a machine |
| [docs/RUNNING.md](docs/RUNNING.md) | Running an agent: one task first, a whole set, the model endpoint, the output |
| [docs/HARNESS.md](docs/HARNESS.md) | The default harness, the one the published results were made with: the agent, its tools, budget, prompts |
| [docs/SCORING.md](docs/SCORING.md) | The Mergeable Score, the acceptance predictor, and scoring a patch you already have |
| [docs/TASKS.md](docs/TASKS.md) | The tasks, what a task folder holds, licences, the frozen files |
| [docs/SANDBOX.md](docs/SANDBOX.md) | bubblewrap: what it needs, where it does not work, what the agent's code can reach |
| [docs/HARBOR.md](docs/HARBOR.md) | Running the tasks with [Harbor](https://docs.harborframework.com) and your own agent: one command writes the tasks, then `harbor run` |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Instructions for coding agents that work in this repository are in
[AGENTS.md](AGENTS.md).

## Tests

```bash
uv run --extra dev pytest     # includes the check that every frozen card still matches its FREEZE.json
uvx ruff check .
```

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Licence

This repository is licensed under the [Apache License 2.0](LICENSE), copyright Weco AI Ltd. The exception is the
task files that come from an open-source project (`merged_pr.diff`, patches such as `card/positive.patch`, and
workloads built on the project's code): they keep that project's licence. Each task folder names the licence in its
README and holds the project's licence files ([docs/TASKS.md](docs/TASKS.md#licences), [NOTICE](NOTICE)).

## Citation

```
@misc{weco2026pws,
  author = {Dixing Xu and Zhengyao Jiang},
  title  = {Performance without Slop: How Good Are Agents at Shipping Mergeable Performance Optimizations?},
  year   = {2026},
  url    = {https://github.com/WecoAI/performance-without-slop}
}
```

## Acknowledgements

We thank the maintainers who reviewed our PRs and told us what they wanted changed. The version of each PR that
they merged is the reference for its task. If you maintain one of these projects and want its tasks removed, open
an issue and we will remove them.
