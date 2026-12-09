"""Search harnesses of the two arms in the PWS results."""
from .aide_85 import AIDE85Harness
from .base import BaseHarness, StepRecord
from .vanilla import VanillaHarness

HARNESS_REGISTRY = {h.name: h for h in (AIDE85Harness, VanillaHarness)}

__all__ = ["AIDE85Harness", "BaseHarness", "StepRecord", "VanillaHarness", "HARNESS_REGISTRY"]
