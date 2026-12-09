import pytest

from pws import prompts
from pws.harnesses import AIDE85Harness, StepRecord, VanillaHarness
from pws.loop import task_brief
from pws.tasks import load_card, taskset


def test_no_prompt_dir_is_a_clear_error(monkeypatch):
    monkeypatch.delenv(prompts.ENV, raising=False)
    with pytest.raises(SystemExit, match="not included"):
        prompts.check("aide-85")


def test_templates_from_prompt_dir(tmp_path, monkeypatch):
    monkeypatch.setenv(prompts.ENV, str(tmp_path))
    with pytest.raises(SystemExit, match="missing prompt file"):
        prompts.check("pi")
    (tmp_path / "aide-85.md").write_text("step ${step} ${stage} [${strategy}] ${task}")
    (tmp_path / "strategies.md").write_text("A\n---\nB\n")
    assert prompts.strategies() == ["A", "B"]
    h = AIDE85Harness(config={"seed": 1})
    f = h.step_fields(step=1, total_steps=10, parent_step=0, parent_ratio=1.0, best_step=0, best_ratio=1.0, history=[])
    assert f["stage"] == "draft" and f["strategy"] == "A"
    assert prompts.render(prompts.step_template("aide-85"), {**f, "step": 1, "task": "T"}) == "step 1 draft [A] T"
    with pytest.raises(SystemExit, match="unknown placeholder"):
        prompts.render("${nope}", {})


def test_harness_fields_have_no_prompt_text():
    recs = [StepRecord(step=1, parent_step=0, valid=True, ratio=0.5, diff_summary="1 file changed")]
    f = VanillaHarness().step_fields(step=2, total_steps=5, parent_step=1, parent_ratio=0.5, best_step=1,
                                     best_ratio=0.5, history=recs)
    assert f["history"].startswith("- s1 (from s0): PASS ratio=0.5000")
    assert set(f) <= set(prompts.FIELDS)


def test_task_brief():
    slug = taskset("pws")[0]
    b = task_brief(slug, load_card(slug))
    assert "Metric:" in b and "Editable code:" in b
