"""Tests for profile-isolated symbolic-link framework installation."""

from __future__ import annotations

import json
import io
import locale
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import install_agentic_framework as installer

REPO_ROOT = Path(__file__).resolve().parents[1]

# 只复制受跟踪的工作区文件，避免遍历任意本地大目录；保留原有排除范围。
_INSTALL_TEST_IGNORE = frozenset({
    ".git", ".agentic-framework", ".pytest_cache", "__pycache__",
    ".claude", ".codex", "openspec", "docs", "evaluation", "node_modules",
})


def _copy_source(root: Path) -> Path:
    source = root / "source"
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    source.mkdir()
    for name in result.stdout.split("\0"):
        if not name:
            continue
        relative = Path(name)
        if _INSTALL_TEST_IGNORE.intersection(relative.parts):
            continue
        destination = source / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / relative, destination)
    return source


def _readlink_target(path: Path) -> str:
    """Read a link target with the Windows extended-length prefix normalized.

    CPython 的 os.readlink 在部分 Windows 环境返回 `\\\\?\\` 前缀，而链接
    创建路径按普通绝对路径存储；比较前统一去掉该前缀（与 P0 修过的
    「Windows 链接目标前缀」同类，change 2048 Task 16 环境复现）。
    """
    target = os.readlink(path)
    if target.startswith("\\\\?\\"):
        target = target[4:]
    return target


def _can_create_symlink(source: Path, target: Path) -> bool:
    """Return whether a real symbolic link can be created and inspected."""
    created = False
    try:
        target.symlink_to(source)
        created = True
        target.lstat()
        return target.is_symlink()
    except OSError:
        return False
    finally:
        if created:
            try:
                target.unlink()
            except FileNotFoundError:
                pass


