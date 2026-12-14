"""Exercise independent acceptance and map generation without executing plan text."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import validate_change
import verification_map


def save(name: str, value: dict) -> None:
    Path(name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def load(name: str) -> dict:
    return json.loads(Path(name).read_text(encoding="utf-8"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "demo"
    root.mkdir()
    monkeypatch.chdir(root)
    subprocess.run(["git", "init", "-q"], check=True, capture_output=True)
    Path("规则.md").write_text("# Confirmed", encoding="utf-8")
    Path("cli.py").write_text("print('demo')", encoding="utf-8")
    subprocess.run(["git", "add", "."], check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=test", "-c", "user.email=test@example.com",
         "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"],
        check=True, capture_output=True,
    )
    plan = {
        "feature": "公开查询", "basis": "规则.md", "setup": "离线，只读。",
        "actor": "acceptor", "implementer": "owner",
        "cases": [
            {"id": "ok", "kind": "positive", "action": "echo oops > sentinel", "expect": "返回列表"},
            {"id": "bad", "kind": "negative", "action": "冲突参数", "expect": "拒绝冲突"},
        ],
    }
    save("../plan.json", plan)
    return plan


FREEZE = ["freeze", "../plan.json", "../lock.json"]
START = ["start", "../lock.json", "../run.json", "--source", "cli.py"]
JUDGE = ["judge", "../lock.json", "../run.json", "../obs.json", "../report.json",
         "--map", "../verification.md"]


@pytest.fixture
def observation(project):
    assert verification_map.main(FREEZE) == 0
    assert verification_map.main(START) == 0
    run = load("../run.json")
    obs = {key: run[key] for key in ("plan_id", "subject_id", "run_id")}
    obs.update(actor="acceptor", results=[])
    for case in project["cases"]:
        name = case["id"] + ".txt"
        Path("..", name).write_text("raw data: " + name, encoding="utf-8")
        obs["results"].append({
            "id": case["id"], "actual": case["expect"], "verdict": "PASS", "evidence": name,
        })
    save("../obs.json", obs)
    return obs


def test_cli_renders_bound_map_only_once(observation):
    result = subprocess.run(
        [sys.executable, verification_map.__file__, *JUDGE], encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
        timeout=30, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "PASS"
    assert not Path("sentinel").exists()
    report = load("../report.json")
    assert report["run_id"] == observation["run_id"]
    assert report["results"][0]["evidence_digest"] == (
        "sha256:" + hashlib.sha256(Path("../ok.txt").read_bytes()).hexdigest()
    )
    path = Path("../verification.md")
    fields = validate_change._frontmatter_fields(path)
    assert fields["source_ref"] == report["source_ref"]
    assert set(fields["source_paths"].split()) == {"规则.md", "cli.py"}
    data = path.read_text(encoding="utf-8")
    assert "正例" in data and "反例" in data and "raw data" not in data
    assert verification_map.main(JUDGE) == 2
    assert path.read_text(encoding="utf-8") == data


def test_map_requires_report_and_separate_raw_evidence(observation):
    judge = JUDGE.copy()
    judge[4] = "../absent/report.json"
    assert verification_map.main(judge) == 2
    assert not Path("../verification.md").exists()
    for filename in ("lock.json", "run.json", "obs.json", "bad.txt"):
        observation["results"][0]["evidence"] = filename
        save("../obs.json", observation)
        assert verification_map.main(JUDGE) == 2
    assert not Path("../verification.md").exists()


def test_plan_must_be_independent_with_counterexample(project):
    save("../plan.json", dict(project, implementer="Acceptor"))
    assert verification_map.main(FREEZE) == 2
    save("../plan.json", dict(project, cases=project["cases"][:1]))
    assert verification_map.main(FREEZE) == 2
    assert not Path("../lock.json").exists()


def test_no_stale_or_partial_results_can_pass(observation):
    row = observation["results"][0]
    for key in ("run_id", "subject_id", "plan_id", "actor"):
        save("../obs.json", {**observation, key: "stale"})
        assert verification_map.main(JUDGE) == 2
    for rows in ([row], [row, row], [], [dict(row, evidence="../ok.txt"), observation["results"][1]]):
        save("../obs.json", dict(observation, results=rows))
        assert verification_map.main(JUDGE) == 2
    save("../obs.json", observation)
    Path("../ok.txt").write_text("", encoding="utf-8")
    assert verification_map.main(JUDGE) == 2
    assert not Path("../verification.md").exists()


@pytest.mark.parametrize("verdict,code", [("FAIL", 1), ("BLOCKED", 2)])
def test_failure_preserves_report_not_map(observation, verdict, code):
    observation["results"][1]["verdict"] = verdict
    save("../obs.json", observation)
    assert verification_map.main(JUDGE) == code
    assert load("../report.json")["verdict"] == verdict
    assert not Path("../verification.md").exists()


def test_plan_basis_or_subject_change_invalidates_run(observation):
    frozen = load("../lock.json")
    save("../lock.json", dict(frozen, plan=dict(frozen["plan"], feature="changed")))
    assert verification_map.main(JUDGE) == 2
    save("../lock.json", frozen)
    Path("cli.py").write_text("print('changed')", encoding="utf-8")
    assert verification_map.main(JUDGE) == 2
    assert verification_map.main(["start", "../lock.json", "../next.json", "--source", "cli.py"]) == 0
    run = load("../next.json")
    save("../run.json", run)
    save("../obs.json", dict(observation, run_id=run["run_id"], subject_id=run["subject_id"]))
    assert verification_map.main(JUDGE) == 2  # Cannot publish an uncommitted source.
    Path("规则.md").write_text("changed", encoding="utf-8")
    assert verification_map.main(["start", "../lock.json", "../updated.json", "--source", "cli.py"]) == 2
    assert not Path("../verification.md").exists()
