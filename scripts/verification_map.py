"""Freeze a black-box plan, bind a run and turn observed evidence into a map.

The trusted operator drives the application. This tool never executes actions
from the plan, evidence, or Markdown. Identities and verdicts are attestations,
not proof of independent contexts or of business correctness.
"""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote
import uuid

import native_subject
from runtime_schema import canonical_json_bytes
import vcs


class Blocked(Exception):
    """An incomplete or inconsistent record cannot establish acceptance."""


def _require(ok: object, reason: str) -> None:
    if not ok:
        raise Blocked(reason)


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _read(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(value, dict), "expected JSON object")
    return value


def _text(record: dict, field: str) -> str:
    value = record.get(field)
    _require(isinstance(value, str) and value.strip() and value.isprintable(),
             f"expected non-empty single line: {field}")
    return value.strip()


def _source(name: str) -> Path:
    path = Path(name)
    _require(re.fullmatch(r"[\w./ -]+", name) and name == path.as_posix()
             and not path.anchor and ".." not in path.parts
             and path.resolve() == Path.cwd() / path and path.is_file(),
             "expected project-relative regular file")
    return path


def _freeze(plan: dict) -> dict:
    _text(plan, "feature")
    _text(plan, "setup")
    _require(_text(plan, "actor").casefold() != _text(plan, "implementer").casefold(),
             "implementer cannot accept own work")
    basis = _source(_text(plan, "basis").partition("#")[0])
    _require(basis.stat().st_size, "empty acceptance basis")
    cases = plan.get("cases")
    _require(isinstance(cases, list), "expected cases")
    names, kinds = set(), set()
    for case in cases:
        _require(isinstance(case, dict), "invalid case")
        name = _text(case, "id")
        _require(name not in names, "duplicate case id")
        names.add(name)
        kinds.add(_text(case, "kind"))
        _text(case, "action")
        _text(case, "expect")
    _require(kinds == {"positive", "negative"}, "positive and negative controls required")
    frozen = {"plan": plan, "basis_digest": _digest(basis.read_bytes())}
    return {**frozen, "plan_id": _digest(canonical_json_bytes(frozen))}


def _binding(lock: dict, sources: list[str], nonce: str) -> dict:
    plan = lock.get("plan")
    _require(isinstance(plan, dict) and lock == _freeze(plan), "plan or basis changed")
    _require(isinstance(sources, list) and sources and all(isinstance(s, str) for s in sources),
             "source files required")
    basis = _text(plan, "basis").partition("#")[0]
    paths = sorted({_source(p).as_posix() for p in [basis, *sources]})
    _require(len(paths) > 1, "supply the actual entry point as a source")
    root = Path.cwd()
    facts = vcs.inspect_workspace(root)
    _require(root.resolve() == Path(facts["root"]).resolve(), "run from project root")
    base = facts["base"]
    capture = native_subject.capture_subject(root, base, required_inputs=paths, facts=facts)
    _require(capture["complete"], "subject coverage incomplete")
    binding = {
        "plan_id": lock["plan_id"], "subject_id": capture["subject_id"],
        "source_ref": f"git:{base}" if facts["backend"] == "git" else base.replace("svn:r", "svn:"),
        "source_paths": paths, "nonce": nonce,
    }
    return {**binding, "run_id": _digest(canonical_json_bytes(binding))}


def _check_committed(run: dict) -> None:
    paths = run["source_paths"]
    if run["source_ref"].startswith("git:"):
        for args in (["ls-files", "--error-unmatch"], ["diff", "--quiet", "HEAD"]):
            result = subprocess.run(
                ["git", "--literal-pathspecs", *args, "--", *paths],
                capture_output=True, timeout=30,
            )
            _require(result.returncode == 0, "map requires committed sources")
    else:
        facts = vcs.inspect_workspace(Path.cwd())
        clean = {s["path"] for s in facts["statuses"]
                 if s["status"] == "normal" and s["property_status"] in {"normal", "none"}}
        _require(set(paths) <= clean, "map requires clean versioned SVN sources")


