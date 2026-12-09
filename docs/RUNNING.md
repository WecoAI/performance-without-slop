# Running an agent

`pws run` runs a model on a task with the default harness ([HARNESS.md](HARNESS.md): the agent, its tools, the budget
and the checks). The agent runs in a sandbox: read [SANDBOX.md](SANDBOX.md) before the first run.

## One task first

One run on one small task, with a low cap, shows whether the endpoint, Pi and the sandbox work on your machine
before you pay for a set:

```bash
uv run pws setup maroba__findiff__findiff_apply_to_array
export OPENAI_API_KEY=...                                  # or put it in .env; use a key scoped to this benchmark
uv run pws run maroba__findiff__findiff_apply_to_array --model gpt-6-luna --seeds 1 --cores 2,3 \
    --max-cost 0.5 --max-wall 1200 --out try/
```

It prints one line per measurement and submission, and ends with the run score:

```
  measure #1: ratio 0.8498, tests ok | 68s $0.002
  ...
  submit 7: accepted
DONE maroba__findiff__findiff_apply_to_array seed 1: score 1.244x, $0.008, agent_done
```

That run took 6 minutes. The score of one run is on its `DONE` line and in the `score` field of its record in
`try/runs.jsonl`; `pws score` answers only for a whole task set.

## A whole set

```bash
uv run pws setup pws                     # once: check out and build the 20 tasks
uv run pws run pws --model gpt-6.2-sol --seeds 1,2,3 --cores 2,3 --out runs/
uv run pws score runs/runs.jsonl                  # judges each change, then prints the scores
```

`run` takes a task set or one task. It appends one record per run to `runs/runs.jsonl` and skips runs that are
already there, so the same command continues an interrupted set. Runs go one after another: 20 tasks with 3 seeds
are 60 runs, each at most one hour and $5 plus the three checks after it. To go faster, start the same command
several times with different `--seeds` and `--out` folders (measurements on one machine take turns), then give all
the `runs.jsonl` files to `pws score`.

`score` first has the two judges rate every run with a gain (about $0.30 per run at list prices, see
[SCORING.md](SCORING.md)), into `runs/accept.jsonl`; a run at 1x needs no judgment. It skips runs already judged, so
it can run after each batch of runs. Without the judges' keys, or with `--no-judge`, it reports the performance gain
alone and Score (x).

## The model endpoint

`pws run` picks the endpoint from the model's name and reads the provider's usual key variable:

| Model name starts with | Key | API |
|---|---|---|
| `claude-` (or a short name such as `opus-5.5`) | `ANTHROPIC_API_KEY` | Anthropic (`ANTHROPIC_BASE_URL` moves it) |
| `gpt-` | `OPENAI_API_KEY` | OpenAI (`OPENAI_BASE_URL` moves it) |
| `gemini-` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | Google (`GEMINI_BASE_URL` moves it) |
| `deepseek-` | `DEEPSEEK_API_KEY` | DeepSeek (`DEEPSEEK_BASE_URL` moves it) |
| `grok-` | `XAI_API_KEY` | xAI (`XAI_BASE_URL` moves it) |

**OpenRouter.** With `OPENROUTER_API_KEY` set, any model whose own provider has no key goes to
[OpenRouter](https://openrouter.ai), with `--model` sent unchanged as its model id. So does a `--model` written in
OpenRouter's `provider/model` form (`anthropic/claude-opus-5.5`), whichever other keys are set.

`pws score` needs `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` for its two judges. Export the variables in your
shell, or copy [`.env.example`](../.env.example) to `.env` in the folder you run from; a variable that is already set
keeps its value. If the key of the model that runs is missing, `run` stops and names it.

**A LiteLLM proxy.** Set `LITELLM_API_BASE` and `LITELLM_API_KEY` ([LiteLLM](https://docs.litellm.ai)). Every model
then goes to the proxy, in the chat-completions format, with `--model` sent unchanged as its model id; this wins
over the provider keys above. The judges still call Anthropic and Google directly.

**Any other model, gateway or proxy.** Set `PWS_API_BASE` and `PWS_API_KEY`; they win over
everything above. `--model` is sent unchanged, and `PWS_API_TYPE` is the request format:

| `PWS_API_TYPE` | For |
|---|---|
| `openai-completions` (default) | chat-completions endpoints: most gateways and routers, vLLM, Ollama and other compatible servers |
| `openai-responses` | an endpoint in the format of OpenAI's own API |
| `anthropic-messages` | an Anthropic-format endpoint; reports cache writes |
| `google-generative-ai` | a Google-format endpoint |

`--model` also picks the list price and the model settings: `pws/pricing.py` accepts the short names
(`opus-5.5`) and ids with a `provider/` prefix (`anthropic/claude-opus-5-5`). A model that is not in
`pws/pricing.py` needs `--price INPUT,CACHED,OUTPUT` ($ per 1M tokens) so the dollar cap can be kept. Set
`PWS_PI_BIN` if `pi` is not on your `PATH`.

## Output

Each record in `runs.jsonl` has the task, model and seed, the cost, why the run stopped, the three checks, the
`score` and the `patch`. A run that ended with an error after the agent started still writes a record, scored on
what was submitted; delete its line from `runs.jsonl` to run it again. A run that fails before anything was spent
(Pi does not start, the key is refused) stops the command and writes nothing. When checks failed on the evaluator's
side and fewer than two valid ones are left, the record has `eval_failed: true`, and `pws score` leaves it
out and lists it; with two valid checks the score stands.
