"""Real repository coverage, content changes and fixed-base stability tests."""

import copy
import json
import os
from pathlib import Path

import pytest

from scripts import native_subject, vcs
from scripts.test_vcs import command, head, repository, svn_pair


def capture(root, base=None, **kwargs):
    return native_subject.capture_subject(root, base or head(root), **kwargs)


def write(root, name, text):
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


@pytest.fixture(params=["git", "svn"])
def local_workspace(request):
    if request.param == "svn":
        root, _, _ = request.getfixturevalue("svn_pair")
        return root, "svn:r1", {"backend": "svn"}
    root = request.getfixturevalue("repository")
    return root, head(root), {}


def test_local_directories_pruned_but_other_dot_inputs_survive(
    local_workspace, monkeypatch
):
    root, base, kwargs = local_workspace
    write(
        root,
        "verify.config.json",
        json.dumps(
            {
                "local_exclude_dirs": [
                    "local/cache/",
                    "local\\cache",
                    ".artifacts",
                ],
            }
        ),
    )
    for name in (
        ".codex/a.py",
        ".claude/a.py",
        "local/cache/a.py",
        ".artifacts/a.py",
    ):
        write(root, name, "local state")
    keep = write(root, ".github/workflow.yml", "project input")
    walked = []
    original = os.walk

    def walk(*args, **options):
        for directory, names, files in original(*args, **options):
            walked.append(Path(directory).relative_to(root).as_posix())
            yield directory, names, files

    monkeypatch.setattr(os, "walk", walk)
    before = capture(root, base, **kwargs)
    assert before["complete"], before["limitations"]
    assert before["coverage_policy"]["local_exclude_dirs"] == [
        ".artifacts",
        ".claude",
        ".codex",
        "local/cache",
    ]
    assert not {".codex", ".claude", "local/cache", ".artifacts"}.intersection(
        walked
    )
    for name in (
        ".codex/a.py",
        ".claude/a.py",
        "local/cache/a.py",
        ".artifacts/a.py",
    ):
        write(root, name, "changed state")
    assert capture(root, base, **kwargs)["subject_id"] == before["subject_id"]
    keep.write_text("changed input", encoding="utf-8")
    assert capture(root, base, **kwargs)["subject_id"] != before["subject_id"]


@pytest.mark.parametrize("directory", [".codex", "local-cache", ".artifacts"])
def test_local_directory_tracked_files_remain_inputs(
    local_workspace, directory
):
    root, base, kwargs = local_workspace
    write(
        root,
        "verify.config.json",
        '{"local_exclude_dirs":["local-cache",".artifacts"]}',
    )
    target = write(root, directory + "/input.py", "tracked input")
    if kwargs:
        command(root, "svn", "add", directory)
    else:
        command(root, "git", "add", "-f", directory)
    before = capture(root, base, **kwargs)
    assert before["complete"], before["limitations"]
    assert directory + "/input.py" in {e["path"] for e in before["entries"]}
    target.write_text("changed tracked input", encoding="utf-8")
    assert capture(root, base, **kwargs)["subject_id"] != before["subject_id"]


@pytest.mark.parametrize("directory", [".claude", ".artifacts"])
def test_local_directory_explicit_tree_remains_input(
    local_workspace, directory
):
    root, base, kwargs = local_workspace
    write(root, "verify.config.json", '{"local_exclude_dirs":[".artifacts"]}')
    target = write(root, directory + "/tree/input.py", "required input")
    required = [directory]
    before = capture(root, base, required_inputs=required, **kwargs)
    assert before["complete"], before["limitations"]
    assert directory + "/tree/input.py" in {
        e["path"] for e in before["entries"]
    }
    target.write_text("changed required input", encoding="utf-8")
    after = capture(root, base, required_inputs=required, **kwargs)
    assert after["subject_id"] != before["subject_id"]