def _judge(lock_path: Path, run_path: Path, observations: Path) -> tuple[dict, dict]:
    lock, run = _read(lock_path), _read(run_path)
    used_paths = {file.resolve() for file in (lock_path, run_path, observations)}
    obs = _read(observations)
    for key in ("plan_id", "subject_id", "run_id"):
        _require(obs.get(key) == _text(run, key), f"{key} mismatch")
    current = _binding(lock, run.get("source_paths"), _text(run, "nonce"))
    _require(current == run, "run or subject changed")
    plan = lock["plan"]
    _require(_text(obs, "actor") == _text(plan, "actor"), "acceptor mismatch")
    rows = obs.get("results")
    _require(isinstance(rows, list), "missing observations")
    pending = {_text(case, "id") for case in plan["cases"]}
    verdicts = set()
    results = []
    for row in rows:
        _require(isinstance(row, dict), "invalid observation")
        name = _text(row, "id")
        _require(name in pending, "duplicate or unexpected observation")
        pending.remove(name)
        verdict = _text(row, "verdict")
        _require(verdict in {"PASS", "FAIL", "BLOCKED"}, "invalid verdict")
        verdicts.add(verdict)
        result = {"id": name, "verdict": verdict, "actual": _text(row, "actual")}
        if verdict != "BLOCKED":
            filename = _text(row, "evidence")
            evidence = observations.parent / filename
            _require(re.fullmatch(r"[\w.-]+", filename) and evidence.is_file()
                     and not evidence.is_symlink() and evidence.resolve() not in used_paths,
                     "expected a separate local evidence file per case")
            used_paths.add(evidence.resolve())
            data = evidence.read_bytes()
            _require(data.strip(), "empty evidence")
            result.update(evidence=filename, evidence_digest=_digest(data))
        results.append(result)
    _require(not pending, "missing observation")
    verdict = "BLOCKED" if "BLOCKED" in verdicts else "FAIL" if "FAIL" in verdicts else "PASS"
    report = {**run, "actor": plan["actor"], "implementer": plan["implementer"],
              "results": results, "verdict": verdict}
    return report, plan


def _render(plan: dict, run: dict) -> str:
    _check_committed(run)
    basis = _text(plan, "basis")
    _require(not basis.startswith("openspec/changes/") or basis.startswith("openspec/changes/archive/"),
             "link a stable basis before publishing")
    link = "../../../../../" + quote(basis, safe="/#")
    lines = [
        "---", f"source_ref: {run['source_ref']}", "source_paths:",
        *(f"    - {name}" for name in run["source_paths"]),
        f"generated_at: {date.today().isoformat()}", "---", "",
        f"# 验证地图：{plan['feature']}", "",
        f"[验收依据]({link})。前提与隔离：{plan['setup']}", "",
    ]
    for case in plan["cases"]:
        kind = "正例" if _text(case, "kind") == "positive" else "反例"
        lines.extend([f"## {kind}：{case['id']}", "",
                      f"- 操作：{case['action']}", f"- 观测：{case['expect']}", ""])
    lines.append("复跑时在本次验收报告中记录实际结果和证据位置。地图不证明当前版本通过。")
    return "\n".join(lines) + "\n"


def _write(path: Path, data: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(data)


def main(argv: list[str] | None = None) -> int:
    """Return 0 for success, 1 for a counterexample, 2 for blocked or invalid."""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze", help="freeze an independent plan")
    freeze.add_argument("plan", type=Path)
    freeze.add_argument("lock", type=Path)
    start = commands.add_parser("start", help="bind a run before driving the application")
    start.add_argument("lock", type=Path)
    start.add_argument("run", type=Path)
    start.add_argument("--source", action="append", required=True)
    judge = commands.add_parser("judge", help="check observations and generate a map on PASS")
    for name in ("lock", "run", "observations", "report"):
        judge.add_argument(name, type=Path)
    judge.add_argument("--map", type=Path)
    args = parser.parse_args(argv)
    markdown = None
    try:
        if args.command == "freeze":
            output, record = args.lock, _freeze(_read(args.plan))
        elif args.command == "start":
            output = args.run
            record = _binding(_read(args.lock), args.source, uuid.uuid4().hex)
        else:
            output = args.report
            record, plan = _judge(args.lock, args.run, args.observations)
            if args.map and record["verdict"] == "PASS":
                _require(not os.path.lexists(args.map) and args.map.resolve() != output.resolve()
                         and args.map.parent.is_dir(), "map must be a new file")
                markdown = _render(plan, record)
        _write(output, json.dumps(record, indent=4, ensure_ascii=False) + "\n")
        if markdown:
            _write(args.map, markdown)
        print(record.get("verdict") or record.get("run_id") or record["plan_id"])
        return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[record.get("verdict", "PASS")]
    except (Blocked, native_subject.SubjectError, vcs.VcsError) as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
    except FileExistsError:
        print("BLOCKED: choose unused output paths", file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError):
        print("BLOCKED: check files, encoding and VCS access", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
