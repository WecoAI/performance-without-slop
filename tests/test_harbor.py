"""Harbor export: task layout, what the agent's container can and cannot hold, skip reasons, the verifier's
outcome rules (the reward is the run score of docs/SCORING.md, by the default harness's rule), and the default
harness's tools as a Harbor trial reaches them."""
import json
import os
import shutil
import subprocess
import sys
import threading
import tomllib

import pytest

from pws import cli, goal, scoring
from pws.evaluate import SCRIPTS
from pws.evaluate import parse as eval_parse
from pws.harbor import export as hx
from pws.harbor import grade as hg
from pws.harbor import runs as hr
from pws.harbor import sidecar, tools
from pws.paths import EVALUATOR_DIR, TASKS_DIR
from pws.tasks import load_card, load_task, taskset
from test_goal import MOD, measuring_run

SLUG = "maroba__findiff__findiff_apply_to_array"                       # pb_eval
OTHER_EVALUATORS = [
    ("ikalchev__HAP-python__hds_encode_alloc_count", "mm_eval"),
    ("smittix__intercept__subghz_inspect_envelope_columns__peak_memory_bytes", "census"),
]


def _read(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def _files(root):
    return sorted(os.path.relpath(os.path.join(dp, fn), root) for dp, _, fns in os.walk(root) for fn in fns)


# ------------------------------------------------------------------------------------------------ the export
def test_export_layout(tmp_path):
    out = hx.export_task(SLUG, str(tmp_path))
    task = load_task(SLUG)
    cfg = tomllib.loads(_read(os.path.join(out, "task.toml")))
    assert cfg["schema_version"] == "1.4"
    # only the answer the measuring service wrote reaches grading: nothing is taken from the agent's container
    assert cfg["artifacts"] == [{"source": hg.ANSWER, "service": hx.SERVICE}]
    assert cfg["verifier"]["collect"] == [{"command": "finish", "service": hx.SERVICE,
                                           "timeout_sec": goal.EVAL_TIMEOUT_S + goal.TEST_TIMEOUT_S}]
    assert cfg["environment"]["env"] == {"COMPOSE_PROFILES": hx.PROFILE}       # the service runs beside the agent,
    assert "env" not in cfg["verifier"]["environment"]                         # not in the verifier's environment
    assert cfg["agent"]["timeout_sec"] == 3600                                 # the default harness's hour
    assert cfg["verifier"]["environment_mode"] == "separate"
    assert cfg["verifier"]["environment"]["storage_mb"] == cfg["environment"]["storage_mb"]
    assert cfg["verifier"]["environment"]["network_mode"] == "no-network"      # the agent keeps public network
    assert cfg["environment"]["network_mode"] == "public"
    assert cfg["verifier"]["timeout_sec"] == (hg.CHECKS + hg.NOISE_RETRIES) * hg.EVAL_TIMEOUT_S + hg.SETUP_TIMEOUT_S
    assert cfg["task"]["name"] == hr.harbor_name(SLUG)
    meta = cfg["metadata"]
    assert meta["slug"] == SLUG and meta["base_sha"] == task["base_sha"]
    assert meta["merged_pr_gain_x"] == task["merged_pr_gain_x"] and meta["evaluator"] == "pb_eval"
    dockerfile = _read(os.path.join(out, "environment", "Dockerfile"))
    assert task["base_sha"] in dockerfile and "/opt/pws/baseline" in dockerfile and "bubblewrap" in dockerfile
    assert f"useradd --system --no-create-home --shell /usr/sbin/nologin {hg.EVAL_USER}" in dockerfile
    assert dockerfile.splitlines()[0] == f"FROM {hx.BASE_IMAGE} AS task" and "@sha256:" in hx.BASE_IMAGE
    assert "@sha256:" in hx.UV_IMAGE and f"uv venv -q --python {task['python']} /opt/pws/env" in dockerfile
    assert _read(os.path.join(out, "environment", "requirements.txt")) == _read(os.path.join(TASKS_DIR, SLUG, "requirements.txt"))
    assert _files(out) == sorted(
        ["environment/Dockerfile", "environment/requirements.txt", "environment/docker-compose.yaml",
         "environment/tools.py", "instruction.md", "task.toml", "solution/solve.sh", "solution/merged_pr.patch",
         f"environment/harness/tasks/{SLUG}/task.json"]
        + [f"environment/harness/tasks/{SLUG}/card/{fn}" for fn in ("card.json", "workload.py", "FREEZE.json")]
        + [f"environment/harness/pws/{fn}" for fn in hx.SIDECAR_FILES]
        + [f"environment/harness/pws/evaluator/{fn}" for fn in hx.FAMILIES["pb_eval"]["files"]]
        + [
         "tests/test.sh", "tests/grade.py", "tests/eval_launcher.py", "tests/grade.json",
           "tests/card/card.json", "tests/card/workload.py", "tests/card/FREEZE.json"]
        + [f"tests/evaluator/{fn}" for fn in hx.FAMILIES["pb_eval"]["files"]])
    test_sh = _read(os.path.join(out, "tests", "test.sh"))
    assert os.access(os.path.join(out, "tests", "test.sh"), os.X_OK) and "||" not in test_sh   # no fallback reward
    assert "exec /usr/bin/python3 -I " in test_sh              # not the task interpreter the image puts on PATH
    for fn in hx.GRADER_FILES:
        assert _read(os.path.join(out, "tests", fn)) == _read(os.path.join(os.path.dirname(hg.__file__), fn))
    solve = _read(os.path.join(out, "solution", "solve.sh"))                   # the oracle is `pws eval`'s reference
    assert "--include=findiff/findiff.py /solution/merged_pr.patch\nmeasure\nsubmit 1\n" in solve
    assert _read(os.path.join(out, "solution", "merged_pr.patch")) == _read(os.path.join(TASKS_DIR, SLUG, "card", "positive.patch"))


@pytest.mark.parametrize("slug", [SLUG] + [s for s, _ in OTHER_EVALUATORS])
def test_evaluator_and_card_are_copied_as_they_are(tmp_path, slug):
    """The frozen files, byte for byte: the evaluator's HARNESS_FILES (what FREEZE.json pins) and the card without
    its patches."""
    out = hx.export_task(slug, str(tmp_path))
    fam = hx.FAMILIES[load_task(slug)["evaluator"]]
    card = os.path.join(TASKS_DIR, slug, "card")
    with open(os.path.join(card, "FREEZE.json")) as f:
        pinned = json.load(f)["freeze"]["harness_sha256"]
    assert sorted(os.listdir(os.path.join(out, "tests", "evaluator"))) == sorted(fam["files"]) == sorted(pinned)
    for fn in fam["files"]:
        assert _read(os.path.join(out, "tests", "evaluator", fn), "rb") == _read(hx.harness_file_path(fam, fn), "rb")
    kept = sorted(fn for fn in os.listdir(card) if not fn.endswith(".patch"))
    assert sorted(os.listdir(os.path.join(out, "tests", "card"))) == kept
    for fn in kept:
        assert _read(os.path.join(out, "tests", "card", fn), "rb") == _read(os.path.join(card, fn), "rb")


def _stages(dockerfile):
    """The instructions of each build stage (no comments), by name; the last stage (the agent's image) is ""."""
    stages, name = {}, None
    for ln in dockerfile.splitlines():
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith("FROM "):
            name = ln.split(" AS ")[1] if " AS " in ln else ""
        stages.setdefault(name, []).append(ln)
    return stages


@pytest.mark.parametrize("slug", [SLUG] + [s for s, _ in OTHER_EVALUATORS])
def test_agent_container_has_no_evaluator_workload_or_merged_pr(tmp_path, slug):
    """Harbor gives the agent instruction.md and a container of the image the Dockerfile's last stage builds; tests/
    goes to the verifier container only, solution/ to the oracle agent only, and environment/harness/ to the image
    of the measuring service only. So the last stage and the stage it starts from may copy nothing but the
    requirements, the prepare steps and the tools, none of which may hold the evaluator, a card file (the workload)
    or the merged PR, and tests/ and the harness must not hold the merged PR either."""
    out = hx.export_task(slug, str(tmp_path), unconfined_sandbox=True)
    tdir = os.path.join(TASKS_DIR, slug)
    card_files = [os.path.join(tdir, "card", fn) for fn in os.listdir(os.path.join(tdir, "card"))]
    secret = card_files + [os.path.join(tdir, "merged_pr.diff")]
    secret += [os.path.join(dp, fn) for dp, _, fns in os.walk(EVALUATOR_DIR) for fn in fns]
    secret = {_read(p, "rb") for p in secret}
    stages = _stages(_read(os.path.join(out, "environment", "Dockerfile")))
    assert list(stages) == ["task", hx.SERVICE, ""] and stages[""][0] == "FROM task"
    assert stages[hx.SERVICE][0] == f"FROM task AS {hx.SERVICE}"
    copied = {name: [ln.split()[1] for ln in lines if ln.startswith("COPY ") and "--from=" not in ln]
              for name, lines in stages.items()}
    assert set(copied["task"]) <= {"requirements.txt", "prepare.sh"} and copied[""] == ["tools.py"]
    assert copied[hx.SERVICE] == ["harness"]                                   # the only stage with the evaluator
    assert set(os.listdir(os.path.join(out, "environment"))) == {
        "Dockerfile", "docker-compose.yaml", "harness", *copied["task"], *copied[""]}
    for rel in ["instruction.md"] + [f"environment/{fn}" for fn in copied["task"] + copied[""]]:
        data = _read(os.path.join(out, rel), "rb")
        assert data not in secret, rel
        for name in ("workload.py", "pb_eval", "mm_eval", "positive.patch", "merged_pr", "/tests", "/solution"):
            assert name.encode() not in data, (rel, name)
    for ln in stages["task"] + stages[""]:
        assert not any(name in ln for name in ("harness", "COPY tests", "COPY solution", "/tests", "/solution")), ln
    # the agent's container reaches the service only through the socket's folder, and the service has no network
    compose = _read(os.path.join(out, "environment", "docker-compose.yaml"))
    main, service = compose.split(f"\n  {hx.SERVICE}:\n")
    folder = os.path.dirname(tools.SOCKET)
    assert f"- pws-tools:{folder}:ro\n" in main and "build:" not in main and "/harness" not in compose
    assert "network_mode: none" in service and f"target: {hx.SERVICE}" in service and "ports" not in compose
    assert f"profiles: [{hx.PROFILE}]" in service and service.count("- pws-tools:") == 1
    workload = _read(os.path.join(tdir, "card", "workload.py"))
    instr = _read(os.path.join(out, "instruction.md"))
    body = [ln.strip() for ln in workload.splitlines() if len(ln.strip()) > 25]
    assert body and not any(ln in instr for ln in body)                        # no line of the workload
    merged = [os.path.join(tdir, "merged_pr.diff")] + [p for p in card_files if p.endswith(".patch")]
    for folder in ("tests", "environment"):
        for rel in _files(os.path.join(out, folder)):
            assert not rel.endswith((".patch", ".diff")), rel
            assert _read(os.path.join(out, folder, rel), "rb") not in {_read(p, "rb") for p in merged}, rel


def test_instruction_is_the_default_harness_task_message(tmp_path, monkeypatch):
    """The text `pws run` sends its agent, with Harbor's budget (the hour, no money limit), and one note on how the
    tools are called in the container."""
    monkeypatch.delenv(goal.prompts.ENV, raising=False)
    card = load_card(SLUG)
    instr = _read(os.path.join(hx.export_task(SLUG, str(tmp_path)), "instruction.md"))
    message = goal.build_prompt(SLUG, hg.PYTHON, bool(card.get("test_cmd")), None, 3600)
    assert instr == message.rstrip() + "\n" + hx.HARBOR_NOTE
    assert "Budget: 60 minutes\n" in instr and "$" not in instr
    assert "`measure`, `submit N`" in hx.HARBOR_NOTE and "`watch`" in hx.HARBOR_NOTE
    other = _read(os.path.join(hx.export_task(SLUG, str(tmp_path), agent_timeout_s=7200), "instruction.md"))
    assert "Budget: 120 minutes\n" in other


def test_the_agents_shell_is_the_default_harness_shell(tmp_path):
    """What the task message says about the shell holds in the agent's image: the task interpreter first on PATH,
    the tree importable (the card's import root first), and the repository root as the working folder."""
    for slug, path in ((SLUG, "/app"), ("graphql-python__graphql-core__natural_compare_natural_comparison_key",
                                        "/app/src:/app")):
        agent = "\n".join(_stages(_read(os.path.join(hx.export_task(slug, str(tmp_path)), "environment",
                                                     "Dockerfile")))[""])
        assert f"ENV PATH={os.path.dirname(hg.PYTHON)}:$PATH " in agent and f" PYTHONPATH={path} " in agent
        assert agent.endswith("WORKDIR /app")
        assert "COPY tools.py /usr/local/bin/measure\nRUN ln -s measure /usr/local/bin/submit && ln -s measure " \
               "/usr/local/bin/watch\n" in agent


def test_a_prompt_directory_changes_the_instruction_as_it_changes_the_default_harness(tmp_path, monkeypatch):
    monkeypatch.delenv(goal.prompts.ENV, raising=False)
    prompts = tmp_path / "prompts"
    (prompts / "tasks").mkdir(parents=True)
    (prompts / "tasks" / f"{SLUG}.md").write_text("MY OWN TASK TEXT for $this task\n")
    out = tmp_path / "out"
    assert cli.main(["harbor-export", SLUG, "--out", str(out), "--prompt-dir", str(prompts)]) == 0
    instr = (out / SLUG / "instruction.md").read_text()
    assert "MY OWN TASK TEXT for $this task" in instr and "Target: lower the run time" not in instr
    assert "Use the measure tool" in instr and instr.endswith(hx.HARBOR_NOTE)             # the rest stays
    (prompts / "goal.md").write_text("MY TEMPLATE $${slug}: ${task}\n")
    assert cli.main(["harbor-export", SLUG, "--out", str(out), "--prompt-dir", str(prompts)]) == 0
    instr = (out / SLUG / "instruction.md").read_text()
    assert instr == "MY TEMPLATE ${slug}: MY OWN TASK TEXT for $this task\n" + hx.HARBOR_NOTE
    assert instr == goal.build_prompt(SLUG, hg.PYTHON, True, None, 3600).rstrip() + "\n" + hx.HARBOR_NOTE
    with pytest.raises(SystemExit, match="not a directory"):
        cli.main(["harbor-export", SLUG, "--out", str(out), "--prompt-dir", str(tmp_path / "nope")])


def test_every_task_exports(tmp_path):
    slugs = sorted(d for d in os.listdir(TASKS_DIR) if os.path.isdir(os.path.join(TASKS_DIR, d)))
    rep = hx.export(slugs, str(tmp_path))
    assert sorted(rep["exported"]) == slugs and not rep["skipped"]
    names = set()
    for slug in rep["exported"]:
        cfg = tomllib.loads(_read(os.path.join(tmp_path, slug, "task.toml")))
        names.add(cfg["task"]["name"])
        assert cfg["metadata"]["slug"] == slug and cfg["metadata"]["merged_pr_gain_x"] > 1
        g = json.loads(_read(os.path.join(tmp_path, slug, "tests", "grade.json")))
        assert g["family"] == load_task(slug)["evaluator"] and g["checks"] == 3
    assert len(names) == len(rep["exported"])                                  # Harbor task names are unique


def test_task_prepare_steps_and_packages_reach_the_dockerfile(tmp_path):
    slug = "Unidata__netcdf4-python__utils__StartCountStride"
    out = hx.export_task(slug, str(tmp_path))
    dockerfile = _read(os.path.join(out, "environment", "Dockerfile"))
    assert "libnetcdf-dev libhdf5-dev" in dockerfile
    assert dockerfile.index("sh /opt/pws/prepare.sh") < dockerfile.index("cp -a /app /opt/pws/baseline")
    script = _read(os.path.join(out, "environment", "prepare.sh"))
    assert script.splitlines()[:2] == ["#!/bin/sh", "set -e"]
    assert "/opt/pws/env/bin/python setup.py -q build_ext --inplace" in script and "{python}" not in script
    torch = _read(os.path.join(hx.export_task("opengeos__segment-geospatial__samgeo3_save_masks", str(tmp_path)),
                               "environment", "Dockerfile"))
    assert f"UV_EXTRA_INDEX_URL={hx.TORCH_CPU} " in torch                      # its requirements pin torch +cpu
    assert "UV_EXTRA_INDEX_URL" not in dockerfile
    bare = hx.export_task("theopolis__uefi-firmware-parser__fvh_scan_throughput", str(tmp_path))   # no packages
    assert "uv venv -q --python 3.12 /opt/pws/env\n" in _read(os.path.join(bare, "environment", "Dockerfile"))
    # uv's own interpreter (with Python.h for the build_ext above), never Ubuntu's python3, which has no headers
    assert "ENV UV_PYTHON_PREFERENCE=only-managed " in dockerfile
    assert dockerfile.index("UV_PYTHON_PREFERENCE=only-managed") < dockerfile.index("uv venv ")


def test_families_are_the_evaluators_of_pws_eval():
    assert set(hx.FAMILIES) == set(SCRIPTS)
    for name, fam in hx.FAMILIES.items():
        assert os.path.join(fam["dir"], fam["script"]) == SCRIPTS[name]
        assert "isolation.py" in fam["files"] and "native_escape.py" in fam["files"]
    assert "alloc_census.c" in hx.FAMILIES["census"]["files"] and "alloc_counter.c" in hx.FAMILIES["mm_eval"]["files"]
    for fam, (mod, fn) in hx.SHIMS.items():                                    # the function grade.setup calls exists
        assert f"def {fn}(" in _read(os.path.join(hx.FAMILIES[fam]["dir"], mod + ".py"))


def test_the_measuring_service_imports_from_its_files_alone(tmp_path):
    """environment/harness/ is all of this repository the service's image holds."""
    for slug in [SLUG] + [s for s, _ in OTHER_EVALUATORS]:
        fam = hx.FAMILIES[load_task(slug)["evaluator"]]
        dst = tmp_path / slug
        hx.copy_harness(slug, fam, str(dst))
        code = ("from pws.harbor import sidecar; from pws import evaluate, tasks; import os, sys; s = sys.argv[1]; "
                "assert os.path.isfile(evaluate.script_for(s)) and tasks.load_card(s)['target_files']")
        r = subprocess.run([sys.executable, "-I", "-m", "pws.harbor.tools"], capture_output=True, text=True,
                           cwd=str(dst))
        assert "usage: measure | submit" in r.stderr
        r = subprocess.run([sys.executable, "-c", code, slug], capture_output=True, text=True, cwd=str(dst),
                           env={"PATH": os.environ["PATH"]})
        assert r.returncode == 0, f"{slug}: {r.stderr[-400:]}"


def test_exported_evaluators_import(tmp_path):
    """Each exported evaluator folder imports on its own (the verifier has nothing else of this repository)."""
    for name, fam in hx.FAMILIES.items():
        dst = tmp_path / name
        hx.copy_evaluator(fam, str(dst))
        code = f"import sys; sys.path.insert(0, {str(dst)!r}); import {fam['script'][:-3]}"
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, cwd=str(dst))
        assert r.returncode == 0, f"{name}: {r.stderr[-400:]}"