@pytest.mark.parametrize("operation", ["compute", "compare"])
def test_local_artifact_coverage_requires_explicit_policy(
    repository, operation
):
    base = head(repository)
    write(repository, ".gitignore", ".artifacts/\n")
    nested = repository / ".artifacts/eval"
    nested.mkdir(parents=True)
    command(nested, "git", "init")
    target = write(nested, "input.py", "local artifact")
    before = capture(repository, base)
    limitation = "unexpanded_directory_inputs:.artifacts/eval/"
    assert not before["complete"]
    assert limitation in before["limitations"]
    with pytest.raises(native_subject.SubjectError) as failure:
        if operation == "compute":
            native_subject.compute_subject_id(repository, base)
        else:
            native_subject.require_same_subject(before, before)
    assert failure.value.code == "subject_coverage_incomplete"
    assert limitation in str(failure.value)
    write(
        repository,
        "verify.config.json",
        '{"local_exclude_dirs":[".artifacts"]}',
    )
    after = capture(repository, base)
    assert after["complete"], after["limitations"]
    assert (
        native_subject.compute_subject_id(repository, base)
        == after["subject_id"]
    )
    target.write_text("changed local artifact", encoding="utf-8")
    assert capture(repository, base)["subject_id"] == after["subject_id"]
    keep = write(repository, ".github/workflow.yml", "project input")
    included = capture(repository, base)
    assert ".github/workflow.yml" in {e["path"] for e in included["entries"]}
    keep.write_text("changed project input", encoding="utf-8")
    assert capture(repository, base)["subject_id"] != included["subject_id"]


def test_local_directory_fixed_base_file_remains_input(repository):
    write(
        repository,
        "verify.config.json",
        '{"local_exclude_dirs":[".artifacts"]}',
    )
    target = write(repository, ".artifacts/input.py", "base input")
    command(repository, "git", "add", "-f", ".artifacts/input.py")
    command(repository, "git", "commit", "-m", "base artifact input")
    base = head(repository)
    command(repository, "git", "rm", "--cached", ".artifacts/input.py")
    before = capture(repository, base)
    assert before["complete"], before["limitations"]
    assert ".artifacts/input.py" in {e["path"] for e in before["entries"]}
    target.write_text("changed base input", encoding="utf-8")
    assert capture(repository, base)["subject_id"] != before["subject_id"]


def test_local_directory_policy_does_not_hide_same_named_file(local_workspace):
    root, base, kwargs = local_workspace
    target = write(root, ".codex", "ordinary file")
    before = capture(root, base, **kwargs)
    assert ".codex" in {e["path"] for e in before["entries"]}
    target.write_text("changed ordinary file", encoding="utf-8")
    assert capture(root, base, **kwargs)["subject_id"] != before["subject_id"]


@pytest.mark.parametrize(
    "value",
    [
        None,
        ".codex",
        [None],
        [""],
        ["."],
        ["/outside"],
        ["../outside"],
        ["C:/outside"],
        ["cache/**"],
        ["a\\..\\b"],
        [" a"],
        ["openspec"],
        ["OpenSpec/cache"],
        ["docs/ADR"],
    ],
)
def test_local_exclude_dirs_reject_invalid_config(repository, value):
    write(
        root=repository,
        name="verify.config.json",
        text=json.dumps(
            {
                "local_exclude_dirs": value,
            }
        ),
    )
    with pytest.raises(
        native_subject.SubjectError, match="invalid_local_exclude_dirs"
    ):
        capture(repository)


def test_local_policy_and_config_inside_excluded_directory_are_bound(
    repository,
):
    config = write(
        repository, ".codex/verify.json", '{"local_exclude_dirs":[]}'
    )
    before = capture(repository, config_path=config)
    assert before["complete"]
    config.write_text('{"local_exclude_dirs":["other"]}', encoding="utf-8")
    after = capture(repository, config_path=config)
    assert after["subject_id"] != before["subject_id"]
    assert after["coverage_policy"]["local_exclude_dirs"] == [
        ".claude",
        ".codex",
        "other",
    ]


def test_config_cannot_change_between_policy_read_and_capture(
    repository, monkeypatch
):
    config = write(
        repository, "verify.config.json", '{"local_exclude_dirs":[]}'
    )
    original = native_subject._entry

    def changing_entry(*args, **kwargs):
        config.write_text('{"local_exclude_dirs":["source"]}', encoding="utf-8")
        return original(*args, **kwargs)

    monkeypatch.setattr(native_subject, "_entry", changing_entry)
    with pytest.raises(
        native_subject.SubjectError, match="inputs_changed_during_capture"
    ):
        capture(repository)


def test_symlink_into_local_excluded_directory_is_not_complete(repository):
    write(repository, ".codex/input.py", "excluded target")
    try:
        (repository / "source.py").symlink_to(".codex/input.py")
    except OSError as error:
        pytest.fail("Symlink fixture unavailable: " + type(error).__name__)
    result = capture(repository)
    assert not result["complete"]
    assert "excluded_symlink_target:source.py" in result["limitations"]


