# The default harness

The published results were made with one harness, and `pws run` uses the same one by default.

The agent is [Pi](https://github.com/earendil-works/pi), an open-source coding agent. It gets the code at the base
commit, a tool that measures performance on the task's evaluator, a tool that submits a patch, and a budget of one
hour and $5. Every measurement also checks that the output is still correct and runs the project's own tests where
it has them, and a patch that fails cannot be submitted. After the run, the submitted patch is measured three more
times, and those checks give the run score ([SCORING.md](SCORING.md)). A run with no submission scores 1x.

The agent runs in a sandbox ([SANDBOX.md](SANDBOX.md)). To run it, see [RUNNING.md](RUNNING.md).

## Budget and cost

A run ends at $5 at list price or one hour, whichever comes first (`--max-cost`, `--max-wall`; `--max-cost 0` for no
money cap). Cost is priced from the tokens Pi reports, with the list prices in `pws/pricing.py`. For Claude
models, cache writes cost extra at list price; counting them needs an endpoint that reports cache writes
(`anthropic-messages` does).

## Prompts

PWS does not publish the prompts used for the published results. `pws run` uses the generic
prompts in [`pws/prompt_template/`](../pws/prompt_template), so its scores are not guaranteed to
match the published numbers. To use your own, copy that folder, edit it and pass `--prompt-dir DIR` (or set
`PWS_PROMPT_DIR`); the placeholders are listed in `pws/prompts.py`.

## Other harnesses

`--arm aide-85` (AIDE_85, the search harness from Weco's
[AIDE² post](https://weco.ai/blog/first-evidence-of-recursive-self-improvement)) and `--arm pi` (Pi in a step loop)
are also included. They have no default prompts: pass `--prompt-dir` with `aide-85.md` or `pi.md`. Their coding
agent is not sandboxed, they show the agent the workload's source, and they do not run the project's tests.