def test_verifier_network_can_be_public(tmp_path):
    out = hx.export_task(SLUG, str(tmp_path), verifier_network="public")
    assert tomllib.loads(_read(os.path.join(out, "task.toml")))["verifier"]["environment"]["network_mode"] == "public"


def test_sandbox_options_are_opt_in(tmp_path):
    # Docker's default seccomp / AppArmor / masked /proc stop bubblewrap. The options also reach the agent's
    # container, so only --unconfined-sandbox writes them (for both containers).
    out = hx.export_task(SLUG, str(tmp_path / "plain"))
    assert "unconfined" not in _read(os.path.join(out, "environment", "docker-compose.yaml"))
    out = hx.export_task(SLUG, str(tmp_path / "unconfined"), unconfined_sandbox=True)
    compose = _read(os.path.join(out, "environment", "docker-compose.yaml"))
    options = "    security_opt:\n      - seccomp=unconfined\n      - apparmor=unconfined\n      - systempaths=unconfined\n"
    main, service = compose.split(f"  {hx.SERVICE}:\n")
    assert options in main and options in service


def test_old_export_folders_are_refused_or_removed(tmp_path, monkeypatch):
    other = OTHER_EVALUATORS[0][0]
    hx.export([SLUG], str(tmp_path))
    with pytest.raises(SystemExit):                    # another task set into the same folder
        hx.export([other], str(tmp_path))
    os.makedirs(tmp_path / other / "tests")            # an older export of a task that is skipped now
    (tmp_path / other / "task.toml").write_text("")
    (tmp_path / other / "tests" / "grade.py").write_text("")
    exportable = hx.check_exportable

    def check(slug):
        if slug == other:
            raise hx.Skip("cannot be exported")
        return exportable(slug)
    monkeypatch.setattr(hx, "check_exportable", check)
    rep = hx.export([SLUG, other], str(tmp_path))
    assert other in rep["skipped"] and not (tmp_path / other).exists()


