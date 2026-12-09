import os

import pytest


@pytest.fixture(autouse=True)
def _environment_is_restored():
    """Commands load a .env file into os.environ; nothing a test sets or loads reaches the next test. The judges'
    keys start blank, so no test asks a judge unless it sets them (a .env in the clone cannot fill a set variable)."""
    before = dict(os.environ)
    os.environ.update(ANTHROPIC_API_KEY="", GEMINI_API_KEY="")
    yield
    os.environ.clear()
    os.environ.update(before)
