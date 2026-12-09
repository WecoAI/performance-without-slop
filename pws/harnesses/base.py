"""Harness interface: a harness picks the parent step and supplies the values for the step template; the run loop
does the rest. Prompt templates are not included (pws/prompts.py)."""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class StepRecord:
    step: int
    parent_step: int
    valid: bool
    ratio: Optional[float]
    gate: Optional[str] = None
    iqr_rel: Optional[float] = None
    wall_s: float = 0.0
    tool_calls: int = 0
    diff_summary: str = ""
    detail: str = ""
    mechanism: str = "auto"
    summary: str = ""
    agent_notes: str = ""
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    extra: Dict[str, Any] = field(default_factory=dict)


class BaseHarness:
    """Abstract base class for pluggable optimization harnesses."""

    name: str = "base"
    prompt_name: str = ""  # <prompt_name>.md in the prompt directory
    description: str = "Base optimization harness"
    allows_shell_exploration: bool = True
    uses_hotspot_analyst_f0: bool = False
    uses_precommit_diagnostic_budget: bool = False
    uses_independent_l3_critic: bool = False

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}

    def select_parent_step(self, history: List[StepRecord]) -> int:
        """Select the parent step to branch from (default: greedy best valid step)."""
        best_step = 0
        best_ratio = 1.0
        for h in history:
            if h.valid and h.ratio is not None and h.ratio < best_ratio:
                best_ratio = h.ratio
                best_step = h.step
        return best_step

    def step_fields(
        self,
        step: int,
        total_steps: int,
        parent_step: int,
        parent_ratio: float,
        best_step: int,
        best_ratio: float,
        history: List[StepRecord],
    ) -> Dict[str, Any]:
        """Harness-specific values for the step template (see pws/prompts.py). The prompt text itself is
        not included in PWS."""
        raise NotImplementedError

    @staticmethod
    def format_history_rows(history: List[StepRecord]) -> str:
        rows = []
        for h in history:
            status = (
                f"PASS ratio={h.ratio:.4f} iqr={h.iqr_rel or 0.0:.4f}"
                if h.valid and h.ratio is not None
                else f"REJECTED gate={h.gate}"
            )
            rows.append(
                f"- s{h.step} (from s{h.parent_step}): {status} | wall={h.wall_s:.1f}s | tools={h.tool_calls} "
                f"| diff: {h.diff_summary[:180]}"
            )
        return "\n".join(rows) if rows else "(none)"