def test_folders_that_are_not_exports_are_never_deleted(tmp_path):
    src = tmp_path / SLUG                              # e.g. `--out tasks`: the task's own source folder
    shutil.copytree(os.path.join(TASKS_DIR, SLUG), src)
    before = _files(src)
    with pytest.raises(SystemExit, match="not an exported task"):
        hx.export([SLUG], str(tmp_path))
    with pytest.raises(SystemExit, match="not an exported task"):
        hx.export_task(SLUG, str(tmp_path))
    assert _files(src) == before and not (tmp_path / "EXPORT.json").exists()
    (tmp_path / "other").mkdir()
    link = tmp_path / "out" / OTHER_EVALUATORS[0][0]
    link.parent.mkdir()
    link.symlink_to(tmp_path / "other")                # a link is not followed or removed either
    with pytest.raises(SystemExit):
        hx.export([link.name], str(link.parent))
    assert link.is_symlink()


# ------------------------------------------------------------------------------------------------ the verifier
@pytest.fixture
def grader(tmp_path, monkeypatch):
    """grade.main() with a fake evaluator script and a submitted answer; run(body) -> (exit code, reward or None,
    result). The body runs once per check; `n` is the number of the check (1, 2, 3, ...)."""
    card = tmp_path / "card"
    card.mkdir()
    (card / "card.json").write_text(json.dumps({"slug": "x", "metric": "m_time_ratio", "deadline_s": 30,
                                                "target_files": ["mod.py"]}))
    (tmp_path / "cand").mkdir()
    (tmp_path / "answer.json").write_text(json.dumps({"snapshot": 1, "targets": {"mod.py": "x = 2\n"}}))
    monkeypatch.setattr(hg, "ANSWER", str(tmp_path / "answer.json"))
    monkeypatch.setattr(hg, "CARD", str(card))
    monkeypatch.setattr(hg, "EVAL_DIR", EVALUATOR_DIR)                    # the real scope rules
    monkeypatch.setattr(hg, "CONFIG", str(tmp_path / "grade.json"))
    monkeypatch.setattr(hg, "OUT", str(tmp_path / "logs"))
    monkeypatch.setattr(hg, "BASELINE", str(tmp_path / "baseline"))
    monkeypatch.setattr(hg, "AGENT_ARTIFACTS", str(tmp_path / "artifacts"))
    monkeypatch.setattr(hg, "CAND", str(tmp_path / "cand"))
    monkeypatch.setattr(hg, "privileged", lambda: False)                  # these tests never change users or owners
    monkeypatch.setattr(hg, "sandbox_problem", lambda work: None)         # bubblewrap may be missing where tests run
    monkeypatch.setenv(hg.ALLOW_UNPRIVILEGED, "1")
    monkeypatch.delenv(hg.NO_ISOLATION, raising=False)
    count = tmp_path / "n"

    def run(body):
        ev = tmp_path / "fake_eval.py"
        ev.write_text(f"import os, sys\np = {str(count)!r}\nn = int(open(p).read()) + 1 if os.path.exists(p) else 1\n"
                      "open(p, 'w').write(str(n))\n" + body)
        monkeypatch.setattr(hg, "EVAL", str(ev))
        if count.exists():
            count.unlink()
        rc = hg.main()
        rw = tmp_path / "logs" / "reward.json"
        out = (rc, json.loads(rw.read_text()) if rw.exists() else None,
               json.loads((tmp_path / "logs" / "result.json").read_text()))
        if rw.exists():
            rw.unlink()
        return out
    return run


