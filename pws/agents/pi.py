"""Pi (https://github.com/earendil-works/pi, npm @earendil-works/pi-coding-agent), the open-source coding agent of
the Pi arm, against a model endpoint in one of the request formats of API_TYPES.

The endpoint comes from the model's name and the provider's usual key variable (ANTHROPIC_API_KEY, OPENAI_API_KEY,
GEMINI_API_KEY ...), else from OPENROUTER_API_KEY; a LiteLLM proxy (LITELLM_API_BASE, LITELLM_API_KEY) or any
other endpoint (PWS_API_BASE, PWS_API_KEY) takes every model. One step = one `pi --mode json --no-session ...` call in the working tree. Project context
files, extensions, skills, prompt templates and MCP are switched off, so the model sees only the step prompt
rendered from your templates. Pi's extra system text and message come from pi_system.md and pi_message.md in the
prompt directory, if present (prompts are not included; see pws/prompts.py).

Cost: each assistant message is priced from the token counts pi reports (pws/pricing.py). Pi has no budget
flag, so the event stream is read live and pi is stopped once the step's budget is spent (the overshoot is at most
one model response).

Pi does not sandbox its tools: shell commands run with your permissions and the API key is in pi's environment. Use a
key scoped to the benchmark and run on a machine you do not mind the agent using.
"""
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional

from .. import prompts
from ..pricing import Rates, canonical, tokens_usd

PROVIDER = "pws"
KEY_ENV = "PWS_PI_API_KEY"
# the request formats Pi can speak to a custom endpoint (PWS_API_TYPE); the first is the default
API_TYPES = ("openai-completions", "openai-responses", "anthropic-messages", "google-generative-ai")
# A provider's own API, picked by the start of the model's name: the request format, the default address, the
# variable that moves the address, and the variables that may hold the key.
PROVIDERS = {
    "claude-": ("anthropic-messages", "https://api.anthropic.com", "ANTHROPIC_BASE_URL", ("ANTHROPIC_API_KEY",)),
    "gpt-": ("openai-responses", "https://api.openai.com/v1", "OPENAI_BASE_URL", ("OPENAI_API_KEY",)),
    "gemini-": ("google-generative-ai", "https://generativelanguage.googleapis.com/v1beta", "GEMINI_BASE_URL",
                ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
    "deepseek-": ("openai-completions", "https://api.deepseek.com", "DEEPSEEK_BASE_URL", ("DEEPSEEK_API_KEY",)),
    "grok-": ("openai-completions", "https://api.x.ai/v1", "XAI_BASE_URL", ("XAI_API_KEY",)),
}
# OpenRouter serves any model: used when the model's own provider has no key set, and for a --model written in
# its provider/model form. --model is sent unchanged.
OPENROUTER = ("https://openrouter.ai/api/v1", "OPENROUTER_BASE_URL", "OPENROUTER_API_KEY")
# A LiteLLM proxy, under the names its users already have: every model goes to it, in the chat-completions format.
LITELLM_BASE = ("LITELLM_API_BASE", "LITELLM_BASE_URL", "LITELLM_PROXY_API_BASE")
LITELLM_KEY = ("LITELLM_API_KEY", "LITELLM_PROXY_API_KEY")
THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")
# never hand these to the agent's environment
SECRET_ENV = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)", re.I)