def test_svn_native_capture_uses_only_local_nodes_and_keeps_deletions(
    svn_pair, monkeypatch
):
    first, _, server = svn_pair
    write(first, "tree/old.py", "base content")
    command(first, "svn", "add", "tree")
    command(first, "svn", "commit", "-m", "tree")
    command(first, "svn", "update")
    before = capture(first, "svn:r2", backend="svn")
    command(first, "svn", "delete", "tree")
    offline = server.with_name("server-offline")
    server.rename(offline)
    original = vcs._run

    def local_query(root, args, data=None):
        if args[0] == "svn":
            assert args[1] in ("info", "status", "proplist")
            assert "--revision" not in args and "-r" not in args
            assert not any("://" in value for value in args)
        return original(root, args, data)

    monkeypatch.setattr(vcs, "_run", local_query)
    try:
        after = capture(first, "svn:r2", backend="svn")
        assert after["complete"], after["limitations"]
        assert after["subject_id"] != before["subject_id"]
        entries = {e["path"]: e for e in after["entries"]}
        assert (
            entries["tree"]["type"]
            == entries["tree/old.py"]["type"]
            == "missing"
        )
        assert after["coverage_policy"]["base_source"] == "working_copy"
        write(first, "temporary.py", "new content")
        command(first, "svn", "add", "temporary.py")
        command(first, "svn", "delete", "--force", "temporary.py")
        assert (
            capture(first, "svn:r2", backend="svn")["subject_id"]
            == after["subject_id"]
        )
        with pytest.raises(vcs.VcsError, match="revision_mismatch"):
            capture(first, "svn:r1", backend="svn")
    finally:
        offline.rename(server)


def test_svn_replaced_directory_cannot_silently_drop_base_inputs(svn_pair):
    first, _, _ = svn_pair
    command(first, "svn", "delete", "empty")
    write(first, "empty/new.py", "replacement input")
    command(first, "svn", "add", "empty")
    try:
        result = capture(first, "svn:r1", backend="svn")
    except vcs.VcsError as error:
        assert error.code == "parse_error"
    else:
        assert not result["complete"]


def test_actual_content_and_config_changes(repository):
    base = head(repository)
    initial = capture(repository, base)
    assert initial["complete"]
    assert initial["subject_id"].startswith("sha256:")
    write(repository, "source.py", "print(1)")
    source = capture(repository, base)
    assert source["subject_id"] != initial["subject_id"]
    write(repository, "verify.config.json", '{"checks":[]}')
    config = capture(repository, base)
    assert config["subject_id"] != source["subject_id"]
    write(repository, "verify.config.json", '{"checks":[{"command":"test"}]}')
    assert capture(repository, base)["subject_id"] != config["subject_id"]


def test_missing_verify_config_is_complete_and_creation_changes_identity(
    repository,
):
    config = repository / "verify.config.json"
    absent = capture(repository, config_path=config)
    assert absent["complete"]
    assert "verify_config_missing" not in absent["limitations"]
    write(repository, "verify.config.json", '{"checks":[]}')
    created = capture(repository, config_path=config)
    assert created["complete"]
    assert created["subject_id"] != absent["subject_id"]


def test_ignored_untracked_build_inputs_included(repository):
    write(repository, ".gitignore", "inputs/\n")
    base = head(repository)
    before = capture(repository, base)
    write(repository, "inputs/config.txt", "one")
    after = capture(repository, base)
    assert "inputs/config.txt" in {entry["path"] for entry in after["entries"]}
    assert before["subject_id"] != after["subject_id"]
    write(repository, "inputs/config.txt", "two")
    assert capture(repository, base)["subject_id"] != after["subject_id"]


def test_staging_committing_and_deleting_under_fixed_base(repository):
    base = head(repository)
    write(repository, "新 source.py", "code")
    before = capture(repository, base)
    command(repository, "git", "add", ".")
    assert capture(repository, base)["subject_id"] == before["subject_id"]
    command(repository, "git", "commit", "-m", "new")
    assert capture(repository, base)["subject_id"] == before["subject_id"]
    command(repository, "git", "rm", "原始 file.txt")
    deleted = capture(repository, base)
    assert (
        next(
            entry
            for entry in deleted["entries"]
            if entry["path"] == "原始 file.txt"
        )["type"]
        == "missing"
    )
    command(repository, "git", "commit", "-m", "delete")
    assert capture(repository, base)["subject_id"] == deleted["subject_id"]


