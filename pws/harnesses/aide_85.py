"""AIDE_85 search harness (`aide-85`).

The search policy of the AIDE_85 agent from Weco's AIDE-squared work
(https://weco.ai/blog/first-evidence-of-recursive-self-improvement), ported to PWS. Every step a coding
agent edits the target file(s), starting from the parent step this policy picks:

1. Multi-root drafting: the first steps draft from the original code, each with a different strategy
   (strategies.md in the prompt directory; the strategy texts are not included).
2. Debug first: while no step is valid, repair the last rejected one.
3. Fork on a plateau: when the best step has not been beaten for two steps, combine the best two.
4. Otherwise UCB1-lite over the top valid steps:
   norm_gain + 0.12 / sqrt(1 + n_children) - 0.10 * consecutive_regressions.

The step template (not included; see pws/prompts.py) gets the stage, the strategy for the step, the top
steps, the recent history and, once at least 15% of steps were rejected, the recent rejected steps.
"""
import math
import random
from typing import Any, Dict, List, Optional, Tuple

from .base import BaseHarness, StepRecord

NUM_STRATEGIES = 5  # strategy slots; the texts come from strategies.md in the prompt directory


class AIDE85Harness(BaseHarness):
    name = "aide-85"
    prompt_name = "aide-85"
    description = (
        "AIDE_85 search policy: "
        "5-strategy multi-lineage drafting, 4-phase UCB1-lite + softmax bandit tree search, "
        "failure memory, and structural stagnation crossover."
    )
    allows_shell_exploration = False
    uses_hotspot_analyst_f0 = True
    uses_precommit_diagnostic_budget = False
    uses_independent_l3_critic = False

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        super().__init__(config=config)
        self.num_drafts: int = int(self.config.get("num_drafts", 2))
        self.rng = random.Random(int(self.config.get("seed", 574713873)))

    def _lineage_root(self, step_num: int, history: List[StepRecord]) -> int:
        by_step = {h.step: h for h in history}
        curr = step_num
        visited = set()
        while curr in by_step and curr not in visited:
            visited.add(curr)
            p = by_step[curr].parent_step
            if p == 0 or p not in by_step:
                return curr
            curr = p
        return step_num

    def select_parent_and_stage(
        self, step: int, total_steps: int, history: List[StepRecord]
    ) -> Tuple[int, str, Dict[str, Any]]:
        """Return `(parent_step, stage, info)`; info has strategy_index and fork_with."""
        # Scale num_drafts to step budget (for 6-step budget, 2 diverse root drafts; for 12-20 steps, up to 4-5)
        effective_drafts = min(self.num_drafts, max(1, total_steps // 3))
        valid_nodes = [h for h in history if h.valid and h.ratio is not None]
        buggy_nodes = [h for h in history if not h.valid or h.ratio is None]

        # Phase 1: Initial multi-strategy root drafting from s0
        if len(history) < effective_drafts:
            return 0, "draft", {"strategy_index": len(history) % NUM_STRATEGIES, "fork_with": None}

        # Phase 2: Debug-first if no valid solution exists yet
        if not valid_nodes and buggy_nodes:
            last_bug = buggy_nodes[-1]
            return last_bug.parent_step, "debug", {"strategy_index": None, "fork_with": None,
                                                    "repair_step": last_bug.step}

        # Count children and consecutive regressions per valid node
        children_count: Dict[int, int] = {0: 0}
        regressions: Dict[int, int] = {0: 0}
        for h in history:
            children_count[h.step] = 0
            regressions[h.step] = 0
        by_step = {h.step: h for h in history}
        for h in history:
            p = h.parent_step
            children_count[p] = children_count.get(p, 0) + 1
            p_ratio = by_step[p].ratio if (p in by_step and by_step[p].ratio is not None) else 1.0
            if not h.valid or h.ratio is None or h.ratio >= p_ratio:
                regressions[p] = regressions.get(p, 0) + 1
            else:
                regressions[p] = 0

        # Sort valid nodes by ratio ascending (lower ratio = faster)
        ranked_valid = sorted(valid_nodes, key=lambda h: float(h.ratio))
        best_node = ranked_valid[0]

        # Check stagnation (how many recent steps failed to beat best_node)
        steps_since_best = len(history) - best_node.step
        if steps_since_best >= 2 and len(ranked_valid) >= 2:
            second_best = ranked_valid[1]
            return best_node.step, "fork", {"strategy_index": None, "fork_with": second_best.step}

        # Phase 3: UCB1-lite + Softmax over top valid nodes
        ratios = [float(h.ratio) for h in ranked_valid]
        r_min, r_max = min(ratios), max(ratios)
        span = max(r_max - r_min, 1e-6)

        scored_candidates: List[Tuple[float, StepRecord]] = []
        for h in ranked_valid[:5]:
            # Higher norm_gain is better (1.0 for best ratio, 0.0 for slowest valid)
            norm_gain = 1.0 - ((float(h.ratio) - r_min) / span) if len(ranked_valid) > 1 else 1.0
            n_ch = children_count.get(h.step, 0)
            n_reg = regressions.get(h.step, 0)
            ucb = norm_gain + 0.12 / math.sqrt(1.0 + n_ch) - 0.10 * n_reg
            scored_candidates.append((ucb, h))

        scored_candidates.sort(key=lambda x: x[0], reverse=True)
        chosen = scored_candidates[0][1]
        return chosen.step, "improve", {"strategy_index": step % NUM_STRATEGIES, "fork_with": None}

    def select_parent_step(self, history: List[StepRecord]) -> int:
        step = len(history) + 1
        parent_step, _, _ = self.select_parent_and_stage(step, max(step, 6), history)
        return parent_step

    @staticmethod
    def _top_steps(history: List[StepRecord]) -> str:
        valid = sorted([h for h in history if h.valid and h.ratio is not None], key=lambda x: float(x.ratio))
        return "\n".join(f"- s{h.step} (from s{h.parent_step}): ratio={h.ratio:.4f} iqr={h.iqr_rel or 0.0:.4f} "
                         f"| diff: {h.diff_summary[:140]}" for h in valid[:4]) or "(none)"

    @staticmethod
    def _failures(history: List[StepRecord]) -> str:
        buggy = [h for h in history if not h.valid or h.ratio is None]
        if not history or len(buggy) / len(history) < 0.15:
            return ""
        return "\n".join(f"- s{h.step} gate={h.gate}: {h.detail[:140] or h.diff_summary[:140]}" for h in buggy[-4:])

    def step_fields(self, step: int, total_steps: int, parent_step: int, parent_ratio: float, best_step: int,
                    best_ratio: float, history: List[StepRecord]) -> Dict[str, Any]:
        from .. import prompts
        _, stage, info = self.select_parent_and_stage(step, total_steps, history)
        idx = info.get("strategy_index")
        strats = prompts.strategies()
        return {
            "stage": stage,
            "strategy_index": "" if idx is None else idx,
            "strategy": strats[idx % len(strats)] if (idx is not None and strats) else "",
            "fork_with": "" if info.get("fork_with") is None else f"s{info['fork_with']}",
            "top_steps": self._top_steps(history),
            "history": self.format_history_rows(history[-6:]),
            "failures": self._failures(history),
        }