def _text(message: Dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


class PiAgent:
    name = "pi"

    def __init__(self, model: str, rates: Rates, effort: str = "default", max_output_tokens: int = 16000):
        if effort != "default" and effort not in THINKING_LEVELS:
            raise ValueError(f"pi effort must be default or one of {THINKING_LEVELS}")
        self.model, self.rates, self.effort, self.max_output_tokens = model, rates, effort, int(max_output_tokens)
        self.binary = os.environ.get("PWS_PI_BIN") or shutil.which("pi")
        self.model_id = model  # the id sent to the endpoint
        self.missing = ""      # what to set, when no endpoint or key was found
        self.base_url = os.environ.get("PWS_API_BASE", "").rstrip("/")
        self.api_key = os.environ.get("PWS_API_KEY", "")
        self.api_type = os.environ.get("PWS_API_TYPE") or "openai-completions"
        self.source = "PWS_API_BASE"  # where the endpoint came from, for the line `run` prints
        if not self.base_url and not self.api_key:
            base, key = (next((os.environ[k] for k in names if os.environ.get(k)), "")
                         for names in (LITELLM_BASE, LITELLM_KEY))
            if base and key:
                self.base_url, self.api_key, self.source = base.rstrip("/"), key, "the LiteLLM proxy"
            else:
                self._provider()
        self.python_bin: Optional[str] = None  # the task interpreter, put first on PATH

    def _provider(self) -> None:
        """No gateway is set: use the API of the model's own provider, with the key variable everyone already has,
        else OpenRouter if its key is set."""
        name = canonical(self.model)
        found = next((v for start, v in PROVIDERS.items() if name.startswith(start)), None)
        key = next((os.environ[k] for k in found[3] if os.environ.get(k)), "") if found else ""
        if "/" in self.model and os.environ.get(OPENROUTER[2]):
            key = ""  # provider/model is OpenRouter's form of an id: it goes there as written
        if key:
            self.api_type = found[0]  # PWS_API_TYPE is a gateway setting; a provider has one format
            self.base_url, self.api_key = (os.environ.get(found[2]) or found[1]).rstrip("/"), key
            self.model_id, self.source = name, "the provider's API"
        elif os.environ.get(OPENROUTER[2]):
            self.base_url = (os.environ.get(OPENROUTER[1]) or OPENROUTER[0]).rstrip("/")
            self.api_key, self.source, self.api_type = os.environ[OPENROUTER[2]], "OpenRouter", "openai-completions"
        else:
            own = f"{found[3][0]} (the model's own provider), " if found else ""
            self.missing = (f"no API key for the model {self.model!r}. Set one of: {own}OPENROUTER_API_KEY, "
                            "LITELLM_API_BASE and LITELLM_API_KEY (a LiteLLM proxy), or PWS_API_BASE and "
                            "PWS_API_KEY (any other endpoint; PWS_API_TYPE sets its request "
                            "format). Export it, or put it in a .env file in the folder you run from (see "
                            ".env.example)")

    def check(self) -> None:
        if not self.binary:
            raise SystemExit("pi not found: npm install -g @earendil-works/pi-coding-agent (or set PWS_PI_BIN)")
        if not self.base_url or not self.api_key:
            raise SystemExit(self.missing or "set both PWS_API_BASE and PWS_API_KEY (the model "
                                             "endpoint; PWS_API_TYPE sets its request format)")
        if self.api_type not in API_TYPES:
            raise SystemExit(f"PWS_API_TYPE must be one of {', '.join(API_TYPES)}")

    def models_json(self) -> Dict[str, Any]:
        r = self.rates
        return {"providers": {PROVIDER: {
            "baseUrl": self.base_url, "api": self.api_type, "apiKey": f"${KEY_ENV}",
            "models": [{"id": self.model_id, "maxTokens": self.max_output_tokens,
                        "cost": {"input": r.input, "output": r.output, "cacheRead": r.cached_input,
                                 "cacheWrite": r.input}}]}}}

    def argv(self, prompt_file: str) -> List[str]:
        cmd = [self.binary, "--mode", "json", "--no-session", "--no-context-files", "--no-extensions", "--no-skills",
               "--no-prompt-templates", "--no-mcp", "--provider", PROVIDER, "--model", self.model_id]
        system = prompts.pi_system()
        if system:
            cmd += ["--append-system-prompt", system]
        if self.effort != "default":
            cmd += ["--thinking", self.effort]
        message = prompts.pi_message()
        return cmd + [f"@{prompt_file}"] + ([message] if message else [])

    def run(self, prompt: str, cwd: str, timeout_s: int, budget_usd: Optional[float]) -> Dict[str, Any]:
        self.check()
        out: Dict[str, Any] = {"cost_usd": 0.0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0,
                               "tool_calls": 0, "turns": 0, "stop_reason": "", "err": "", "last_message": ""}
        if budget_usd is not None and budget_usd <= 0:
            out.update(stop_reason="budget", err="no budget left")
            return out
        with tempfile.TemporaryDirectory(prefix="pws-pi-") as agent_dir:
            os.chmod(agent_dir, 0o700)
            with open(os.path.join(agent_dir, "models.json"), "w") as f:
                json.dump(self.models_json(), f)
            prompt_file = os.path.join(agent_dir, "task.md")
            with open(prompt_file, "w") as f:
                f.write(prompt)
            env = {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)}
            env.update({KEY_ENV: self.api_key, "PI_CODING_AGENT_DIR": agent_dir, "PYTHONDONTWRITEBYTECODE": "1"})
            if self.python_bin:
                env["PATH"] = os.path.dirname(self.python_bin) + os.pathsep + env.get("PATH", "")
                env["VIRTUAL_ENV"] = os.path.dirname(os.path.dirname(self.python_bin))
            with open(os.path.join(agent_dir, "stderr.log"), "w+", errors="replace") as log:
                p = subprocess.Popen(self.argv(prompt_file), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=log, text=True, start_new_session=True)
                self._consume(p, out, time.monotonic() + timeout_s, budget_usd)
                log.seek(0)
                stderr = log.read()
        if p.returncode and not out["stop_reason"]:
            out["err"] = stderr.strip()[-400:] or f"pi exited with code {p.returncode}"
        out["stop_reason"] = out["stop_reason"] or "finish"
        out["cost_usd"] = round(out["cost_usd"], 6)
        return out

    def _consume(self, p: subprocess.Popen, out: Dict[str, Any], deadline: float, budget: Optional[float]) -> None:
        lines: "queue.Queue[Optional[str]]" = queue.Queue()

        def pump():
            for line in p.stdout:  # type: ignore[union-attr]
                lines.put(line)
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        while True:
            try:
                line = lines.get(timeout=max(0.05, min(1.0, deadline - time.monotonic())))
            except queue.Empty:
                line = ""
            if line is None:
                break
            if time.monotonic() > deadline:
                out["stop_reason"] = "timeout"
            elif line.strip().startswith("{"):
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                kind = ev.get("type")
                if kind == "tool_execution_start":
                    out["tool_calls"] += 1
                elif kind == "message_end" and (ev.get("message") or {}).get("role") == "assistant":
                    msg = ev["message"]
                    u = msg.get("usage") or {}
                    cached = int(u.get("cacheRead") or 0)
                    prompt_tokens = int(u.get("input") or 0) + cached + int(u.get("cacheWrite") or 0)
                    out["input_tokens"] += prompt_tokens
                    out["cached_tokens"] += cached
                    out["output_tokens"] += int(u.get("output") or 0)
                    out["cost_usd"] += tokens_usd(self.rates, prompt_tokens, cached, int(u.get("output") or 0))
                    out["turns"] += 1
                    out["last_message"] = _text(msg) or out["last_message"]
                    if budget is not None and out["cost_usd"] > budget:
                        out["stop_reason"] = "budget"
            if out["stop_reason"]:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                break
        p.wait()