def test_unstaged_deleted_tombstone_stable(repository):
    base = head(repository)
    (repository / "原始 file.txt").unlink()
    before = capture(repository, base)
    command(repository, "git", "add", "-u")
    assert capture(repository, base)["subject_id"] == before["subject_id"]
    command(repository, "git", "commit", "-m", "delete")
    assert capture(repository, base)["subject_id"] == before["subject_id"]


def test_rename_changes_identity(repository):
    base = head(repository)
    before = capture(repository, base)
    command(repository, "git", "mv", "原始 file.txt", "renamed.txt")
    assert capture(repository, base)["subject_id"] != before["subject_id"]


def test_attributes_change_identity_and_commit_stability(repository):
    base = head(repository)
    before = capture(repository, base)
    write(repository, ".gitattributes", "*.txt eol=lf\n")
    after = capture(repository, base)
    assert before["subject_id"] != after["subject_id"]
    assert (
        next(
            entry
            for entry in after["entries"]
            if entry["path"] == "原始 file.txt"
        )["properties"]["eol"]
        == "lf"
    )
    command(repository, "git", "add", ".")
    command(repository, "git", "commit", "-m", "attributes")
    assert capture(repository, base)["subject_id"] == after["subject_id"]


def test_executable_mode_changes_identity(repository):
    base = head(repository)
    before = capture(repository, base)
    if os.name == "nt":
        command(
            repository, "git", "update-index", "--chmod=+x", "原始 file.txt"
        )
    else:
        (repository / "原始 file.txt").chmod(0o755)
    assert before["subject_id"] != capture(repository, base)["subject_id"]


def test_generated_reports_and_caches_no_self_reference(repository):
    base = head(repository)
    before = capture(repository, base)
    for name in [
        ".agentic-framework/verify/report.json",
        ".agentic-framework/review/report.json",
        ".agentic-framework/native-delivery/verdict.json",
        ".agentic-framework/tools/venv/generated.py",
        "nested/__pycache__/code.pyc",
        ".pytest_cache/state",
    ]:
        write(repository, name, "generated")
    after = capture(repository, base)
    assert before["subject_id"] == after["subject_id"]
    assert after["complete"]


def test_manifest_and_governance_config_included(repository):
    base = head(repository)
    before = capture(repository, base)
    write(
        repository, ".agentic-framework/manifest.json", '{"profile":"tooling"}'
    )
    write(
        repository,
        ".agentic-framework/extensions/standards.json",
        '{"files":["*.py"]}',
    )
    after = capture(repository, base)
    assert before["subject_id"] != after["subject_id"]
    assert ".agentic-framework/manifest.json" in {
        entry["path"] for entry in after["entries"]
    }


def test_tracked_build_input_overrides_generated_exclusion(repository):
    base = head(repository)
    target = write(repository, ".agentic-framework/tools/input.py", "build")
    command(repository, "git", "add", "-f", str(target))
    before = capture(repository, base)
    assert target.relative_to(repository).as_posix() in {
        entry["path"] for entry in before["entries"]
    }
    target.write_text("changed", encoding="utf-8")
    assert before["subject_id"] != capture(repository, base)["subject_id"]


def test_explicit_generated_input_overrides_exclusion_and_attributes(
    repository,
):
    base = head(repository)
    target = write(repository, ".agentic-framework/tools/input.txt", "one")
    write(repository, ".gitattributes", "*.txt eol=lf\n")
    required = [target.relative_to(repository).as_posix()]
    before = capture(repository, base, required_inputs=required)
    entry = next(
        entry for entry in before["entries"] if entry["path"] == required[0]
    )
    assert entry["properties"]["eol"] == "lf"
    assert before["coverage_policy"]["required_inputs"] == required
    target.write_text("two", encoding="utf-8")
    assert (
        capture(repository, base, required_inputs=required)["subject_id"]
        != before["subject_id"]
    )


def test_explicit_report_input_fails_closed(repository):
    write(repository, ".agentic-framework/verify/report.json", "{}")
    result = capture(
        repository, required_inputs=[".agentic-framework/verify/report.json"]
    )
    assert not result["complete"]
    with pytest.raises(
        native_subject.SubjectError, match="coverage_incomplete"
    ):
        native_subject.compute_subject_id(
            repository,
            head(repository),
            required_inputs=[".agentic-framework/verify/report.json"],
        )


