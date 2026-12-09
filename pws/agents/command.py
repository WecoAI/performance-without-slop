"""Any command-line coding agent as the editor of a step.

    --agent command --agent-cmd 'my-agent --non-interactive --prompt-file {prompt_file}'

The command runs in the working tree with the prompt in {prompt_file} (and on stdin). PWS cannot see the
tokens such a command spends, so only the wall-clock budget applies unless the command prints a final JSON line
with "cost_usd" (and optionally input_tokens, cached_tokens, output_tokens).
"""
from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import tempfile
from typing import Any, Dict, Optional


class CommandAgent:
    name = "command"

    def __init__(self, template: str):
        if not template:
            raise SystemExit("--agent command needs --agent-cmd")
        self.template = template
        self.python_bin: Optional[str] = None

    def run(self, prompt: str, cwd: str, timeout_s: int, budget_usd: Optional[float]) -> Dict[str, Any]:
        out: Dict[str, Any] = {"cost_usd": 0.0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0,
                               "tool_calls": 0, "stop_reason": "finish", "err": ""}
        with tempfile.NamedTemporaryFile("w", suffix=".md", prefix="pws-prompt-", delete=False) as f:
            f.write(prompt)
            pf = f.name
        env = dict(os.environ)
        if self.python_bin:
            env["PATH"] = os.path.dirname(self.python_bin) + os.pathsep + env.get("PATH", "")
        cmd = self.template.replace("{prompt_file}", shlex.quote(pf))
        p = subprocess.Popen(cmd, shell=True, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            stdout, stderr = p.communicate(prompt, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            stdout, stderr = p.communicate()
            out["stop_reason"] = "timeout"
        finally:
            os.unlink(pf)
        if p.returncode and out["stop_reason"] != "timeout":
            out["err"] = (stderr or "").strip()[-400:]
        for line in reversed((stdout or "").splitlines()):
            if line.strip().startswith("{") and "cost_usd" in line:
                try:
                    j = json.loads(line)
                except ValueError:
                    break
                for k in ("cost_usd", "input_tokens", "cached_tokens", "output_tokens"):
                    if k in j:
                        out[k] = j[k]
                break
        return out