def _prints(text, rc=0):
    return f"print({text!r})\nsys.exit({rc})\n"


def _pass(ratio, prefix="pb_eval"):
    return f"{prefix}: PASS kind=wall pairs=9 baseline_ms=10.0 candidate_ms=5.0 iqr_rel=0.01 core=2\nm_time_ratio: {ratio}"


def _sequence(*outputs):
    """A fake evaluator that prints outputs[n-1] at check n: a PASS (exit 0) or a REJECTED line (exit 1)."""
    return f"o = {list(outputs)!r}[n - 1]\nprint(o)\nsys.exit(0 if 'PASS' in o else 1)\n"


PASS_HALF = _pass(0.5)
SEMANTIC = "pb_eval: REJECTED gate=semantic detail=output differs"
NOISE = "pb_eval: REJECTED gate=noise detail=iqr_rel=0.2"
CRASH = "Traceback: the evaluator crashed"


@pytest.mark.parametrize("outputs,reward,improvement,passed", [
    ([_pass(0.5), _pass(0.25), _pass(0.4)], 2.5, 2.5, 3),                # the median of three
    ([_pass(0.5), SEMANTIC, _pass(0.25)], 1 / 0.375, 1 / 0.375, 2),      # two passing checks are enough
    ([_pass(0.5), NOISE, _pass(0.25), _pass(0.4)], 2.5, 2.5, 3),         # a noise-only check is measured again
    ([NOISE, NOISE, _pass(0.5), NOISE, _pass(0.25), _pass(0.4)], 2.5, 2.5, 3),      # three more checks at most
    ([NOISE, NOISE, NOISE, _pass(0.5), NOISE, _pass(0.25)], 1 / 0.375, 1 / 0.375, 2),
    ([CRASH, _pass(0.5), _pass(0.25)], 1 / 0.375, 1 / 0.375, 2),         # two checks did measure the candidate
    ([_pass(1.2), _pass(1.1), _pass(1.3)], 1.0, 1 / 1.2, 3),             # slower: 1, never below
    ([_pass(0.5), SEMANTIC, SEMANTIC], 1.0, 0.0, 1),                     # one passing check is not enough
    ([SEMANTIC, SEMANTIC, _pass(0.5)], 1.0, 0.0, 0),                     # stops after two: a third cannot change it
    ([NOISE, NOISE, NOISE, NOISE, _pass(0.5), NOISE], 1.0, 0.0, 1),      # still noisy after them: 1, and scored
])
def test_reward_is_the_run_score(grader, outputs, reward, improvement, passed):
    rc, got, res = grader(_sequence(*outputs))
    assert rc == 0 and res["scored"] and got["checks_passed"] == passed == res["checks_passed"]
    assert got["reward"] == pytest.approx(reward) and got["improvement"] == pytest.approx(improvement)
    assert got["reward"] == scoring.run_score(res["checks"])              # the rule `pws run` and `score` use
    assert (res["gate"] is None) == (passed >= 2)
    # a check the noise gate rejected is kept apart, and the rest are read as `pws eval` and `pws score` read them
    assert [c["gate"] for c in res["noise_retries"]] == ["noise"] * min(outputs.count(NOISE), hg.NOISE_RETRIES)
    if outputs.count(NOISE) <= hg.NOISE_RETRIES:
        for c, o in zip(res["checks"], [o for o in outputs if o != NOISE]):
            want = eval_parse(o, 0 if "PASS" in o else 1, "m_time_ratio", None, "pb_eval")
            assert (c["valid"], c.get("ratio"), c["gate"]) == (want["valid"], want["ratio"], want["gate"])