def test_tracked_report_input_is_not_silently_complete(repository):
    target = write(repository, ".agentic-framework/verify/report.json", "{}")
    command(repository, "git", "add", "-f", str(target))
    assert not capture(repository)["complete"]


def test_explicit_input_tree_and_missing_inputs(repository):
    write(repository, ".agentic-framework/tools/data/one", "one")
    write(repository, ".agentic-framework/tools/data/two", "two")
    result = capture(
        repository, required_inputs=[".agentic-framework/tools/data"]
    )
    assert result["complete"]
    assert ".agentic-framework/tools/data/two" in {
        entry["path"] for entry in result["entries"]
    }
    assert not capture(repository, required_inputs=["missing.py"])["complete"]


def test_external_inputs_and_external_verify_config_reject(
    repository, tmp_path
):
    result = capture(repository, external_inputs=["outside dependency"])
    assert not result["complete"]
    outside = repository.parent / "outside-verify.json"
    assert not capture(repository, config_path=outside)["complete"]
    assert capture(
        repository, config_path=repository / "missing-config.json"
    )["complete"]


def test_before_after_mismatch_and_base_mismatch(repository):
    base = head(repository)
    before = capture(repository, base)
    write(repository, "code.py", "new")
    after = capture(repository, base)
    assert not native_subject.compare_subjects(before, after)["verified"]
    with pytest.raises(native_subject.SubjectError, match="subject_changed"):
        native_subject.require_same_subject(before, after)
    command(repository, "git", "add", ".")
    command(repository, "git", "commit", "-m", "new")
    assert (
        capture(repository, head(repository))["subject_id"]
        != after["subject_id"]
    )


def test_worktree_identity_and_sorting_repeatable(repository, tmp_path_factory):
    base = head(repository)
    before = capture(repository, base)
    worktree = tmp_path_factory.mktemp("subject-linked") / "copy"
    command(
        repository,
        "git",
        "worktree",
        "add",
        "-b",
        "subject-linked",
        str(worktree),
    )
    after = capture(worktree, base)
    assert before["subject_id"] == after["subject_id"]
    native_subject.require_same_subject(before, after)


def test_tasks_metadata_only_normalized(repository):
    base = head(repository)
    name = "openspec/changes/1-example/tasks.md"
    text = "### 任务 1：[ ] implement\n- 状态：未开始\n- attempts：0\n- control_stage：pending\n- verification:\n  - [ ] run test\n- 说明：real requirement\n```text\n- 状态：sample\n```\n"
    write(repository, name, text)
    before = capture(repository, base)
    write(
        repository,
        name,
        text.replace("[ ]", "[x]")
        .replace("未开始", "完成")
        .replace("attempts：0", "attempts：2")
        .replace("pending", "completed"),
    )
    assert capture(repository, base)["subject_id"] == before["subject_id"]
    write(repository, name, text.replace("real requirement", "new requirement"))
    assert capture(repository, base)["subject_id"] != before["subject_id"]
    write(repository, name, text.replace("状态：sample", "状态：changed"))
    assert capture(repository, base)["subject_id"] != before["subject_id"]


def test_tasks_optional_metadata_insertion_stable(repository):
    base = head(repository)
    name = "openspec/changes/1-example/tasks.md"
    text = "### 任务 1：implement\n- 状态：未开始\n- 说明：requirement\n"
    write(repository, name, text)
    before = capture(repository, base)
    write(
        repository,
        name,
        text.replace("任务 1：", "任务 1：[ ]").replace(
            "- 说明", "- attempts：0\n- control_stage：pending\n- 说明"
        ),
    )
    assert capture(repository, base)["subject_id"] == before["subject_id"]


def test_tasks_prose_and_other_tasks_not_normalized(repository):
    base = head(repository)
    name = "tasks.md"
    text = "### 任务 1：[ ] item\n- 状态：未开始\n"
    write(repository, name, text)
    before = capture(repository, base)
    write(repository, name, text.replace("未开始", "完成"))
    assert capture(repository, base)["subject_id"] != before["subject_id"]