class InstallTest(unittest.TestCase):
    """Verify link topology, registry behavior, and managed-entry safety."""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.registry = self.root / "home" / "installations.json"
        probe_source = self.root / "probe-source"
        probe_target = self.root / "probe-target"
        probe_source.write_text("probe", encoding="utf-8")
        self.symlinks_available = _can_create_symlink(
            probe_source,
            probe_target,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _require_symlinks(self) -> None:
        if not self.symlinks_available:
            self.skipTest("symbolic-link creation is unavailable")

    def test_copy_source_uses_tracked_working_files_only(self) -> None:
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        tracked = repo / "scripts" / "中文 空格.py"
        tracked.parent.mkdir()
        tracked.write_text("original", encoding="utf-8")
        docs = repo / "docs"
        docs.mkdir()
        (docs / "note.md").write_text("excluded", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True)
        tracked.write_text("working change", encoding="utf-8")
        for name in (".learn-by-gpt", ".artifacts", "resource_downloads",
                     "vendor", "arbitrary-local", "scripts/local-cache"):
            directory = repo / name
            directory.mkdir(parents=True)
            (directory / "payload.bin").write_bytes(b"not source")
        with mock.patch(__name__ + ".REPO_ROOT", repo):
            source = _copy_source(self.root)
        self.assertEqual(
            [Path("scripts") / tracked.name],
            [p.relative_to(source) for p in source.rglob("*") if p.is_file()],
        )
        self.assertEqual(
            "working change",
            (source / "scripts" / tracked.name).read_text(encoding="utf-8"),
        )

    def _install(
        self,
        target: Path,
        profile: str = "tooling",
        packs: set[str] | None = None,
        **kwargs,
    ) -> None:
        self._require_symlinks()
        installer.install(
            REPO_ROOT,
            target,
            profile,
            packs or set(),
            registry_path=self.registry,
            **kwargs,
        )

    def _create_extension(
        self,
        name: str = "company-standards",
        skill_name: str = "std-company-python",
        skill_path: str | None = None,
    ) -> Path:
        """Create one minimal external Overlay source tree."""
        source = self.root / name
        relative_skill_path = skill_path or f"skills/{skill_name}"
        if ".." not in Path(relative_skill_path).parts:
            skill_root = source / Path(relative_skill_path)
            skill_root.mkdir(parents=True, exist_ok=True)
            (skill_root / "SKILL.md").write_text("# Overlay\n", encoding="utf-8")
        source.mkdir(parents=True, exist_ok=True)
        installer._write_json(
            source / installer.EXTENSION_MANIFEST_NAME,
            {
                "schema_version": 1,
                "name": name,
                "skills": [
                    {
                        "name": skill_name,
                        "path": relative_skill_path,
                        "files": [".py"],
                        "tags": ["implementation"],
                    }
                ],
            },
        )
        return source

    def test_extension_requires_tags_before_installing(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        path = extension / installer.EXTENSION_MANIFEST_NAME
        manifest = json.loads(path.read_text(encoding="utf-8"))
        del manifest["skills"][0]["tags"]
        installer._write_json(path, manifest)
        with self.assertRaisesRegex(ValueError, "tags.*refresh"):
            self._install(target, extension_sources=[extension])
        self.assertEqual([], list(target.iterdir()))
        self.assertFalse(self.registry.exists())

    def test_validate_extensions_filters_tags_and_preserves_rules(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        expected = {
            "schema_version": 1,
            "extensions": [
                {
                    "name": "company-standards",
                    "skills": [
                        {
                            "name": "std-company-python",
                            "files": [".py"],
                            "tags": ["implementation"],
                        }
                    ],
                }
            ],
        }
        self.assertEqual(expected, installer.validate_extensions(target))
        self.assertEqual(
            expected,
            installer.validate_extensions(target, ["implementation", "review"]),
        )
        self.assertEqual(expected, installer.validate_extensions(target, []))
        self.assertEqual(
            {"schema_version": 1, "extensions": []},
            installer.validate_extensions(target, ["requirements"]),
        )

    def _extension_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        return subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts/install_agentic_framework.py"),
                *args,
                "--registry",
                str(self.registry),
            ],
            env=env,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )

    def _extension_snapshot(self, target: Path) -> dict:
        snapshot = {}
        for directory, directories, files in os.walk(target, followlinks=False):
            for name in directories + files:
                path = Path(directory) / name
                snapshot[path.relative_to(target).as_posix()] = (
                    ("link", os.readlink(path))
                    if path.is_symlink()
                    else (
                        ("file", path.read_bytes())
                        if path.is_file()
                        else ("directory", None)
                    )
                )
        snapshot["registry"] = (
            self.registry.read_bytes() if self.registry.exists() else None
        )
        return snapshot

    def _legacy_extension_state(self, target: Path) -> None:
        manifest_path = target / installer.MANIFEST_PATH
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for descriptor in manifest["extensions"]:
            for skill in descriptor["skills"]:
                del skill["tags"]
            state_path = (
                target / installer.EXTENSIONS_DIR / f"{descriptor['name']}.json"
            )
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state["skills"] = descriptor["skills"]
            installer._write_json(state_path, state)
        installer._write_json(manifest_path, manifest)

    def test_extension_rejects_invalid_tags_without_target_changes(
        self,
    ) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        path = extension / installer.EXTENSION_MANIFEST_NAME
        manifest = json.loads(path.read_text(encoding="utf-8"))
        for tags in (
            None,
            [],
            "review",
            [""],
            ["Review"],
            ["review_foo"],
            ["review--foo"],
            ["review-"],
            ["review", "review"],
            [1],
            [{}],
            ["需求"],
        ):
            with self.subTest(tags=tags):
                manifest["skills"][0]["tags"] = tags
                installer._write_json(path, manifest)
                before = self._extension_snapshot(target)
                result = self._extension_cli(
                    str(target),
                    "--profile",
                    "tooling",
                    "--extension",
                    str(extension),
                )
                self.assertEqual(1, result.returncode, result.stderr)
                self.assertIn("tags", result.stderr)
                self.assertEqual(before, self._extension_snapshot(target))

    def test_extension_tag_cli_selects_any_and_is_read_only(self) -> None:
        self._require_symlinks()
        target = self.root / "中文 项目"
        target.mkdir()
        extension = self._create_extension()
        path = extension / installer.EXTENSION_MANIFEST_NAME
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["skills"][0]["tags"] = ["review", "implementation"]
        review_skill = extension / "skills/bp-company-review"
        review_skill.mkdir()
        (review_skill / "SKILL.md").write_text(
            "# Review rules\n", encoding="utf-8"
        )
        manifest["skills"].append(
            {
                "name": "bp-company-review",
                "path": "skills/bp-company-review",
                "files": [".py"],
                "tags": ["review"],
            }
        )
        installer._write_json(path, manifest)
        other = self._create_extension("domain-rules", "bp-company-domain")
        other_path = other / installer.EXTENSION_MANIFEST_NAME
        other_manifest = json.loads(other_path.read_text(encoding="utf-8"))
        other_manifest["skills"][0]["tags"] = ["requirements"]
        installer._write_json(other_path, other_manifest)
        result = self._extension_cli(
            str(target),
            "--profile",
            "tooling",
            "--extension",
            str(extension),
            "--extension",
            str(other),
        )
        self.assertEqual(0, result.returncode, result.stderr)
        before = self._extension_snapshot(target)
        for args, expected in (
            ([], ["company-standards", "domain-rules"]),
            (["--tag", "implementation"], ["company-standards"]),
            (["--tag", "review"], ["company-standards"]),
            (
                ["--tag", "review", "--tag", "requirements"],
                ["company-standards", "domain-rules"],
            ),
            (["--tag", "custom-stage"], []),
            (["--tag", "review", "--tag", "review"], ["company-standards"]),
        ):
            with self.subTest(args=args):
                result = self._extension_cli(
                    "--validate-extensions", str(target), *args
                )
                self.assertEqual(0, result.returncode, result.stderr)
                payload = json.loads(result.stdout)
                self.assertEqual(
                    expected, [item["name"] for item in payload["extensions"]]
                )
                for overlay in payload["extensions"]:
                    for skill in overlay["skills"]:
                        self.assertEqual([".py"], skill["files"])
                        self.assertIn("tags", skill)
                if args == ["--tag", "implementation"]:
                    self.assertEqual(
                        ["std-company-python"],
                        [
                            skill["name"]
                            for skill in payload["extensions"][0]["skills"]
                        ],
                    )
                self.assertEqual(before, self._extension_snapshot(target))
        for tag in ("", "Review", "review_foo", "review--foo"):
            result = self._extension_cli(
                "--validate-extensions", str(target), "--tag", tag
            )
            self.assertEqual(1, result.returncode, result.stderr)
            self.assertEqual("", result.stdout)
            self.assertEqual(before, self._extension_snapshot(target))

    def test_tag_option_rejects_non_query_modes_before_writes(self) -> None:
        target = self.root / "target"
        target.mkdir()
        for args in (
            [],
            [str(target), "--profile", "tooling"],
            [str(target), "--uninstall"],
            ["--refresh-all"],
            ["--show-packs", str(REPO_ROOT)],
        ):
            with self.subTest(args=args):
                result = self._extension_cli(*args, "--tag", "review")
                self.assertEqual(1, result.returncode, result.stderr)
                self.assertIn(
                    "--tag requires --validate-extensions", result.stderr
                )
                self.assertEqual([], list(target.iterdir()))
                self.assertFalse(self.registry.exists())

    def test_legacy_tags_require_migration_but_allow_uninstall(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        self._legacy_extension_state(target)
        path = extension / installer.EXTENSION_MANIFEST_NAME
        manifest = json.loads(path.read_text(encoding="utf-8"))
        del manifest["skills"][0]["tags"]
        installer._write_json(path, manifest)
        before = self._extension_snapshot(target)
        for args in ([], ["--tag", "review"]):
            result = self._extension_cli(
                "--validate-extensions", str(target), *args
            )
            self.assertEqual(1, result.returncode, result.stderr)
            self.assertIn("add tags to agentic-extension.json", result.stderr)
            self.assertIn("--refresh-all", result.stderr)
            self.assertEqual(before, self._extension_snapshot(target))
        result = self._extension_cli("--refresh-all")
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertIn("tags", result.stderr)
        self.assertEqual(before, self._extension_snapshot(target))
        result = self._extension_cli(str(target), "--uninstall")
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertFalse((target / installer.MANIFEST_PATH).exists())
        self.assertTrue(path.exists())

    def test_legacy_tags_migrate_by_refresh_or_reinstall(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        for args in (["--refresh-all"], [str(target), "--profile", "tooling"]):
            with self.subTest(args=args):
                self._legacy_extension_state(target)
                result = self._extension_cli(*args)
                self.assertEqual(0, result.returncode, result.stderr)
                result = self._extension_cli(
                    "--validate-extensions",
                    str(target),
                    "--tag",
                    "implementation",
                )
                self.assertEqual(0, result.returncode, result.stderr)
                skill = json.loads(result.stdout)["extensions"][0]["skills"][0]
                self.assertEqual(["implementation"], skill["tags"])

    def test_tag_filter_does_not_hide_broken_unmatched_links(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        managed = target / ".codex/skills/std-company-python"
        managed.unlink()
        managed.symlink_to(REPO_ROOT / "README.md")
        before = self._extension_snapshot(target)
        result = self._extension_cli(
            "--validate-extensions", str(target), "--tag", "review"
        )
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertIn("changed or replaced", result.stderr)
        self.assertEqual(before, self._extension_snapshot(target))

    def test_tag_snapshot_tampering_is_not_legacy(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        state_path = (
            target / installer.EXTENSIONS_DIR / "company-standards.json"
        )
        original = state_path.read_bytes()
        for tags in (None, [], ["review", "review"], ["Review"], "review"):
            with self.subTest(tags=tags):
                state = json.loads(original)
                state["skills"][0]["tags"] = tags
                installer._write_json(state_path, state)
                before = self._extension_snapshot(target)
                result = self._extension_cli(
                    "--validate-extensions", str(target), "--tag", "review"
                )
                self.assertEqual(1, result.returncode, result.stderr)
                self.assertIn("tags", result.stderr)
                self.assertEqual(before, self._extension_snapshot(target))
        state = json.loads(original)
        del state["skills"][0]["tags"]
        installer._write_json(state_path, state)
        result = self._extension_cli(
            "--validate-extensions", str(target), "--tag", "review"
        )
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertIn("does not match manifest links", result.stderr)
        state_path.write_bytes(original)
        manifest_path = target / installer.MANIFEST_PATH
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        del manifest["extensions"][0]["skills"][0]["tags"]
        installer._write_json(manifest_path, manifest)
        result = self._extension_cli(
            "--validate-extensions", str(target), "--tag", "review"
        )
        self.assertEqual(1, result.returncode, result.stderr)
        self.assertIn("does not match manifest links", result.stderr)

    @unittest.skipUnless(os.name == "nt", "CP936 is a Windows host encoding")
    def test_tag_cli_under_cp936_host_uses_utf8_children(self) -> None:
        self._require_symlinks()
        target = self.root / "中文 项目"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        host = (
            "import codecs, json, os, subprocess, sys; "
            "assert sys.flags.utf8_mode == 0; "
            "assert codecs.lookup(sys.stdout.encoding).name == codecs.lookup('cp936').name; "
            "env = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8'); "
            "r = subprocess.run(sys.argv[1:], env=env, capture_output=True, "
            "encoding='utf-8', timeout=30); "
            "print(json.dumps([r.returncode, r.stdout, r.stderr]))"
        )
        env = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp936")
        for expected in (0, 1):
            if expected:
                (target / ".codex/skills/std-company-python").unlink()
            before = self._extension_snapshot(target)
            result = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8=0",
                    "-c",
                    host,
                    sys.executable,
                    str(REPO_ROOT / "scripts/install_agentic_framework.py"),
                    "--validate-extensions",
                    str(target),
                    "--tag",
                    "implementation",
                    "--registry",
                    str(self.registry),
                ],
                env=env,
                capture_output=True,
                encoding="utf-8",
                timeout=40,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            code, stdout, stderr = json.loads(result.stdout)
            self.assertEqual(expected, code, stderr)
            if code == 0:
                self.assertEqual(
                    "std-company-python",
                    json.loads(stdout)["extensions"][0]["skills"][0]["name"],
                )
            else:
                self.assertIn("link is missing", stderr)
                self.assertIn("中文 项目", stderr)
            self.assertEqual(before, self._extension_snapshot(target))

    def test_build_operations_uses_directory_links_for_skills(self) -> None:
        operations = installer.build_operations(REPO_ROOT, "tooling", set())
        skill = next(
            operation
            for operation in operations
            if operation.relative_target.as_posix()
            == ".codex/skills/workflow-code-generation"
        )
        command = next(
            operation
            for operation in operations
            if operation.relative_target.as_posix()
            == ".codex/commands/code-generation.md"
        )
        self.assertEqual("directory", skill.kind)
        self.assertEqual("file", command.kind)

    def test_symlink_probe_rejects_silent_creation_failure(self) -> None:
        source = self.root / "silent-probe-source"
        target = self.root / "silent-probe-target"
        source.write_text("probe", encoding="utf-8")
        with mock.patch.object(Path, "symlink_to", return_value=None):
            self.assertFalse(_can_create_symlink(source, target))

    def test_symlink_probe_preserves_existing_target(self) -> None:
        source = self.root / "existing-probe-source"
        target = self.root / "existing-probe-target"
        source.write_text("source", encoding="utf-8")
        target.write_text("existing", encoding="utf-8")

        self.assertFalse(_can_create_symlink(source, target))
        self.assertEqual("existing", target.read_text(encoding="utf-8"))

    def test_unregistered_agent_file_is_not_installed(self) -> None:
        source = _copy_source(self.root)
        extra = source / "agents" / "unregistered-reviewer.md"
        extra.write_text("unregistered", encoding="utf-8")
        operations = installer.build_operations(source, "tooling", set())
        self.assertNotIn(extra, {operation.source for operation in operations})

    def test_missing_active_agent_fails_clearly(self) -> None:
        active = set(installer.ACTIVE_AGENT_FILES) | {"missing-reviewer.md"}
        with mock.patch.object(installer, "ACTIVE_AGENT_FILES", active):
            with self.assertRaisesRegex(FileNotFoundError, "missing-reviewer.md"):
                installer.build_operations(REPO_ROOT, "tooling", set())

    def test_missing_profile_and_pack_scripts_fail_clearly(self) -> None:
        source = _copy_source(self.root)
        validator = source / "scripts" / "validate_change.py"
        validator.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "validate_change.py"):
            installer.build_operations(source, "production", set())
        shutil.copy2(REPO_ROOT / "scripts" / "validate_change.py", validator)
        telemetry = source / "scripts" / "analyze_session_metrics.py"
        telemetry.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "analyze_session_metrics.py"):
            installer.build_operations(source, "tooling", {"telemetry"})

    @unittest.skipUnless(os.name == "nt", "Windows path normalization test")
    def test_windows_extended_link_paths_are_normalized(self) -> None:
        drive_path = r"C:\Framework\skills\example"
        extended_drive = r"\\?\C:\Framework\skills\example"
        unc_path = r"\\server\share\skills\example"
        extended_unc = r"\\?\UNC\server\share\skills\example"
        self.assertEqual(
            installer._normalized_link_path(drive_path),
            installer._normalized_link_path(extended_drive),
        )
        self.assertEqual(
            installer._normalized_link_path(unc_path),
            installer._normalized_link_path(extended_unc),
        )

    def test_production_links_only_production_lifecycle(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target, "production")
        # change 2045：Production 与 Tooling 共用统一的 workflow-* 入口；
        # opsx-* 已退役，不再安装。
        production = target / ".codex" / "skills" / "workflow-code-generation"
        self.assertTrue(production.is_symlink())
        self.assertFalse(
            (target / ".codex" / "skills" / "opsx-code-generation").exists()
        )
        self.assertTrue(
            (target / ".codex" / "scripts" / "validate_change.py").is_symlink()
        )

    def test_shared_project_skills_are_installed_for_both_profiles(self) -> None:
        for profile in ("production", "tooling"):
            with self.subTest(profile=profile):
                operations = installer.build_operations(REPO_ROOT, profile, set())
                targets = {
                    operation.relative_target.as_posix() for operation in operations
                }
                for client in installer.CLIENT_DIRS:
                    self.assertIn(f"{client}/agents/independent-acceptor.md", targets)
                    self.assertIn("independent-acceptor.md", installer.MANAGED_AGENT_FILES)
                    self.assertIn(
                        f"{client}/skills/bp-cli-tool-design",
                        targets,
                    )
                    self.assertIn(
                        f"{client}/skills/project-init",
                        targets,
                    )
                    self.assertIn(
                        f"{client}/skills/project-knowledge",
                        targets,
                    )
                    self.assertIn(
                        f"{client}/commands/project-init.md",
                        targets,
                    )

    def test_both_profiles_install_identical_assets_except_validator(self) -> None:
        # change 2046：两 Profile 安装内容等价（除 validate_change.py 仅 Production）。
        production_ops = installer.build_operations(REPO_ROOT, "production", set())
        tooling_ops = installer.build_operations(REPO_ROOT, "tooling", set())
        production_targets = {
            operation.relative_target.as_posix() for operation in production_ops
        }
        tooling_targets = {
            operation.relative_target.as_posix() for operation in tooling_ops
        }
        self.assertEqual(
            production_targets - tooling_targets,
            {
                ".codex/scripts/validate_change.py",
                ".claude/scripts/validate_change.py",
            },
        )
        self.assertEqual(tooling_targets - production_targets, set())

    def test_legacy_project_init_pack_is_safe_for_production(self) -> None:
        operations = installer.build_operations(
            REPO_ROOT,
            "production",
            {"project-init"},
        )
        targets = [operation.relative_target for operation in operations]
        self.assertEqual(len(targets), len(set(targets)))

    def test_source_content_change_is_immediately_visible(self) -> None:
        self._require_symlinks()
        source = _copy_source(self.root)
        target = self.root / "target"
        target.mkdir()
        installer.install(
            source,
            target,
            "tooling",
            set(),
            registry_path=self.registry,
        )
        source_file = source / "commands" / "code-generation.md"
        linked_file = target / ".codex" / "commands" / "code-generation.md"
        original = source_file.read_text(encoding="utf-8")
        source_file.write_text(original + "\nvisible-update\n", encoding="utf-8")
        self.assertIn("visible-update", linked_file.read_text(encoding="utf-8"))

    def test_manifest_and_registry_record_selection(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target, packs={"telemetry"})
        manifest = json.loads(
            (target / installer.MANIFEST_PATH).read_text(encoding="utf-8")
        )
        registry = json.loads(self.registry.read_text(encoding="utf-8"))
        self.assertEqual(3, manifest["schema_version"])
        self.assertEqual(str(REPO_ROOT.resolve()), manifest["source"])
        self.assertEqual(["telemetry"], manifest["packs"])
        self.assertTrue(manifest["links"])
        self.assertEqual([], manifest["extensions"])
        self.assertEqual(str(target.absolute()), registry["installations"][0]["target"])

    def test_v3_manifest_allows_leaf_link_during_validation(self) -> None:
        target = self.root / "target"
        target.mkdir()
        manifest = {
            "schema_version": installer.MANIFEST_SCHEMA_VERSION,
            "framework_version": installer.FRAMEWORK_VERSION,
            "source": str(REPO_ROOT.resolve()),
            "profile": "tooling",
            "packs": [],
            "extensions": [],
            "links": [
                {
                    "path": ".codex/commands/code-generation.md",
                    "source": str(
                        (REPO_ROOT / "commands" / "code-generation.md").resolve()
                    ),
                    "type": "file",
                }
            ],
        }
        installer._write_manifest(target, manifest)
        with mock.patch.object(
            installer, "_safe_target", wraps=installer._safe_target
        ) as safe_target:
            self.assertEqual(manifest, installer._load_manifest(target))
        safe_target.assert_any_call(
            target,
            ".codex/commands/code-generation.md",
            allow_leaf_link=True,
        )

    def test_extension_links_refresh_and_uninstall_lifecycle(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        for client in installer.CLIENT_DIRS:
            self.assertTrue(
                (target / client / "skills" / "std-company-python").is_symlink()
            )
        state_path = (
            target
            / installer.EXTENSIONS_DIR
            / "company-standards.json"
        )
        self.assertTrue(state_path.is_file())
        manifest = json.loads(
            (target / installer.MANIFEST_PATH).read_text(encoding="utf-8")
        )
        descriptor = manifest["extensions"][0]
        self.assertEqual("company-standards", descriptor["name"])
        self.assertEqual(str(extension.resolve()), descriptor["source"])
        self.assertEqual(
            installer._hash(extension / installer.EXTENSION_MANIFEST_NAME),
            descriptor["manifest_sha256"],
        )
        registry = json.loads(self.registry.read_text(encoding="utf-8"))
        self.assertEqual(
            [str(extension.resolve())],
            registry["installations"][0]["extensions"],
        )
        installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        self.assertTrue(
            (target / ".codex" / "skills" / "std-company-python").is_symlink()
        )
        installer.uninstall(REPO_ROOT, target, registry_path=self.registry)
        self.assertFalse(
            os.path.lexists(target / ".codex" / "skills" / "std-company-python")
        )
        self.assertFalse(state_path.exists())

    def test_reinstall_inherits_registered_extensions_without_option(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        overlay = installer._load_extension(extension)
        installer._write_manifest(
            target,
            {
                "schema_version": installer.MANIFEST_SCHEMA_VERSION,
                "framework_version": installer.FRAMEWORK_VERSION,
                "source": str(REPO_ROOT.resolve()),
                "profile": "tooling",
                "packs": [],
                "links": [],
                "extensions": [installer._extension_descriptor(overlay)],
            },
        )
        with mock.patch.object(
            installer, "_load_extension_states", return_value={}
        ), mock.patch.object(installer, "_load_extensions", return_value=[]) as load:
            installer.install(
                REPO_ROOT,
                target,
                "tooling",
                set(),
                dry_run=True,
                registry_path=self.registry,
            )
        load.assert_called_once_with([extension.resolve()])

    def test_injected_state_must_match_manifest_descriptor_and_source(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        injected_root = extension / "skills" / "std-injected"
        injected_root.mkdir()
        (injected_root / "SKILL.md").write_text("# Injected\n", encoding="utf-8")
        overlay = installer._load_extension(extension)
        manifest = {
            "schema_version": installer.MANIFEST_SCHEMA_VERSION,
            "framework_version": installer.FRAMEWORK_VERSION,
            "source": str(REPO_ROOT.resolve()),
            "profile": "tooling",
            "packs": [],
            "links": [],
            "extensions": [installer._extension_descriptor(overlay)],
        }
        installer._write_manifest(target, manifest)
        injected_skills = [
            {
                "name": "std-injected",
                "path": "skills/std-injected",
                "files": [".py"],
            }
        ]
        installer._write_json(
            target / installer.EXTENSIONS_DIR / "company-standards.json",
            {
                "schema_version": installer.EXTENSION_SCHEMA_VERSION,
                "name": "company-standards",
                "source": str(extension.resolve()),
                "manifest_sha256": overlay.manifest_hash,
                "skills": injected_skills,
                "links": installer._extension_link_entries(
                    extension.resolve(), injected_skills
                ),
            },
        )
        with self.assertRaisesRegex(ValueError, "does not match manifest links"):
            installer._load_extension_states(target, manifest)

    def test_validate_extensions_cli_is_read_only(self) -> None:
        target = self.root / "target"
        target.mkdir()
        manifest = {
            "schema_version": installer.MANIFEST_SCHEMA_VERSION,
            "framework_version": installer.FRAMEWORK_VERSION,
            "source": str(REPO_ROOT.resolve()),
            "profile": "tooling",
            "packs": [],
            "links": [],
            "extensions": [],
        }
        installer._write_manifest(target, manifest)
        manifest_path = target / installer.MANIFEST_PATH
        original = manifest_path.read_bytes()
        with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
            self.assertEqual(
                0,
                installer.main(
                    [
                        "--validate-extensions",
                        str(target),
                        "--registry",
                        str(self.registry),
                    ]
                ),
            )
        self.assertEqual(
            {"schema_version": 1, "extensions": []},
            json.loads(stdout.getvalue()),
        )
        self.assertEqual(original, manifest_path.read_bytes())
        self.assertFalse(self.registry.exists())

    def test_validate_extensions_rejects_missing_or_tampered_links(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        overlay = installer._load_extension(extension)
        manifest = {
            "schema_version": installer.MANIFEST_SCHEMA_VERSION,
            "framework_version": installer.FRAMEWORK_VERSION,
            "source": str(REPO_ROOT.resolve()),
            "profile": "tooling",
            "packs": [],
            "links": [],
            "extensions": [installer._extension_descriptor(overlay)],
        }
        installer._write_manifest(target, manifest)
        installer._write_json(
            target / installer.EXTENSIONS_DIR / "company-standards.json",
            installer._extension_state(overlay),
        )
        with self.assertRaisesRegex(FileNotFoundError, "link is missing"):
            installer.validate_extensions(target)
        with mock.patch.object(installer.os.path, "lexists", return_value=True), mock.patch.object(
            installer, "_expected_link", return_value=False
        ):
            with self.assertRaisesRegex(FileExistsError, "changed or replaced"):
                installer.validate_extensions(target)

    def test_validate_extensions_rejects_manifest_from_another_source(self) -> None:
        target = self.root / "target"
        target.mkdir()
        installer._write_manifest(
            target,
            {
                "schema_version": installer.MANIFEST_SCHEMA_VERSION,
                "framework_version": installer.FRAMEWORK_VERSION,
                "source": str((self.root / "untrusted-framework").absolute()),
                "profile": "tooling",
                "packs": [],
                "links": [],
                "extensions": [],
            },
        )
        with self.assertRaisesRegex(ValueError, "does not match this installer"):
            installer.validate_extensions(target)

    def test_extension_rejects_invalid_path_without_target_changes(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension(skill_path="../outside")
        with self.assertRaisesRegex(ValueError, "safe relative POSIX"):
            self._install(target, extension_sources=[extension])
        self.assertEqual([], list(target.iterdir()))
        self.assertFalse(self.registry.exists())

    def test_extension_rejects_core_skill_conflict_without_target_changes(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension(skill_name="std-python")
        with self.assertRaisesRegex(ValueError, "conflicts with a core skill"):
            self._install(target, extension_sources=[extension])
        self.assertEqual([], list(target.iterdir()))

    def test_tampered_extension_link_blocks_reinstall_and_uninstall(self) -> None:
        target = self.root / "target"
        target.mkdir()
        extension = self._create_extension()
        self._install(target, extension_sources=[extension])
        managed = target / ".codex" / "skills" / "std-company-python"
        managed.unlink()
        managed.symlink_to(REPO_ROOT / "README.md")
        with self.assertRaisesRegex(FileExistsError, "Managed Overlay link"):
            self._install(target, extension_sources=[extension])
        with self.assertRaisesRegex(FileExistsError, "Managed Overlay link"):
            installer.uninstall(REPO_ROOT, target, registry_path=self.registry)

    def test_profile_switch_requires_explicit_flag(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target, "production")
        with self.assertRaisesRegex(ValueError, "different profile"):
            installer.install(
                REPO_ROOT,
                target,
                "tooling",
                set(),
                registry_path=self.registry,
            )
        self._install(target, "tooling", switch_profile=True)
        self.assertFalse(
            os.path.lexists(target / ".codex" / "skills" / "opsx-code-generation")
        )

    def test_tampered_link_blocks_reinstall_even_with_force(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target)
        managed = target / ".codex" / "commands" / "code-generation.md"
        managed.unlink()
        managed.symlink_to(REPO_ROOT / "README.md")
        with self.assertRaisesRegex(FileExistsError, "changed or replaced"):
            installer.install(
                REPO_ROOT,
                target,
                "tooling",
                set(),
                force=True,
                registry_path=self.registry,
            )

    def test_broken_managed_link_can_be_repaired(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target)
        managed = target / ".codex" / "commands" / "code-generation.md"
        source = REPO_ROOT / "commands" / "code-generation.md"
        managed.unlink()
        missing = self.root / "missing"
        managed.symlink_to(missing)
        with self.assertRaisesRegex(FileExistsError, "changed or replaced"):
            installer.install(
                REPO_ROOT,
                target,
                "tooling",
                set(),
                registry_path=self.registry,
            )
        managed.unlink()
        managed.symlink_to(source)
        self._install(target)
        self.assertTrue(managed.is_symlink())

    def test_unmanaged_leaf_link_is_refused_but_managed_leaf_is_allowed(self) -> None:
        target = self.root / "target"
        target.mkdir()
        command = target / ".codex" / "commands" / "code-generation.md"
        command.parent.mkdir(parents=True)
        self._require_symlinks()
        command.symlink_to(REPO_ROOT / "README.md")
        with self.assertRaisesRegex(FileExistsError, "unmanaged target"):
            installer.install(
                REPO_ROOT,
                target,
                "tooling",
                set(),
                registry_path=self.registry,
            )

    def test_ancestor_link_is_rejected(self) -> None:
        self._require_symlinks()
        target = self.root / "target"
        outside = self.root / "outside"
        target.mkdir()
        outside.mkdir()
        codex = target / ".codex"
        codex.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "link or junction"):
            installer.install(
                REPO_ROOT,
                target,
                "tooling",
                set(),
                registry_path=self.registry,
            )

    def test_link_permission_failure_is_explicit_and_does_not_copy(self) -> None:
        target = self.root / "target"
        target.mkdir()
        with mock.patch.object(Path, "symlink_to", side_effect=OSError("denied")):
            with self.assertRaisesRegex(OSError, "No files were copied"):
                installer.install(
                    REPO_ROOT,
                    target,
                    "tooling",
                    set(),
                    registry_path=self.registry,
                )
        self.assertFalse((target / installer.MANIFEST_PATH).exists())
        self.assertFalse(self.registry.exists())

    def test_create_failure_restores_previous_links_and_manifest(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target)
        manifest_path = target / installer.MANIFEST_PATH
        original_manifest = manifest_path.read_bytes()
        managed = target / ".codex" / "commands" / "code-generation.md"
        original_target = _readlink_target(managed)
        real_create = installer._create_link
        calls = 0

        def fail_second_create(operation, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated link failure")
            real_create(operation, destination)

        with mock.patch.object(
            installer, "_create_link", side_effect=fail_second_create
        ):
            with self.assertRaisesRegex(OSError, "simulated link failure"):
                installer.install(
                    REPO_ROOT,
                    target,
                    "tooling",
                    set(),
                    registry_path=self.registry,
                )
        self.assertEqual(original_manifest, manifest_path.read_bytes())
        self.assertEqual(original_target, _readlink_target(managed))

    def test_rollback_restores_files_when_link_restore_fails(self) -> None:
        target = self.root / "target"
        backup = self.root / "backup"
        state = ".agentic-framework/extensions/company-standards.json"
        link = ".codex/skills/std-company-python"
        (backup / state).parent.mkdir(parents=True)
        (backup / state).write_text("original", encoding="utf-8")
        (target / state).parent.mkdir(parents=True)
        (target / state).write_text("new", encoding="utf-8")
        snapshot = {
            link: ("directory_link", str(self.root / "overlay")),
            state: ("file", None),
        }
        with mock.patch.object(Path, "symlink_to", side_effect=OSError("denied")):
            with self.assertRaisesRegex(
                OSError, "simulated failure; rollback incomplete.*std-company-python"
            ):
                installer._restore_snapshot(
                    target,
                    {link, state},
                    backup,
                    snapshot,
                    OSError("simulated failure"),
                )
        self.assertEqual("original", (target / state).read_text(encoding="utf-8"))

    def test_v1_skill_tree_create_failure_restores_copied_tree(self) -> None:
        self._require_symlinks()
        target = self.root / "target"
        skill_name = "bp-architecture-design"
        source_skill = REPO_ROOT / "skills" / skill_name
        copied_skill = target / ".codex" / "skills" / skill_name
        shutil.copytree(source_skill, copied_skill)
        files = [
            {
                "path": child.relative_to(target).as_posix(),
                "sha256": installer._hash(child),
            }
            for child in installer._tree_files(copied_skill)
        ]
        manifest_path = target / installer.MANIFEST_PATH
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "framework_version": "legacy",
                    "profile": "tooling",
                    "packs": [],
                    "files": files,
                }
            ),
            encoding="utf-8",
        )
        original_manifest = manifest_path.read_bytes()
        original_files = {
            item["path"]: (target / item["path"]).read_bytes() for item in files
        }
        real_create = installer._create_link
        calls = 0

        def fail_second_create(operation, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated v1 upgrade failure")
            real_create(operation, destination)

        with mock.patch.object(
            installer, "_create_link", side_effect=fail_second_create
        ):
            with self.assertRaisesRegex(OSError, "simulated v1 upgrade failure"):
                installer.install(
                    REPO_ROOT,
                    target,
                    "tooling",
                    set(),
                    registry_path=self.registry,
                )
        self.assertFalse(copied_skill.is_symlink())
        self.assertEqual(original_manifest, manifest_path.read_bytes())
        for relative, content in original_files.items():
            self.assertEqual(content, (target / relative).read_bytes())

    def test_broken_directory_link_rollback_uses_manifest_type(self) -> None:
        self._require_symlinks()
        target = self.root / "target"
        target.mkdir()
        relative = ".codex/skills/bp-architecture-design"
        managed = target / Path(relative)
        managed.parent.mkdir(parents=True)
        missing_source = self.root / "missing-skill-directory"
        managed.symlink_to(missing_source, target_is_directory=True)
        manifest_path = target / installer.MANIFEST_PATH
        manifest_path.parent.mkdir(parents=True)
        manifest = {
            "schema_version": 2,
            "framework_version": installer.FRAMEWORK_VERSION,
            "source": str(REPO_ROOT.resolve()),
            "profile": "tooling",
            "packs": [],
            "links": [
                {
                    "path": relative,
                    "source": str(missing_source.absolute()),
                    "type": "directory",
                }
            ],
        }
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        real_create = installer._create_link
        calls = 0

        def fail_second_create(operation, destination):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated broken-directory rollback")
            real_create(operation, destination)

        with mock.patch.object(
            installer, "_create_link", side_effect=fail_second_create
        ):
            with self.assertRaisesRegex(OSError, "simulated broken-directory rollback"):
                installer.install(
                    REPO_ROOT,
                    target,
                    "tooling",
                    set(),
                    registry_path=self.registry,
                )
        self.assertTrue(managed.is_symlink())
        link_target = os.readlink(managed)
        # Windows readlink includes the extended-length prefix for local paths.
        if os.name == "nt" and link_target.startswith("\\\\?\\"):
            link_target = link_target[4:]
        self.assertEqual(missing_source.resolve(), Path(link_target).resolve())
        self.assertFalse(managed.exists())
        missing_source.mkdir()
        self.assertTrue(managed.is_dir())

    def test_uninstall_removes_links_not_source_or_project_files(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target)
        project_file = target / ".codex" / "commands" / "project-owned.md"
        project_file.write_text("keep", encoding="utf-8")
        source_file = REPO_ROOT / "commands" / "code-generation.md"
        installer.uninstall(REPO_ROOT, target, registry_path=self.registry)
        self.assertTrue(source_file.exists())
        self.assertEqual("keep", project_file.read_text(encoding="utf-8"))
        self.assertFalse((target / installer.MANIFEST_PATH).exists())
        registry = json.loads(self.registry.read_text(encoding="utf-8"))
        self.assertEqual([], registry["installations"])

    def test_v1_manifest_is_upgraded_to_links(self) -> None:
        self._require_symlinks()
        target = self.root / "target"
        copied = target / ".codex" / "commands" / "code-generation.md"
        copied.parent.mkdir(parents=True)
        shutil.copy2(REPO_ROOT / "commands" / "code-generation.md", copied)
        manifest_path = target / installer.MANIFEST_PATH
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "framework_version": "legacy",
                    "profile": "tooling",
                    "packs": [],
                    "files": [
                        {
                            "path": ".codex/commands/code-generation.md",
                            "sha256": installer._hash(copied),
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        installer.install(
            REPO_ROOT,
            target,
            "tooling",
            set(),
            registry_path=self.registry,
        )
        self.assertTrue(copied.is_symlink())
        upgraded = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(installer.MANIFEST_SCHEMA_VERSION, upgraded["schema_version"])

    def test_v1_manifest_can_be_uninstalled_without_source(self) -> None:
        target = self.root / "target"
        copied = target / ".codex" / "commands" / "code-generation.md"
        copied.parent.mkdir(parents=True)
        copied.write_text("legacy", encoding="utf-8")
        manifest_path = target / installer.MANIFEST_PATH
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "framework_version": "legacy",
                    "profile": "tooling",
                    "packs": [],
                    "files": [
                        {
                            "path": ".codex/commands/code-generation.md",
                            "sha256": installer._hash(copied),
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        installer.uninstall(
            self.root / "missing-source",
            target,
            registry_path=self.registry,
        )
        self.assertFalse(copied.exists())

    def test_forged_manifest_cannot_remove_project_readme(self) -> None:
        target = self.root / "target"
        target.mkdir()
        readme = target / "README.md"
        readme.write_text("project", encoding="utf-8")
        manifest_path = target / installer.MANIFEST_PATH
        manifest_path.parent.mkdir(parents=True)
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 2,
                    "framework_version": installer.FRAMEWORK_VERSION,
                    "source": str(REPO_ROOT.resolve()),
                    "profile": "tooling",
                    "packs": [],
                    "links": [
                        {
                            "path": "README.md",
                            "source": str(readme.absolute()),
                            "type": "file",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "unmanaged path"):
            installer.uninstall(REPO_ROOT, target, registry_path=self.registry)
        self.assertEqual("project", readme.read_text(encoding="utf-8"))

    def test_registry_paths_are_case_normalized_for_matching(self) -> None:
        target = self.root / "target"
        target.mkdir()
        duplicate_registry = {
            "schema_version": 1,
            "installations": [
                {
                    "source": str(REPO_ROOT.resolve()),
                    "target": str(target.absolute()),
                    "profile": "tooling",
                    "packs": [],
                },
                {
                    "source": str(REPO_ROOT.resolve()),
                    "target": str(target.absolute()).upper(),
                    "profile": "tooling",
                    "packs": [],
                },
            ],
        }
        installer._write_json(self.registry, duplicate_registry)
        with mock.patch.object(
            installer.os.path,
            "normcase",
            side_effect=lambda value: value.casefold(),
        ):
            with self.assertRaisesRegex(ValueError, "duplicate installation"):
                installer._load_registry(self.registry)

        manifest = {
            "schema_version": installer.MANIFEST_SCHEMA_VERSION,
            "framework_version": installer.FRAMEWORK_VERSION,
            "source": str(REPO_ROOT.resolve()).upper(),
            "profile": "tooling",
            "packs": [],
            "links": [],
            "extensions": [],
        }
        installer._write_manifest(target, manifest)
        registry = {
            "schema_version": 1,
            "installations": [
                {
                    "source": str(REPO_ROOT.resolve()).upper(),
                    "target": str(target.absolute()),
                    "profile": "tooling",
                    "packs": [],
                }
            ],
        }
        installer._write_json(self.registry, registry)
        with mock.patch.object(
            installer.os.path,
            "normcase",
            side_effect=lambda value: value.casefold(),
        ), mock.patch.object(installer, "install") as install:
            installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        install.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Windows Junction regression test")
    def test_install_rejects_managed_path_through_junction(self) -> None:
        target = self.root / "target"
        outside = self.root / "outside"
        target.mkdir()
        outside.mkdir()
        commands = target / ".codex" / "commands"
        commands.parent.mkdir(parents=True)
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(commands), str(outside)],
            check=False,
            capture_output=True,
            text=True,
            encoding=locale.getencoding(),
            errors="replace",
        )
        if result.returncode != 0:
            self.skipTest(f"Junction creation failed: {result.stderr}")
        try:
            with self.assertRaisesRegex(ValueError, "link or junction"):
                installer.install(
                    REPO_ROOT,
                    target,
                    "tooling",
                    set(),
                    registry_path=self.registry,
                )
            self.assertEqual([], list(outside.iterdir()))
        finally:
            commands.rmdir()

    def test_refresh_all_refreshes_two_confirmed_targets(self) -> None:
        first = self.root / "first"
        second = self.root / "second"
        first.mkdir()
        second.mkdir()
        self._install(first)
        self._install(second, packs={"telemetry"})
        with mock.patch.object(installer, "install", wraps=installer.install) as call:
            installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        self.assertEqual(2, call.call_count)
        self.assertTrue(
            (
                second
                / ".agentic-framework"
                / "packs"
                / "telemetry"
                / "analyze_session_metrics.py"
            ).is_symlink()
        )

    def test_refresh_all_removes_retired_link(self) -> None:
        target = self.root / "target"
        target.mkdir()
        self._install(target)
        retired = target / ".codex" / "skills" / "bp-coding-best-practices"
        self.assertTrue(retired.is_symlink())
        selected = installer.CORE_SKILLS - {"bp-coding-best-practices"}
        with mock.patch.object(installer, "CORE_SKILLS", selected):
            installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        self.assertFalse(os.path.lexists(retired))

    def test_refresh_all_does_not_blindly_install_stale_target(self) -> None:
        target = self.root / "target"
        target.mkdir()
        registry = {
            "schema_version": 1,
            "installations": [
                {
                    "source": str(REPO_ROOT.resolve()),
                    "target": str(target.absolute()),
                    "profile": "tooling",
                    "packs": [],
                }
            ],
        }
        installer._write_json(self.registry, registry)
        with self.assertRaisesRegex(RuntimeError, "does not confirm"):
            installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        self.assertEqual([], list(target.iterdir()))

    def test_dry_run_writes_nothing(self) -> None:
        target = self.root / "target"
        target.mkdir()
        installer.install(
            REPO_ROOT,
            target,
            "production",
            set(),
            dry_run=True,
            registry_path=self.registry,
        )
        self.assertEqual([], list(target.iterdir()))
        self.assertFalse(self.registry.exists())

    def test_parse_refresh_all_does_not_require_target(self) -> None:
        args = installer.parse_args(["--refresh-all"])
        self.assertTrue(args.refresh_all)
        self.assertIsNone(args.target_dir)

    def test_installed_verify_entry_runs_native_v2_in_isolated_project(self) -> None:
        """change 2048 Task 16：隔离安装后，新 v2 Verify 入口可从安装链接真实运行。"""
        self._require_symlinks()
        source = _copy_source(self.root)
        target = self.root / "target"
        target.mkdir()
        installer.install(
            source, target, "tooling", set(), registry_path=self.registry
        )
        project = self.root / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-q", "."], cwd=str(project), check=True)
        subprocess.run(
            ["git", "config", "user.email", "t@t"], cwd=str(project), check=True
        )
        subprocess.run(
            ["git", "config", "user.name", "t"], cwd=str(project), check=True
        )
        (project / "code.py").write_text("print('v1')\n", encoding="utf-8")
        (project / "verify.config.json").write_text(
            '{"checks": [{"name": "ok", "type": "exit_code", '
            '"command": "python -c \\"print(1)\\""}]}',
            encoding="utf-8",
        )
        subprocess.run(["git", "add", "."], cwd=str(project), check=True)
        subprocess.run(
            ["git", "commit", "-qm", "base"], cwd=str(project), check=True
        )
        linked_verify = (
            target / ".claude" / "skills" / "workflow-verification" / "scripts"
            / "verify.py"
        )
        self.assertTrue(linked_verify.is_file())
        report = project / ".agentic-framework" / "verify" / "report.json"
        result = subprocess.run(
            [
                sys.executable,
                str(linked_verify),
                "--report",
                str(report),
                "--spec-drift-reason",
                "安装验证：无代码变更",
            ],
            cwd=str(project),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=180,
        )
        self.assertEqual(0, result.returncode, result.stderr[-500:])
        payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(2, payload["schema_version"])
        self.assertTrue(payload["subject_id"].startswith("sha256:"))
        self.assertEqual("PASS", payload["verdict"])
        # Native v2 合同校验器同样经安装根可达（链接解析回受信框架根）。
        verdict_schema = (
            source / "schemas" / "native" / "native-delivery-verdict.schema.json"
        )
        self.assertTrue(verdict_schema.is_file())

    def test_refresh_preserves_user_files_and_existing_runs(self) -> None:
        """change 2048 Task 16：刷新安装不覆盖用户预存文件、不降级既有 Run。"""
        self._require_symlinks()
        source = _copy_source(self.root)
        target = self.root / "target"
        target.mkdir()
        installer.install(
            source, target, "tooling", set(), registry_path=self.registry
        )
        user_note = target / "USER-NOTE.md"
        user_note.write_text("user content\n", encoding="utf-8")
        run_dir = (
            target / ".agentic-framework" / "runs" / "2048-existing-run"
        )
        run_dir.mkdir(parents=True)
        (run_dir / "run-context.json").write_text(
            '{"schema_version": 1}', encoding="utf-8"
        )
        installer.install(
            source, target, "tooling", set(), registry_path=self.registry
        )
        self.assertEqual(
            "user content\n", user_note.read_text(encoding="utf-8")
        )
        manifest = json.loads(
            (target / ".agentic-framework" / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual("tooling", manifest["profile"])
        self.assertEqual(
            '{"schema_version": 1}',
            (run_dir / "run-context.json").read_text(encoding="utf-8"),
        )


class PackSelectionTest(unittest.TestCase):
    """Exercise selection persistence independently of OS symlink privileges."""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.target = self.root / "project"
        self.target.mkdir()
        self.registry = self.root / "registry.json"
        self.operations = mock.patch.object(
            installer, "build_operations", return_value=[]
        )
        self.operations.start()
        self.addCleanup(self.operations.stop)
        self.addCleanup(self.temporary.cleanup)

    def install(self, packs=None, **kwargs) -> dict:
        installer.install(
            REPO_ROOT,
            self.target,
            "tooling",
            packs or set(),
            registry_path=self.registry,
            **kwargs,
        )
        return installer._load_manifest(self.target)

    def test_new_core_then_add_inherit_and_explicit_remove(self) -> None:
        manifest = self.install()
        self.assertEqual([], manifest["packs"])
        self.assertEqual(1, manifest["pack_selection_version"])
        self.install({"runtime", "frontend"})
        self.assertEqual(["frontend", "runtime"], self.install()["packs"])
        self.assertEqual(
            ["frontend", "open-code-review"],
            self.install({"open-code-review"}, without_packs={"runtime"})[
                "packs"
            ],
        )
        self.assertEqual(
            ["frontend", "open-code-review"], self.install()["packs"]
        )
        entry = installer._load_registry(self.registry)["installations"][0]
        self.assertEqual(self.install()["packs"], entry["packs"])

    def test_legacy_migrates_once_and_disabled_pack_stays_disabled_on_refresh(
        self,
    ) -> None:
        manifest = self.install({"telemetry"})
        del manifest["pack_selection_version"]
        installer._write_manifest(self.target, manifest)
        installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        manifest = installer._load_manifest(self.target)
        self.assertEqual(
            ["knowledge-advanced", "runtime", "telemetry"], manifest["packs"]
        )
        self.install(without_packs={"runtime", "knowledge-advanced"})
        installer.refresh_all(REPO_ROOT, registry_path=self.registry)
        self.assertEqual(
            ["telemetry"], installer._load_manifest(self.target)["packs"]
        )
        self.assertEqual(
            ["telemetry"],
            installer._load_registry(self.registry)["installations"][0][
                "packs"
            ],
        )

    def test_conflicting_selection_fails_without_writes(self) -> None:
        original = self.install()
        with self.assertRaisesRegex(ValueError, "both"):
            self.install({"runtime"}, without_packs={"runtime"})
        self.assertEqual(original, installer._load_manifest(self.target))

    def test_invalid_marker_fails_without_writes(self) -> None:
        manifest = self.install()
        manifest["pack_selection_version"] = 99
        installer._write_manifest(self.target, manifest)
        before = (self.target / installer.MANIFEST_PATH).read_bytes()
        with self.assertRaises(ValueError):
            self.install()
        self.assertEqual(
            before, (self.target / installer.MANIFEST_PATH).read_bytes()
        )

    def test_show_packs_is_read_only_and_rejects_mutating_options(self) -> None:
        self.install({"runtime"})
        before = (self.target / installer.MANIFEST_PATH).read_bytes()
        output = io.StringIO()
        with mock.patch("sys.stdout", output):
            self.assertEqual(
                0, installer.main(["--show-packs", str(self.target)])
            )
        self.assertEqual(["runtime"], json.loads(output.getvalue())["enabled"])
        self.assertEqual(
            before, (self.target / installer.MANIFEST_PATH).read_bytes()
        )
        with self.assertRaises(ValueError):
            installer.main(
                ["--show-packs", str(self.target), "--without", "runtime"]
            )

    def test_pack_flags_are_additive_and_explicit_removal_is_parsed(
        self,
    ) -> None:
        args = installer.parse_args(
            [
                str(self.target),
                "--profile",
                "tooling",
                "--with",
                "runtime",
                "--without",
                "knowledge-advanced",
            ]
        )
        self.assertEqual(["runtime"], args.packs)
        self.assertEqual(["knowledge-advanced"], args.without_packs)

    def test_pack_metadata_uses_existing_installation_selection(self) -> None:
        self.assertEqual(
            installer.PACK_SKILLS.keys(), installer.framework_packs.KNOWN_PACKS
        )
        core, _ = installer._selected_names("tooling", set())
        for name in ("frontend", "open-code-review"):
            selected, _ = installer._selected_names("tooling", {name})
            self.assertGreater(len(selected), len(core))
        selected, _ = installer._selected_names(
            "tooling", {"runtime", "knowledge-advanced"}
        )
        self.assertEqual(core, selected)


if __name__ == "__main__":
    unittest.main()