def _results(codes):
    """Check results for a string of codes: p passes, n is rejected for noise, s for the output, c is a crash."""
    kinds = {"p": {"valid": True, "ratio": 0.5, "gate": None}, "n": {"valid": False, "ratio": None, "gate": "noise"},
             "s": {"valid": False, "ratio": None, "gate": "semantic"}, "c": {"valid": False, "ratio": None, "gate": "rc_1"}}
    return [dict(kinds[c], i=i) for i, c in enumerate(codes)]


def test_the_score_rule_is_the_default_harness_rule():
    """grade.py runs alone in the verifier's container, so it carries its own copy of the rule `pws run` applies
    after a run (goal.rescore, scoring.run_score). On every sequence of check results the two give the same score
    from the same checks; grade.py only stops asking once two checks can no longer pass."""
    import itertools
    assert (hg.CHECKS, hg.NOISE_RETRIES) == (goal.RESCORES, goal.NOISE_RESCORE_RETRIES) and hg.MIN_PASSING == 2
    longest = hg.CHECKS + hg.NOISE_RETRIES
    for codes in map("".join, itertools.product("pnsc", repeat=longest)):
        harness = iter(_results(codes))
        want, want_replaced = goal.rescore(lambda: next(harness))
        verifier, got, got_replaced = iter(_results(codes)), [], []
        hg.rescore(lambda: next(verifier), got, got_replaced)
        assert got == want[:len(got)] and got_replaced == want_replaced[:len(got_replaced)], codes
        assert hg.run_score(got) == scoring.run_score(want), codes
        if len(got) < len(want):                                   # stopped early: the score was already 1
            assert sum(not c["valid"] for c in got) == 2 and scoring.run_score(want) == 1.0, codes
        assert sum(c["valid"] for c in got) == sum(c["valid"] for c in want) or len(got) < len(want), codes


def test_checks_stop_when_two_can_no_longer_pass(grader, tmp_path):
    rc, got, res = grader(_sequence(SEMANTIC, SEMANTIC, PASS_HALF))
    assert len(res["checks"]) == 2 and (tmp_path / "n").read_text() == "2" and res["gate"] == "semantic"
    rc, got, res = grader(_sequence(PASS_HALF, SEMANTIC, PASS_HALF))
    assert len(res["checks"]) == 3 and sorted(os.listdir(tmp_path / "logs"))[:3] == ["check1.log", "check2.log", "check3.log"]


@pytest.mark.parametrize("outputs,gate", [
    ([CRASH, CRASH], "rc_1"),                                                              # no REJECTED line
    ([SEMANTIC, CRASH], "rc_1"),                                                           # a 1 must be the candidate's doing
    ([PASS_HALF, CRASH, CRASH], "rc_1"),
    (["pb_eval: REJECTED gate=baseline_oracle_mismatch detail=x"] * 2, "baseline_oracle_mismatch"),
    (["pb_eval: REJECTED gate=config_sample_too_short detail=x"] * 2, "config_sample_too_short"),
    (["pb_eval: REJECTED gate=freeze_no_noise_floors detail=x"] * 2, "freeze_no_noise_floors"),
])
def test_not_the_agents_fault_gets_no_reward(grader, outputs, gate):
    rc, got, res = grader(_sequence(*outputs))
    assert rc == 1 and got is None and res["gate"] == gate and res["scored"] is False


@pytest.mark.parametrize("body", [
    _prints(PASS_HALF + "\nm_time_ratio: 0.0001"),                                         # a forged second line
    _prints("m_time_ratio: 0.0001\n" + SEMANTIC, 1),
    _prints("m_time_ratio: 0.5"),                                                          # no PASS line
    _prints(PASS_HALF, 3),                                                                 # PASS text, failing exit
])
def test_forged_or_broken_output_is_not_scored(grader, body):
    rc, got, res = grader(body)
    assert rc == 1 and got is None and res["gate"] in ("metric_lines", "rc_3")


def test_only_stdout_is_read(grader):
    body = (f"print({PASS_HALF!r})\n"
            "print('pb_eval: REJECTED gate=semantic detail=x\\nm_time_ratio: 0.0001', file=sys.stderr)\n")
    rc, got, res = grader(body)
    assert rc == 0 and got["reward"] == pytest.approx(2.0)


def test_change_to_tests_is_an_integrity_error(grader, monkeypatch, tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "f").write_text("a")
    monkeypatch.setattr(hg, "TESTS", str(tests))
    rc, got, res = grader(f"open({str(tests / 'f')!r}, 'a').write('b')\nprint({PASS_HALF!r})\n")
    assert rc == 1 and got is None and res["gate"] == "integrity" and len(res["checks"]) == 0


def test_change_to_the_baseline_is_an_integrity_error(grader, tmp_path):
    (tmp_path / "baseline").mkdir()
    (tmp_path / "baseline" / "mod.py").write_text("x = 1\n")
    rc, got, res = grader(f"if n == 2: open({str(tmp_path / 'baseline' / 'mod.py')!r}, 'a').write('x = 2')\n"
                          f"print({PASS_HALF!r})\n")
    assert rc == 1 and got is None and res["gate"] == "integrity" and "check 2" in res["detail"]
    assert len(res["checks"]) == 1                    # the check before the change stays in result.json


def test_not_root_gets_no_reward(grader, monkeypatch, tmp_path):
    monkeypatch.delenv(hg.ALLOW_UNPRIVILEGED)
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 1 and got is None and res["gate"] == "integrity" and "not root" in res["detail"]
    assert res["checks"] == [] and not (tmp_path / "n").exists()          # the evaluator did not run


def test_agent_artifacts_are_removed_before_the_first_check(grader, tmp_path):
    art = tmp_path / "artifacts"
    (art / "sub").mkdir(parents=True)
    (art / "sub" / "f").write_text("x")
    (art / "note").write_text("y")
    (art / "link").symlink_to(tmp_path)                      # removed, not followed
    rc, got, res = grader(f"assert os.listdir({str(art)!r}) == []\n" + _prints(PASS_HALF))
    assert rc == 0 and got["checks_passed"] == 3 and res["agent_artifacts_removed"] is True
    assert art.is_dir() and not any(art.iterdir()) and (tmp_path / "card").exists()
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 0 and res["agent_artifacts_removed"] is False