def test_archive_path_changes_subject(repository):
    base = head(repository)
    source = write(
        repository,
        "openspec/changes/1-task/tasks.md",
        "### 任务 1：[ ] work\n- 状态：未开始\n",
    )
    before = capture(repository, base)
    target = repository / "openspec/changes/archive/1-task/tasks.md"
    target.parent.mkdir(parents=True)
    source.rename(target)
    assert before["subject_id"] != capture(repository, base)["subject_id"]


def test_content_type_changes(repository):
    base = head(repository)
    target = write(repository, "input", "file")
    before = capture(repository, base, required_inputs=["input"])
    target.unlink()
    target.mkdir()
    after = capture(repository, base, required_inputs=["input"])
    assert before["subject_id"] != after["subject_id"]


def test_symlink_content_and_external_limitations(repository):
    base = head(repository)
    target = write(repository, "target.txt", "target")
    link = repository / "link.txt"
    try:
        link.symlink_to(target.name)
    except OSError as error:
        pytest.fail("Symlink fixture unavailable: " + type(error).__name__)
    before = capture(repository, base)
    assert before["complete"]
    link.unlink()
    link.symlink_to("missing.txt")
    missing = capture(repository, base)
    assert not missing["complete"]
    assert before["subject_id"] != missing["subject_id"]
    link.unlink()
    external = write(repository.parent, "external.txt", "outside")
    link.symlink_to(external)
    outside = capture(repository, base)
    assert not outside["complete"]
    assert any(
        item.startswith("external_symlink:") for item in outside["limitations"]
    )
    # A missing external target must stay external: Windows resolves a link
    # to a nonexistent final target back to the link itself.
    external.unlink()
    dangling = capture(repository, base)
    assert not dangling["complete"]
    assert any(
        item.startswith("external_symlink:") for item in dangling["limitations"]
    )


def test_invalid_capture_cannot_compare_as_pass(repository):
    original = capture(repository)
    forged = copy.deepcopy(original)
    forged["entries"] = []
    with pytest.raises(
        native_subject.SubjectError, match="invalid_subject_capture"
    ):
        native_subject.compare_subjects(forged, original)


def test_capture_read_errors_are_not_empty_success(repository, monkeypatch):
    original = Path.read_bytes

    def failed(path):
        if path.name == "原始 file.txt":
            raise PermissionError
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", failed)
    with pytest.raises(native_subject.SubjectError, match="input_read_failed"):
        capture(repository)


def test_capture_time_change_fails(repository, monkeypatch):
    original = Path.read_bytes

    def changing(path):
        content = original(path)
        if path.name == "原始 file.txt":
            path.write_bytes(content + b"changed")
        return content

    monkeypatch.setattr(Path, "read_bytes", changing)
    with pytest.raises(
        native_subject.SubjectError, match="inputs_changed_during_capture"
    ):
        capture(repository)


def test_added_after_base_then_removed_has_no_spurious_tombstone(repository):
    base = head(repository)
    write(repository, "new-input.py", "new")
    command(repository, "git", "add", ".")
    command(repository, "git", "commit", "-m", "new")
    (repository / "new-input.py").unlink()
    before = capture(repository, base)
    command(repository, "git", "add", "-u")
    assert capture(repository, base)["subject_id"] == before["subject_id"]
    command(repository, "git", "commit", "-m", "delete new")
    assert capture(repository, base)["subject_id"] == before["subject_id"]


def test_tasks_metadata_does_not_erase_invalid_fields_or_fenced_examples():
    text = (
        b"### "
        + "任务 1：[ ] item\n".encode("utf-8")
        + b"- attempts: not-a-count\n- control_stage: requirement\n````text\n- attempts: 1\n```\n- attempts: 2\n````\n"
    )
    normalized = native_subject._task_bytes(text)
    assert b"not-a-count" in normalized
    assert b"control_stage: requirement" in normalized
    assert b"- attempts: 1" in normalized and b"- attempts: 2" in normalized


def test_nested_repository_inputs_are_not_claimed_complete(repository):
    nested = repository / "nested-repository"
    nested.mkdir()
    command(nested, "git", "init")
    write(nested, "source.py", "outside nested repo input")
    result = capture(repository)
    assert not result["complete"]
    assert any(
        item.startswith("unexpanded_directory_inputs:")
        for item in result["limitations"]
    )


