"""Greedy loop (`vanilla`), the harness of the Pi arm: every step the coding agent improves the best valid step so
far, with the full history available to the step template. No tree search."""
from typing import Any, Dict, List

from .base import BaseHarness, StepRecord


class VanillaHarness(BaseHarness):
    name = "vanilla"
    prompt_name = "pi"
    description = "Greedy loop: full shell/file exploration allowed, branches from the best valid step."
    allows_shell_exploration = True
    uses_hotspot_analyst_f0 = False

    def step_fields(self, step: int, total_steps: int, parent_step: int, parent_ratio: float, best_step: int,
                    best_ratio: float, history: List[StepRecord]) -> Dict[str, Any]:
        return {"stage": "improve", "history": self.format_history_rows(history)}