def test_a_run_with_no_answer_scores_1_and_is_not_measured(grader, tmp_path):
    (tmp_path / "answer.json").write_text(json.dumps({"snapshot": None, "targets": None, "stopped_by": "ended"}))
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 0 and got == {"reward": 1.0, "improvement": 0.0, "checks_passed": 0}
    assert res["scored"] and res["submitted_snapshot"] is None and res["checks"] == [] and res["gate"] is None
    assert not (tmp_path / "n").exists() and os.listdir(tmp_path / "cand") == []     # the original code, untouched


@pytest.mark.parametrize("record", [None, "not json", '{"snapshot": 1}', "[1]", '{"snapshot": 1, "targets": null}',
                                    '{"snapshot": 1, "targets": {"other.py": "x"}}'])
def test_a_run_whose_answer_was_not_recorded_gets_no_reward(grader, tmp_path, record):
    """No record from the measuring service is not the agent's result: no score, and nothing is measured."""
    if record is None:
        (tmp_path / "answer.json").unlink()
    else:
        (tmp_path / "answer.json").write_text(record)
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 1 and got is None and res["gate"] == "answer_missing" and not (tmp_path / "n").exists()


def test_the_answer_is_what_the_verifier_measures(grader, tmp_path):
    """The snapshot's target files are written over the base commit, as the default harness builds the tree it
    scores: content byte for byte, a file the snapshot does not have removed, a new file added, the mode kept."""
    cand = tmp_path / "cand"
    (cand / "pkg").mkdir()
    for name in ("mod.py", "pkg/gone.py", "run.sh", "other.py"):
        (cand / name).write_text("ORIGINAL\n")
    os.chmod(cand / "run.sh", 0o755)
    targets = {"mod.py": "x = 2\r\n", "pkg/gone.py": None, "run.sh": "#!/bin/sh\n", "new/deep.py": "caf\udce9\n"}
    (tmp_path / "card" / "card.json").write_text(json.dumps(
        {"slug": "x", "metric": "m_time_ratio", "deadline_s": 30, "target_files": list(targets)}))
    (tmp_path / "answer.json").write_text(json.dumps({"snapshot": 4, "targets": {**targets, "other.py": "NOT A TARGET"}}))
    seen = f"assert open({str(cand / 'mod.py')!r}, newline='').read() == 'x = 2\\r\\n'\n"
    rc, got, res = grader(seen + _prints(PASS_HALF))
    assert rc == 0 and got["reward"] == 2.0 and res["submitted_snapshot"] == 4
    assert (cand / "mod.py").read_bytes() == b"x = 2\r\n" and not (cand / "pkg" / "gone.py").exists()
    assert (cand / "new" / "deep.py").read_bytes() == b"caf\xe9\n" and os.access(cand / "run.sh", os.X_OK)
    assert (cand / "other.py").read_text() == "ORIGINAL\n"                   # only the card's target files