def test_svn_eol_keyword_wc_and_revision_equivalence(svn_pair):
    first, _, repo = svn_pair
    styles = ("native", "LF", "CRLF", "CR")
    for style in styles:
        name = "translated-" + style + ".txt"
        (first / name).write_bytes(
            b"$Id$\r\nline\r\n$Unknown: ordinary text $\r\n"
        )
        command(first, "svn", "add", name)
        command(first, "svn", "propset", "svn:eol-style", style, name)
        command(first, "svn", "propset", "svn:keywords", "Id", name)
    command(first, "svn", "commit", "-m", "translation")
    command(first, "svn", "update")
    result = capture(first, "svn:r2", backend="svn")
    assert result["complete"], result["limitations"]
    all_properties = vcs.capture_subject(first, "2")["properties"]
    for style in styles:
        name = "translated-" + style + ".txt"
        properties = all_properties[name]
        remote = command(
            first,
            "svn",
            "cat",
            "--ignore-keywords",
            "-r",
            "2",
            repo.as_uri() + "/" + name + "@2",
        )
        limits = set()
        wc = native_subject.normalize_svn_content(
            (first / name).read_bytes(), properties, limits
        )
        assert wc == native_subject.normalize_svn_content(
            remote, properties, limits
        ), style
        assert not limits and b"$Unknown: ordinary text $" in wc, style
    assert vcs.verify_delivery(first, "2", "1")["verified"]


def test_svn_files_empty_directory_root_properties_and_ignored_inputs(svn_pair):
    first, _, _ = svn_pair
    before = capture(first, "1", backend="svn")
    assert before["complete"]
    entries = {item["path"]: item for item in before["entries"]}
    assert entries["."]["type"] == entries["empty"]["type"] == "directory"
    assert entries["binary.dat"]["type"] == "file"
    command(first, "svn", "propset", "svn:ignore", "input.bin", ".")
    (first / "input.bin").write_bytes(b"ignored build input")
    changed = capture(first, "1", backend="svn")
    assert changed["complete"] and changed["subject_id"] != before["subject_id"]
    assert "input.bin" in {item["path"] for item in changed["entries"]}
    report = first / ".agentic-framework" / "verify" / "report.json"
    report.parent.mkdir(parents=True)
    report.write_text("report self reference", encoding="utf-8")
    assert (
        capture(first, "1", backend="svn")["subject_id"]
        == changed["subject_id"]
    )
    command(first, "svn", "delete", "source.txt")
    assert (
        capture(first, "1", backend="svn")["subject_id"]
        != changed["subject_id"]
    )


def test_svn_binary_property_has_no_plain_value_collision(svn_pair, tmp_path):
    first, _, _ = svn_pair
    raw = tmp_path / "property.bin"
    raw.write_bytes(b"\x00a")
    command(
        first,
        "svn",
        "propset",
        "project:binary",
        "--file",
        str(raw),
        "source.txt",
    )
    binary = capture(first, "1", backend="svn")
    assert not binary["complete"]
    assert "svn_binary_properties_unsupported" in binary["limitations"]
    command(
        first, "svn", "propset", "project:binary", "base64:AGE=", "source.txt"
    )
    plain = capture(first, "1", backend="svn")
    assert plain["complete"] and plain["subject_id"] != binary["subject_id"]


@pytest.mark.parametrize(
    "keywords,content,limitation",
    [
        ("Custom=%a", b"$Custom$\n", "svn_custom_keywords_unsupported"),
        (
            "Id",
            b"$Id::                     $\n",
            "svn_fixed_width_keywords_unsupported",
        ),
    ],
)
def test_svn_uncertain_keyword_representation_is_incomplete(
    svn_pair, keywords, content, limitation
):
    first, _, _ = svn_pair
    (first / "source.txt").write_bytes(content)
    command(first, "svn", "propset", "svn:keywords", keywords, "source.txt")
    result = capture(first, "1", backend="svn")
    assert not result["complete"] and limitation in result["limitations"]


def test_svn_special_and_nested_repository_are_incomplete(svn_pair):
    first, _, _ = svn_pair
    special = first.parent / "special-property.txt"
    special.write_bytes(b"*")
    command(
        first,
        "svn",
        "propset",
        "svn:special",
        "--file",
        str(special),
        "source.txt",
        "--force",
    )
    result = capture(first, "1", backend="svn")
    assert not result["complete"]
    assert "svn_special_representation_unsupported" in result["limitations"]
    nested = first / "nested"
    nested.mkdir()
    command(nested, "git", "init")
    assert (
        "svn_nested_repository_inputs"
        in capture(first, "1", backend="svn")["limitations"]
    )