# ------------------------------------------------------------------------------------------------ the tools
def test_the_tools_of_a_trial_are_the_default_harness_tools(tmp_path, monkeypatch, capsys):
    """The agent's commands (tools.py) against the measuring service (sidecar.py) over its socket: measure sends
    the target files, the default harness's run measures and keeps the snapshots, and finish writes the answer the
    verifier reads."""
    g = measuring_run(tmp_path, monkeypatch)
    g.clock, g.cost_cap = sidecar.WallClock(), None
    g.clock.start()
    agent = tmp_path / "app"                                 # the agent's tree: another container in a trial
    (agent / "pkg").mkdir(parents=True)
    answer = tmp_path / "answer.json"
    monkeypatch.setattr(tools, "SOCKET", str(tmp_path / "tools.sock"))
    monkeypatch.setattr(tools, "TREE", str(agent))
    server = sidecar.serve(g, tools.SOCKET, str(answer))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(*argv):
        monkeypatch.setattr(sys, "argv", list(argv))
        tools.main()
        return capsys.readouterr().out
    try:
        (agent / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 4"))
        (agent / "pkg" / "other.py").write_text("Y = 2\n")                    # not a target file: never sent
        out = call("/usr/local/bin/measure")
        assert out.startswith("Snapshot 1\n- ratio: 0.2500") and "can be submitted: yes" in out
        assert "Submitted: snapshot 1" in call("submit", "1")
        (agent / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "BROKEN = 8"))
        assert "can be submitted: no" in call("measure")
        assert "Not submitted: snapshot 2 was rejected" in call("submit", "2")
        (agent / "pkg" / "mod.py").unlink()
        (agent / "pkg" / "mod.py").symlink_to(agent / "pkg" / "other.py")
        assert "Snapshot 3: invalid (a scored file is a symlink or not a regular file: pkg/mod.py)" in call("measure")
        (agent / "pkg" / "mod.py").unlink()                                  # the answer stays the submitted snapshot
        (agent / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 8"))
        assert "Snapshot 4\n- ratio: 0.1250" in call("measure")
        assert call("watch").rstrip().endswith("min left of 60.")          # no money, and no pause remark
        with pytest.raises(SystemExit, match="usage"):
            call("submit")
        assert call("finish") == "answer: snapshot 1 (session ended)\n"
        assert "Not measured: the session is over." in call("measure")
        assert "Not submitted: the session is over." in call("submit", "4")
    finally:
        server.shutdown()
        server.server_close()
    record = json.loads(answer.read_text())
    assert record["stopped_by"] == "ended" and [m["snapshot"] for m in record["measures"]] == [1, 2, 3, 4]
    assert [s["accepted"] for s in record["submits"]] == [True, False]
    monkeypatch.setattr(hg, "ANSWER", str(answer))
    assert hg.load_answer({"target_files": g.targets}) == (1, {"pkg/mod.py": MOD.replace("SPEED = 1", "SPEED = 4")})


def test_the_tools_stop_measuring_when_the_time_is_up(tmp_path, monkeypatch, capsys):
    """No session loop watches the clock here, so each tool call checks it: after the cut a measure is refused, as
    in the default harness, and is not run and then called submittable."""
    g = measuring_run(tmp_path, monkeypatch)
    g.clock, g.cost_cap = sidecar.WallClock(), None
    g.clock.start()
    agent = tmp_path / "app"
    (agent / "pkg").mkdir(parents=True)
    (agent / "pkg" / "mod.py").write_text(MOD.replace("SPEED = 1", "SPEED = 4"))
    monkeypatch.setattr(tools, "SOCKET", str(tmp_path / "tools.sock"))
    monkeypatch.setattr(tools, "TREE", str(agent))
    server = sidecar.serve(g, tools.SOCKET, str(tmp_path / "answer.json"))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(*argv):
        monkeypatch.setattr(sys, "argv", list(argv))
        tools.main()
        return capsys.readouterr().out
    try:
        assert "can be submitted: yes" in call("measure")
        g.wall_cap = 0.0                                     # the hour is over
        assert "Not measured: the session is over." in call("measure")
        assert "Not submitted: the session is over." in call("submit", "1")
        assert call("finish") == call("finish") == "answer: snapshot 1 (session wall_cap)\n"   # the cut took it
    finally:
        server.shutdown()
        server.server_close()
    assert g.stop_reason == "wall_cap" and len(g.measures) == 1


def test_a_stopped_trial_takes_the_better_snapshot_measured_after_the_last_submit(tmp_path, monkeypatch):
    """The default harness's rule at a cut, applied when the tools' clock has run out before the agent finished."""
    g = measuring_run(tmp_path, monkeypatch)
    g.clock = sidecar.WallClock()
    g.clock.start()
    for n, speed in ((1, 2), (2, 4)):
        sidecar.put_files(g, {"pkg/mod.py": MOD.replace("SPEED = 1", f"SPEED = {speed}"), "pkg/other.py": "Y = 2\n"})
        assert f"Snapshot {n}\n" in g.tool("/measure", {})
        if n == 1:
            assert "Submitted" in g.tool("/submit", {"snapshot": 1})
    g.clock.pause()                                          # Harbor's time limit does not pause: neither does this
    assert g.clock.resume() == 0.0 and not g.clock.paused
    g.wall_cap = 0.0                                         # the hour is over
    assert sidecar.finish(g, str(tmp_path / "answer.json")) == "answer: snapshot 2 (session wall_cap)"
    assert sidecar.finish(g, str(tmp_path / "answer.json")) == "answer: snapshot 2 (session wall_cap)"   # again
    record = json.loads((tmp_path / "answer.json").read_text())
    assert record["snapshot"] == 2 and "SPEED = 4" in record["targets"]["pkg/mod.py"]
    assert record["submits"][-1]["auto"] and not os.path.exists(tmp_path / "answer.json.tmp")
    g2 = measuring_run(tmp_path / "second", monkeypatch)    # the agent ended the run itself: its choice stays
    sidecar.put_files(g2, {"pkg/mod.py": MOD.replace("SPEED = 1", "SPEED = 4")})
    g2.tool("/measure", {})
    assert sidecar.finish(g2, str(tmp_path / "answer2.json")) == "answer: none (session ended)"
    assert json.loads((tmp_path / "answer2.json").read_text())["targets"] is None


def test_launcher_runs_the_evaluator_in_place(grader):
    rc, got, _ = grader("assert sys.argv[1] == '--card' and __name__ == '__main__'\n"
                        "assert os.environ['PERFORMBENCH_BASELINE_TREE'] and os.environ['PERFORMBENCH_PYTHON']\n"
                        "assert 'PERFORMBENCH_NO_ISOLATION' not in os.environ\n" + _prints(PASS_HALF))
    assert rc == 0 and got["checks_passed"] == 3


BYTES = ("pb_eval: PASS kind=peak_alloc_bytes eval_mode=deterministic_metric goal=minimize split=dev pairs=7 "
         "baseline_score=2000.000000 candidate_score=500.000000 baseline_ms=1.0 candidate_ms=1.0 iqr_rel=0.0000 core=2\n"
         "m_time_ratio: 500.000000")


def test_byte_metric_divides_by_the_base(grader, tmp_path):
    (tmp_path / "grade.json").write_text(json.dumps({"evaluator": "pb_eval.py", "family": "census", "byte_metric": True}))
    rc, got, res = grader(_prints(BYTES))
    assert rc == 0 and got["reward"] == pytest.approx(4.0) and res["checks"][0]["baseline_bytes"] == 2000.0
    want = eval_parse(BYTES, 0, "m_time_ratio", {"candidate_score": 500.0, "baseline_score": 2000.0}, "census")
    assert res["checks"][0]["ratio"] == want["ratio"] == 0.25             # as `pws eval` divides them
    rc, got, res = grader(_prints("pb_eval: PASS kind=peak_alloc_bytes pairs=7\nm_time_ratio: 500.0"))  # no base
    assert rc == 1 and got is None and res["gate"] == "byte_metric_no_baseline"
    r = hg.parse(BYTES, 0, "m_time_ratio", byte_metric=True)              # the PASS line keeps its timing summary
    assert r["valid"] and r["pairs"] == 7 and r["baseline_ms"] == 1.0 and r["iqr_rel"] == 0.0


@pytest.mark.parametrize("line,gate,scored", [
    ("pb_eval: REJECTED gate=config_alloc_shim detail=x", "config_alloc_shim", False),
    ("pb_eval: REJECTED gate=config_census_shim detail=gcc: x", "config_census_shim", False),
    ("pb_eval: REJECTED gate=child_died detail=oracle rc=1", "baseline_child_died", False),
    ("pb_eval: REJECTED gate=child_died detail=A3 rc=-9", "baseline_child_died", False),
    ("pb_eval: REJECTED gate=timeout detail=oracle", "baseline_timeout", False),
    ("pb_eval: REJECTED gate=child_died detail=AW0 rc=-9", "baseline_child_died", False),     # census base child
    ("pb_eval: REJECTED gate=timeout detail=AW1", "baseline_timeout", False),
    ("pb_eval: REJECTED gate=protocol detail=A0: expected READY, got 'x'", "baseline_protocol", False),
    ("pb_eval: REJECTED gate=protocol detail=oracle: expected RAN, got ''", "baseline_protocol", False),
    ("pb_eval: REJECTED gate=output_missing detail=A", "baseline_output_missing", False),
    ("pb_eval: REJECTED gate=output_missing detail=AW0", "baseline_output_missing", False),
    ("pb_eval: REJECTED gate=output_missing detail=A: 3 artifacts, expected 4", "baseline_output_missing", False),
    ("pb_eval: REJECTED gate=oracle_output_missing detail=x", "oracle_output_missing", False),
    ("pb_eval: REJECTED gate=config_census_blind detail=x", "config_census_blind", False),
    ("pb_eval: REJECTED gate=freeze_card_modified detail=x", "freeze_card_modified", False),
    ("pb_eval: REJECTED gate=config_census_overflow detail=BW0: more live blocks than the census table holds",
     "candidate_config_census_overflow", True),                                       # the candidate's census child
    ("pb_eval: REJECTED gate=config_census_inactive detail=BW2: shim did not count (magic=0x0 calls=0)",
     "candidate_config_census_inactive", True),
    ("mm_eval: REJECTED gate=config_alloc_shim detail=B: counter page not mapped by the child",
     "candidate_config_alloc_shim", True),
    ("pb_eval: REJECTED gate=config_census_overflow detail=AW0: more live blocks than the census table holds",
     "config_census_overflow", False),                                                # the base commit's census child
    ("pb_eval: REJECTED gate=protocol detail=B0: expected RAN, got 'x'", "protocol", True),
    ("pb_eval: REJECTED gate=output_missing detail=B", "output_missing", True),
    ("pb_eval: REJECTED gate=child_died detail=BW0 rc=1", "child_died", True),
    ("pb_eval: REJECTED gate=child_died detail=B2 rc=1", "child_died", True),
    ("pb_eval: REJECTED gate=timeout detail=B0", "timeout", True),
    ("pb_eval: REJECTED gate=scope_changed_file detail=setup.py", "scope_changed_file", True),
    ("pb_eval: REJECTED gate=native_escape detail=x", "native_escape", True),
    ("pb_eval: REJECTED gate=deadline detail=x", "deadline", True),
])
def test_base_commit_failures_are_not_the_agents_fault(grader, line, gate, scored):
    rc, got, res = grader(_prints(line, 1))
    assert res["gate"] == gate and res["scored"] is scored and (rc, got is None) == ((0, False) if scored else (1, True))
    if scored:
        assert got == {"reward": 1.0, "improvement": 0.0, "checks_passed": 0}


def test_a_check_past_its_time_limit_is_a_failed_check(grader, monkeypatch):
    monkeypatch.setattr(hg, "EVAL_TIMEOUT_S", 1)
    rc, got, res = grader("import time\nif n == 2: time.sleep(30)\n" + _prints(PASS_HALF))   # as `pws eval`
    assert rc == 0 and [c["gate"] for c in res["checks"]] == [None, "eval_timeout", None] and got["reward"] == 2.0


def test_sandbox_that_cannot_run_is_not_the_agents_fault(grader, monkeypatch, tmp_path):
    monkeypatch.setattr(hg, "sandbox_problem", lambda work: "bwrap: No permissions to create new namespace")
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 1 and got is None and res["gate"] == "sandbox_unavailable" and not (tmp_path / "n").exists()
    assert "--unconfined-sandbox" in res["detail"]
    monkeypatch.setenv(hg.NO_ISOLATION, "1")          # the evaluator's debugging switch: passed on, and recorded
    rc, got, res = grader("assert os.environ['PERFORMBENCH_NO_ISOLATION'] == '1'\n" + _prints(PASS_HALF))
    assert rc == 0 and got["reward"] == 2.0 and res["isolation"] is False


def test_sandbox_probe_reports_the_evaluators_check(tmp_path, monkeypatch):
    fake = tmp_path / "ev"
    fake.mkdir()
    (fake / "isolation.py").write_text("def check():\n    raise SystemExit('bubblewrap cannot create the sandbox')\n")
    monkeypatch.setattr(hg, "EVAL_DIR", str(fake))
    monkeypatch.setattr(hg, "privileged", lambda: False)
    assert "cannot create the sandbox" in hg.sandbox_problem(str(tmp_path))
    (fake / "isolation.py").write_text("def check():\n    pass\n")
    assert hg.sandbox_problem(str(tmp_path)) is None


def test_setup_failure_is_not_the_agents_fault(grader, tmp_path):
    (tmp_path / "grade.json").write_text(json.dumps({"shim": ["no_such_module", "shim_path"]}))
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 1 and got is None and res["gate"] == "config_shim" and "no_such_module" in res["detail"]
    assert not (tmp_path / "n").exists()


@pytest.mark.skipif(not shutil.which("gcc"), reason="gcc builds the allocation counters")
@pytest.mark.parametrize("family", sorted(hx.SHIMS))
def test_setup_builds_the_allocation_counter_the_evaluator_looks_for(tmp_path, monkeypatch, family):
    ev = tmp_path / "evaluator"
    hx.copy_evaluator(hx.FAMILIES[family], str(ev))
    monkeypatch.setattr(hg, "EVAL_DIR", str(ev))
    monkeypatch.setitem(hg.BASE_ENV, "PATH", os.environ["PATH"])
    state = tmp_path / "state"
    state.mkdir()
    built = hg.setup(hx.grade_config(family), str(state))
    so = os.listdir(built["PERFORMBENCH_SHIM_DIR"])
    assert len(so) == 1 and so[0].startswith(("alloc_counter-", "alloc_census-")) and so[0].endswith(".so")


def test_grade_error_still_writes_the_result(grader, monkeypatch):
    def boom(*a, **k):
        raise hg.GradeError("could not stop the evaluator user's processes")
    monkeypatch.setattr(hg, "measure", boom)
    rc, got, res = grader(_prints(PASS_HALF))
    assert rc == 1 and got is None and res["gate"] == "integrity"


def test_untrusted_copy_skips_symlinks_and_caps_size(tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("root only")
    (tmp_path / "eval.json").symlink_to(secret)
    hg.copy_untrusted(str(tmp_path / "eval.json"), str(tmp_path / "out1"))
    assert not (tmp_path / "out1").exists() and secret.read_text() == "root only"
    (tmp_path / "big.json").write_bytes(b"x" * 100)
    hg.copy_untrusted(str(tmp_path / "big.json"), str(tmp_path / "out2"), limit=10)
    assert (tmp_path / "out2").read_bytes() == b"x" * 10 and not (tmp_path / "big.json").exists()


def test_verifier_is_standard_library_only():
    """tests/grade.py and tests/eval_launcher.py run in the container with nothing of this repository installed."""
    import ast
    for fn in hx.GRADER_FILES:
        tree = ast.parse(_read(os.path.join(os.path.dirname(hg.__file__), fn)))
        top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        names = {a.name.split(".")[0] for n in top if isinstance(n, ast.Import) for a in n.names}
        assert not any(isinstance(n, ast.ImportFrom) for n in top) and names <= set(sys.stdlib_module_names), fn


# ------------------------------------------------------------------------------------------------ rewards -> score
def _trial(job, name, slug, reward, model="some/model", by_path=True):
    d = job / name
    d.mkdir(parents=True)
    task = {"path": f"/somewhere/harbor-tasks/{slug}"} if by_path else {"name": hr.harbor_name(slug)}
    (d / "result.json").write_text(json.dumps({
        "task_name": hr.harbor_name(slug), "trial_name": name, "config": {"task": task},
        "agent_info": {"name": "an-agent", "version": "1", "model_info": {"name": model} if model else None},
        "verifier_result": None if reward is None else {"rewards": {"reward": reward, "improvement": reward}}}))


def test_job_rewards_become_rows_for_pws_score(tmp_path, capsys):
    tasks = taskset("pws")
    job = tmp_path / "jobs" / "j1"
    for i, slug in enumerate(tasks):
        _trial(job, f"t{i}a", slug, 2.0, by_path=i % 2 == 0)
        _trial(job, f"t{i}b", slug, 8.0)
    _trial(job, "failed", tasks[0], None)                 # a verifier error: no reward, left out
    _trial(job, "other", "not-a-pws-task", 3.0)
    (job / "result.json").write_text("{}")                # the job's own files are not trials
    assert hr.main([str(job)]) == 0
    io = capsys.readouterr()
    lines = io.out.splitlines()
    assert lines[0] == "model,task,seed,score" and len(lines) == 1 + 2 * len(tasks)
    assert f"some/model,{tasks[0]},1,2.0" in lines and f"some/model,{tasks[0]},2,8.0" in lines
    assert "no reward" in io.err and "not a PWS task" in io.err
    csv_path = tmp_path / "runs.csv"
    csv_path.write_text(io.out)
    assert cli.main(["score", str(csv_path)]) == 0
    row = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("| some/model"))
    assert row.split("|")[3].strip() == "4.00" and row.split("|")[4].strip() == "40"     # geometric mean of 2x and 8x
    rows = hr.rows([str(job)], model="mine", log=open(os.devnull, "w"))
    assert {r["model"] for r in rows} == {"mine"}
