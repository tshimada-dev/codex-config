import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import audit_skill_promotion as audit


class FixtureIsolationTest(unittest.TestCase):
    def test_caller_git_overrides_are_ignored_then_restored(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            invalid = root / "caller-config"
            invalid.write_bytes(b"invalid git config [\n")
            caller = {
                "GIT_DIR": str(root / "caller.git"), "GIT_WORK_TREE": str(root),
                "GIT_INDEX_FILE": str(root / "caller-index"), "GIT_OBJECT_DIRECTORY": str(root / "objects"),
                "GIT_CONFIG_GLOBAL": str(invalid), "GIT_CONFIG_SYSTEM": str(invalid),
                "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath",
                "GIT_CONFIG_VALUE_0": str(root / "caller-hooks"),
            }
            with mock.patch.dict(os.environ, caller):
                probe = AuditSkillPromotionTest("test_snapshot_ignores_runtime_noise")
                result = probe.run()
                self.assertTrue(result.wasSuccessful(), result.errors + result.failures)
                self.assertEqual(caller, {name: os.environ.get(name) for name in caller})
            self.assertEqual([invalid], list(root.iterdir()))
            self.assertEqual(b"invalid git config [\n", invalid.read_bytes())


class AuditSkillPromotionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        # Isolate all Git subprocesses, including the audit CLI and PowerShell installer.
        # Register cleanup before init so even a failing setUp restores the caller.
        empty = self.base / "empty"
        empty.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(
            GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(empty / "global"),
            GIT_ATTR_NOSYSTEM="1", GIT_TEMPLATE_DIR=str(empty),
            GIT_CEILING_DIRECTORIES=str(self.base), GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=str(empty),
            HOME=str(self.base), XDG_CONFIG_HOME=str(empty),
        )
        isolated = mock.patch.dict(os.environ, env, clear=True)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.repo = self.base / "codex-config"
        self.codex_home = self.base / ".codex"
        self.old_skill = self.codex_home / "skills" / "local-helper"
        self.skill_name = "codex-local-helper"
        self.repo_skill = self.repo / "skills" / self.skill_name
        self.installed_skill = self.codex_home / "skills" / self.skill_name
        self.old_skill.mkdir(parents=True)
        (self.old_skill / "SKILL.md").write_text("---\nname: local-helper\n---\nold\n", encoding="utf-8")
        (self.old_skill / "scripts").mkdir()
        (self.old_skill / "scripts" / "helper.py").write_text("print('old')\n", encoding="utf-8")
        (self.old_skill / "scripts" / "__pycache__").mkdir()
        (self.old_skill / "scripts" / "__pycache__" / "helper.pyc").write_bytes(b"runtime-noise")

        self.repo_skill.mkdir(parents=True)
        (self.repo_skill / "SKILL.md").write_text(
            "---\nname: codex-local-helper\ndescription: Test fixture.\n---\n# Fixture\n",
            encoding="utf-8",
        )
        (self.repo_skill / "agents").mkdir()
        (self.repo_skill / "agents" / "openai.yaml").write_text(
            'interface:\n  display_name: "Fixture"\n',
            encoding="utf-8",
        )
        self._git("init", "--quiet")
        self._git("config", "core.autocrlf", "false")
        self._git("config", "user.name", "Promotion Test")
        self._git("config", "user.email", "promotion-test@example.invalid")
        self._git("add", ".")
        self._git("commit", "--quiet", "-m", "add promoted skill")
        self.head = self._git("rev-parse", "HEAD").strip()

        shutil.copytree(self.repo_skill, self.installed_skill)
        tracked = [
            f"skills/{self.skill_name}/SKILL.md",
            f"skills/{self.skill_name}/agents/openai.yaml",
        ]
        (self.codex_home / ".codex-config-managed-files").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source_commit": self.head,
                    "managed_files": tracked,
                }
            ),
            encoding="utf-8",
        )
        self.snapshot_path = self.base / "old-skill-snapshot.json"
        audit.write_snapshot(self.old_skill, self.snapshot_path)
        self.manifest = self.codex_home / ".codex-config-managed-files"
        self.digest = audit.sha256(self.snapshot_path)
        manifest = json.loads(self.manifest.read_bytes())
        manifest["skill_snapshots"] = {self.skill_name: self.digest}
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        self.install_args = dict(
            repo_root=self.repo, skill_name=self.skill_name, codex_home=self.codex_home, expected_commit=self.head,
            old_skill_path=self.old_skill, source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
        )

    def _git(self, *args):
        result = subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout

    def test_snapshot_ignores_runtime_noise(self):
        snapshot = audit.snapshot_tree(self.old_skill)
        self.assertEqual(["SKILL.md", "scripts/helper.py"], sorted(snapshot["files"]))

    def test_env_in_skill_and_document_names_is_not_an_env_file(self):
        for name in ("references/env-setup.md", "scripts/check_env.py", "codex-env-check"):
            self.assertFalse(audit.is_sensitive_looking(Path(name)), name)

    def test_snapshot_flags_sensitive_names_without_exposing_contents(self):
        (self.old_skill / ".env").write_text("DO_NOT_REPORT=this-value\n", encoding="utf-8")
        snapshot = audit.snapshot_tree(self.old_skill)
        self.assertEqual([".env"], snapshot["sensitive_paths"])
        serialized = json.dumps(snapshot)
        self.assertNotIn("DO_NOT_REPORT", serialized)
        self.assertNotIn("this-value", serialized)
        output = self.base / "rejected.json"
        with self.assertRaisesRegex(RuntimeError, "sensitive-looking"):
            audit.write_snapshot(self.old_skill, output)
        self.assertFalse(output.exists())

    def test_sensitive_paths_are_never_opened_or_included_in_file_hashes(self):
        paths = [self.old_skill / name for name in (
            ".env.local", "credentials.json", "scripts/cert.PEM", "AUTH.yaml", ".netrc",
            "oauth2.json", "auth.json.bak", "client_secret.json", "access-token.txt",
            ".env~", ".env-backup", "id_ed25519~", "accessToken.json", "clientSecret.json", "apiKey.txt",
            "prod.env", "backup.env.local", "#.env#",
            "cookies.sqlite", "id_ecdsa", ".npmrc", "passwords.csv",
        )]
        for path in paths:
            path.touch()
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            self.assertNotIn(path, paths)
            return original_open(path, *args, **kwargs)

        with mock.patch.object(Path, "open", guarded_open):
            snapshot = audit.snapshot_tree(self.old_skill)
        self.assertEqual(sorted(p.relative_to(self.old_skill).as_posix() for p in paths), snapshot["sensitive_paths"])
        self.assertEqual(["SKILL.md", "scripts/helper.py"], sorted(snapshot["files"]))

    def test_cli_reports_normalized_paths_as_ascii_json_on_cp932(self):
        old = self.old_skill.rename(self.old_skill.with_name("旧技能-🧪"))
        output = self.base / "記録.json"
        raw = subprocess.check_output(
            [sys.executable, "-B", audit.__file__, "snapshot", "--path", f"{old.parent}/{old.name}/",
             "--output", output.as_posix(), "--codex-home", str(self.codex_home)],
            env={**os.environ, "PYTHONIOENCODING": "cp932"},
        )
        result = json.loads(raw.decode("ascii"))
        self.assertEqual(str(old.resolve()), result["root"])
        self.assertEqual(str(output.resolve()), result["output"])

    def test_legacy_manifest_stops_before_changes_and_explains_recovery(self):
        legacy = b"AGENTS.md\nrules/development-workflow.md\n"
        self.manifest.write_bytes(legacy)
        output = self.base / "too-early.json"
        preview = subprocess.run(
            [sys.executable, "-B", audit.__file__, "snapshot", "--path", str(self.old_skill),
             "--output", str(output), "--codex-home", str(self.codex_home)], capture_output=True,
        )
        self.assertNotEqual(0, preview.returncode)
        self.assertIn(b"legacy", preview.stderr)
        self.assertFalse(output.exists())
        with self.assertRaisesRegex(RuntimeError, "legacy.*install.ps1"):
            audit.install_skill(**self.install_args)
        self.assertEqual(legacy, self.manifest.read_bytes())

    def test_sensitive_repo_file_stops_verification_before_git(self):
        (self.repo_skill / "auth.json").touch()
        with mock.patch.object(audit, "run_git", side_effect=AssertionError("unexpected git access")):
            with self.assertRaisesRegex(RuntimeError, "sensitive-looking"):
                audit.verify_installed_skill(repo_root=self.repo, skill_name=self.skill_name, codex_home=self.codex_home, expected_commit=self.head)

    def test_rejects_linked_roots_before_resolving_them(self):
        original_resolve = Path.resolve
        for linked in (self.old_skill, self.repo_skill, self.installed_skill, self.codex_home / "skills"):
            with self.subTest(linked=linked):
                def guarded_resolve(path, *args, **kwargs):
                    self.assertNotIn(linked, [path, *path.parents])
                    return original_resolve(path, *args, **kwargs)

                with mock.patch.object(Path, "is_symlink", lambda path: path == linked), \
                     mock.patch.object(Path, "resolve", guarded_resolve):
                    with self.assertRaisesRegex(RuntimeError, "unsupported link"):
                        audit.verify_promotion(
                            repo_root=self.repo, skill_name=self.skill_name, codex_home=self.codex_home, expected_commit=self.head,
                            old_skill_path=self.old_skill, source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
                        )

    def test_snapshot_rejects_linked_source_root(self):
        with mock.patch.object(Path, "is_symlink", lambda path: path == self.old_skill):
            with self.assertRaisesRegex(RuntimeError, "unsupported link"):
                audit.snapshot_tree(self.old_skill)

    def test_snapshot_rejects_junction_before_descent(self):
        junction = self.old_skill / "scripts"
        original_iterdir = Path.iterdir

        def guarded_iterdir(path):
            self.assertNotEqual(path, junction)
            return original_iterdir(path)

        with mock.patch.object(Path, "is_junction", lambda path: path == junction, create=True), \
             mock.patch.object(Path, "iterdir", guarded_iterdir):
            with self.assertRaisesRegex(RuntimeError, "unsupported link"):
                audit.snapshot_tree(self.old_skill)

    def test_snapshot_refuses_sensitive_output_name(self):
        output = self.base / "auth.json"
        with self.assertRaisesRegex(RuntimeError, "sensitive-looking"):
            audit.write_snapshot(self.old_skill, output)
        self.assertFalse(output.exists())

    def test_verify_promotion_accepts_committed_exact_install_and_unchanged_old_skill(self):
        result = audit.verify_promotion(
            repo_root=self.repo,
            skill_name=self.skill_name,
            codex_home=self.codex_home, expected_commit=self.head,
            old_skill_path=self.old_skill,
            source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
        )
        self.assertTrue(result["ready_for_old_skill_removal"])
        self.assertEqual(self.head, result["source_commit"])
        self.assertEqual(2, result["managed_skill_files"])

    def test_verify_installed_skill_does_not_require_old_skill(self):
        shutil.rmtree(self.old_skill)
        result = audit.verify_installed_skill(
            repo_root=self.repo,
            skill_name=self.skill_name,
            codex_home=self.codex_home, expected_commit=self.head,
        )
        self.assertTrue(result["installed_skill_verified"])
        self.assertEqual(self.head, result["source_commit"])

    def test_verify_promotion_rejects_installed_mismatch(self):
        (self.installed_skill / "SKILL.md").write_text("changed\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "installed skill tree"):
            audit.verify_promotion(
                repo_root=self.repo,
                skill_name=self.skill_name,
                codex_home=self.codex_home, expected_commit=self.head,
                old_skill_path=self.old_skill,
                source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
            )

    def test_verify_promotion_rejects_old_skill_changed_after_snapshot(self):
        (self.old_skill / "new-file.txt").write_text("new\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "old skill changed"):
            audit.verify_promotion(
                repo_root=self.repo,
                skill_name=self.skill_name,
                codex_home=self.codex_home, expected_commit=self.head,
                old_skill_path=self.old_skill,
                source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
            )

    def test_verify_promotion_rejects_sensitive_old_skill_files(self):
        (self.old_skill / "credentials.json").write_text("private\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "sensitive-looking"):
            audit.verify_promotion(
                repo_root=self.repo,
                skill_name=self.skill_name,
                codex_home=self.codex_home, expected_commit=self.head,
                old_skill_path=self.old_skill,
                source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
            )

    def test_verify_promotion_rejects_untracked_repo_skill_file(self):
        (self.repo_skill / "untracked.txt").write_text("untracked\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "fully tracked and committed"):
            audit.verify_promotion(
                repo_root=self.repo,
                skill_name=self.skill_name,
                codex_home=self.codex_home, expected_commit=self.head,
                old_skill_path=self.old_skill,
                source_snapshot_path=self.snapshot_path, source_sha256=self.digest,
            )

    def test_guarded_install_requires_unchanged_approved_state(self):
        target = self.installed_skill / "SKILL.md"
        target.write_bytes(b"previous")
        preview = audit.install_skill(**self.install_args)
        self.assertEqual(["SKILL.md"], preview["overwrite"])
        self.assertEqual(b"previous", target.read_bytes())
        before = self.manifest.read_bytes()
        target.write_bytes(b"new local change")
        with self.assertRaisesRegex(RuntimeError, "approval"):
            audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(b"new local change", target.read_bytes())
        self.assertEqual(before, self.manifest.read_bytes())
        target.write_bytes(b"previous")
        (self.old_skill / "changed").touch()
        with self.assertRaisesRegex(RuntimeError, "old skill changed"):
            audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(b"previous", target.read_bytes())

    def test_cli_preview_absence_cannot_authorize_newly_present_target(self):
        shutil.rmtree(self.installed_skill)
        self.manifest.unlink()
        args = [
            sys.executable, "-B", audit.__file__, "install", "--repo-root", str(self.repo),
            "--skill-name", self.skill_name, "--codex-home", str(self.codex_home),
            "--source-sha256", self.digest,
            "--old-skill-path", str(self.old_skill), "--source-snapshot", str(self.snapshot_path),
        ]
        missing_pin = subprocess.run(args, capture_output=True)
        self.assertNotEqual(0, missing_pin.returncode)
        self.assertIn(b"--expected-commit", missing_pin.stderr)
        args.extend(["--expected-commit", self.head])
        preview = json.loads(subprocess.check_output(args))
        self.assertIsNone(preview["previous"])
        self.installed_skill.mkdir()
        rejected = subprocess.run([*args, "--apply", preview["approval"]], capture_output=True)
        self.assertNotEqual(0, rejected.returncode)
        self.assertIn(b"approval", rejected.stderr)
        self.assertFalse(self.manifest.exists())
        self.assertEqual([], list(self.installed_skill.iterdir()))

    def test_refuses_hardlinks_and_unexpected_files_in_cache_directories(self):
        extra = self.installed_skill / "__pycache__" / "notes.txt"
        extra.parent.mkdir()
        extra.touch()
        with self.assertRaisesRegex(RuntimeError, "unexpected"):
            audit.install_skill(**self.install_args)
        linked = self.old_skill / "linked.txt"
        try:
            linked.hardlink_to(extra)
        except PermissionError:
            # Some Windows sandboxes block link creation. Exercise the same lstat branch.
            info = mock.Mock(st_mode=extra.stat().st_mode, st_nlink=2, st_file_attributes=0)
            with mock.patch.object(Path, "lstat", return_value=info):
                with self.assertRaisesRegex(RuntimeError, "unsupported link"):
                    audit.reject_link(linked)
            return
        with self.assertRaisesRegex(RuntimeError, "unsupported link"):
            audit.snapshot_tree(self.old_skill)

    def test_guarded_install_rejects_manifest_changes_links_and_extras_before_writes(self):
        preview = audit.install_skill(**self.install_args)
        self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
        with self.assertRaisesRegex(RuntimeError, "approval"):
            audit.install_skill(**self.install_args, apply=preview["approval"])
        for linked in (self.manifest, self.installed_skill / "agents", self.snapshot_path):
            with self.subTest(linked=linked), mock.patch.object(Path, "is_symlink", lambda p: p == linked):
                with self.assertRaisesRegex(RuntimeError, "unsupported link"):
                    audit.install_skill(**self.install_args, apply=preview["approval"])
        (self.installed_skill / "mine.txt").touch()
        with self.assertRaisesRegex(RuntimeError, "unexpected"):
            audit.install_skill(**self.install_args)

    def test_guarded_install_pins_commit_and_rejects_hidden_worktree_changes(self):
        preview = audit.install_skill(**self.install_args)
        with self.assertRaisesRegex(RuntimeError, "HEAD"):
            audit.install_skill(**dict(self.install_args, expected_commit="a" * 40), apply=preview["approval"])
        self._git("update-index", "--assume-unchanged", f"skills/{self.skill_name}/SKILL.md")
        (self.repo_skill / "SKILL.md").write_bytes(b"hidden worktree edit")
        with self.assertRaisesRegex(RuntimeError, "committed"):
            audit.install_skill(**self.install_args, apply=preview["approval"])

    def test_guarded_install_uses_git_bytes_preserves_other_provenance_and_rechecks_removal(self):
        shutil.rmtree(self.installed_skill)
        original = {"schema_version": 1, "source_commit": "b" * 40, "managed_files": ["AGENTS.md"]}
        self.manifest.write_text(json.dumps(original), encoding="utf-8")
        self._git("config", "core.autocrlf", "true")
        source = self.repo_skill / "SKILL.md"
        committed = source.read_bytes().replace(b"\r\n", b"\n")
        source.write_bytes(committed.replace(b"\n", b"\r\n"))
        self._git("add", "--renormalize", ".")
        self._git("commit", "--quiet", "--allow-empty", "-m", "normalize text")
        self.install_args["expected_commit"] = self._git("rev-parse", "HEAD").strip()
        preview = audit.install_skill(**self.install_args)
        self.assertFalse(self.installed_skill.exists())
        result = audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertTrue(result["installed_skill_verified"])
        self.assertEqual(committed, (self.installed_skill / "SKILL.md").read_bytes())
        manifest = json.loads(self.manifest.read_bytes())
        self.assertEqual(original["source_commit"], manifest["source_commit"])
        self.assertIn("AGENTS.md", manifest["managed_files"])
        self.assertTrue(audit.verify_promotion(**self.install_args)["ready_for_old_skill_removal"])
        self._git("commit", "--quiet", "--allow-empty", "-m", "later")
        with self.assertRaisesRegex(RuntimeError, "HEAD"):
            audit.verify_promotion(**self.install_args)

    def test_in_place_install_preserves_previous_tree_and_recovers_on_manifest_failure(self):
        target = self.installed_skill / "SKILL.md"
        target.write_bytes(b"previous")
        self.install_args["old_skill_path"] = self.installed_skill
        in_place = self.base / "in-place.json"
        audit.write_snapshot(self.installed_skill, in_place)
        self.install_args.update(source_snapshot_path=in_place, source_sha256=audit.sha256(in_place))
        before = self.manifest.read_bytes()
        preview = audit.install_skill(**self.install_args)
        with mock.patch.object(audit, "write_json", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(before, self.manifest.read_bytes())
        self.assertEqual(b"previous", target.read_bytes())
        result = audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(b"previous", (Path(result["backup"]) / "SKILL.md").read_bytes())
        self.assertEqual((self.repo_skill / "SKILL.md").read_bytes(), target.read_bytes())

    def test_inspection_is_read_only_and_snapshot_is_exclusive_and_pinned(self):
        before = self.snapshot_path.read_bytes()
        contents = set(self.base.rglob("*"))
        subprocess.check_output([sys.executable, "-B", audit.__file__, "inspect", "--path", str(self.old_skill)])
        self.assertEqual(contents, set(self.base.rglob("*")))
        with self.assertRaises(FileExistsError):
            audit.write_snapshot(self.old_skill, self.snapshot_path)
        self.assertEqual(before, self.snapshot_path.read_bytes())
        copy = self.base / "copied.json"
        copy.write_bytes(before)
        with self.assertRaisesRegex(RuntimeError, "snapshot"):
            audit.install_skill(**dict(self.install_args, source_snapshot_path=copy))
        (self.old_skill / "change.txt").touch()
        self.snapshot_path.unlink()
        audit.write_snapshot(self.old_skill, self.snapshot_path)
        with self.assertRaisesRegex(RuntimeError, "snapshot"):
            audit.install_skill(**self.install_args)
        with self.assertRaisesRegex(RuntimeError, "snapshot"):
            audit.verify_promotion(**dict(self.install_args, source_sha256=audit.sha256(self.snapshot_path)))

    def test_removal_rechecks_after_install_verification_and_after_quarantine(self):
        original_verify = audit.verify_installed_skill
        late = self.old_skill / "late"
        def change_source(**kwargs):
            result = original_verify(**kwargs)
            late.touch()
            return result
        with mock.patch.object(audit, "verify_installed_skill", change_source):
            with self.assertRaisesRegex(RuntimeError, "changed"):
                audit.verify_promotion(**self.install_args)
        late.unlink()
        rename = Path.rename
        def change_quarantine(path, destination):
            result = rename(path, destination)
            if path == self.old_skill:
                (destination / "late").touch()
            return result
        with mock.patch.object(Path, "rename", change_quarantine):
            with self.assertRaisesRegex(RuntimeError, "changed"):
                audit.remove_old_skill(**self.install_args, confirm_remove=True)
        self.assertTrue(late.exists())
        self.assertTrue((self.old_skill / "SKILL.md").is_file())
        late.unlink()
        with self.assertRaisesRegex(RuntimeError, "authorization"):
            audit.remove_old_skill(**self.install_args, confirm_remove=False)
        self.assertTrue(self.old_skill.exists())
        audit.remove_old_skill(**self.install_args, confirm_remove=True)
        self.assertFalse(self.old_skill.exists())
        self.assertTrue(self.installed_skill.exists())

    def test_common_lock_covers_preflight_apply_and_verification(self):
        lock = self.codex_home / ".codex-config-install.lock"
        preview = audit.install_skill(**self.install_args)
        lock.write_bytes(b"other")
        with self.assertRaisesRegex(RuntimeError, "lock"):
            audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(b"other", lock.read_bytes())
        lock.unlink()
        original = audit.committed_skill
        def assert_lock(*args):
            self.assertTrue(lock.exists())
            return original(*args)
        with mock.patch.object(audit, "committed_skill", assert_lock):
            audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertFalse(lock.exists())

    @unittest.skipIf(os.name == "nt", "POSIX mode bits")
    def test_executable_mode_is_bound_to_approval_and_verification(self):
        preview = audit.install_skill(**self.install_args)
        target = self.installed_skill / "SKILL.md"
        target.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, "approval"):
            audit.install_skill(**self.install_args, apply=preview["approval"])
        with self.assertRaisesRegex(RuntimeError, "installed skill tree"):
            audit.verify_promotion(**self.install_args)
        (self.repo_skill / "SKILL.md").chmod(0o755)
        self._git("add", ".")
        self._git("commit", "--quiet", "-m", "make executable")
        self.install_args["expected_commit"] = self._git("rev-parse", "HEAD").strip()
        preview = audit.install_skill(**self.install_args)
        audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(0o111, target.stat().st_mode & 0o111)

    def test_declared_text_allows_mixed_endings_but_binary_requires_exact_bytes(self):
        (self.repo / ".gitattributes").write_bytes(b"* text=auto eol=lf\n*.script text eol=crlf\n")
        (self.repo_skill / "mixed.md").write_bytes(b"one\r\ntwo\n")
        (self.repo_skill / "mixed.script").write_bytes(b"one\ntwo\r\n")
        binary = self.repo_skill / "raw.bin"
        binary.write_bytes(b"\0one\ntwo\n")
        self._git("add", ".")
        self._git("commit", "--quiet", "-m", "mixed checkout")
        self.install_args["expected_commit"] = self._git("rev-parse", "HEAD").strip()
        self.assertEqual("", self._git("status", "--porcelain", "--", "skills"))
        preview = audit.install_skill(**self.install_args)
        audit.install_skill(**self.install_args, apply=preview["approval"])
        self.assertEqual(b"one\ntwo\n", (self.installed_skill / "mixed.md").read_bytes())
        self.assertEqual(b"one\r\ntwo\r\n", (self.installed_skill / "mixed.script").read_bytes())
        self._git("update-index", "--assume-unchanged", f"skills/{self.skill_name}/raw.bin")
        binary.write_bytes(b"\0one\r\ntwo\n")
        with self.assertRaisesRegex(RuntimeError, "committed"):
            audit.install_skill(**self.install_args)

    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell required for the normal installer")
    def test_japanese_powershell_roundtrip_through_normal_prune(self):
        installer = self.repo / "scripts" / "install.ps1"
        installer.parent.mkdir()
        shutil.copyfile(Path(audit.__file__).resolve().parents[3] / "scripts/install.ps1", installer)
        (self.repo / ".gitattributes").write_bytes(b"* text=auto eol=lf\n*.ps1 text eol=crlf\n")
        script = self.repo_skill / "確認.ps1"
        script.write_bytes(b'Write-Output "ok"\r\n')
        (self.repo_skill / "new.ps1").write_bytes(b'Write-Output "new"\n')
        (self.repo_skill / "mixed.ps1").write_bytes(b"# one\ntwo\r\n")
        (self.repo_skill / "mixed.md").write_bytes(b"# one\r\ntwo\n")
        (self.repo_skill / ".gitignore").write_bytes(b"__pycache__/\n")
        (self.repo_skill / ".gitkeep").touch()
        (self.repo_skill / ".editorconfig").write_bytes(b"root = true\n")
        (self.repo_skill / "notes.md").write_bytes(b"# Notes\r\n")
        (self.repo_skill / "agents/extra.yaml").write_bytes(b"name: extra\r\n")
        for path in (self.repo_skill / "SKILL.md", self.repo_skill / "agents/openai.yaml"):
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
        self._git("add", ".")
        self._git("add", "--renormalize", ".")
        self._git("commit", "--quiet", "-m", "Japanese PowerShell file")
        self.install_args["expected_commit"] = self._git("rev-parse", "HEAD").strip()
        self.assertEqual("", self._git("status", "--porcelain", "--", "skills"))
        preview = audit.install_skill(**self.install_args)
        audit.install_skill(**self.install_args, apply=preview["approval"])
        command = ["pwsh", "-NoProfile", "-File", str(installer), "-CodexHome", str(self.codex_home), "-Prune"]
        with audit.install_lock(self.codex_home):
            blocked = subprocess.run(command, capture_output=True)
            self.assertNotEqual(0, blocked.returncode)
            self.assertIn(b"lock", blocked.stderr.lower())
        applied = subprocess.run(command, capture_output=True)
        self.assertEqual(0, applied.returncode, applied.stderr)
        self.assertEqual(script.read_bytes(), (self.installed_skill / script.name).read_bytes())
        self.assertEqual(b'Write-Output "new"\r\n', (self.installed_skill / "new.ps1").read_bytes())
        self.assertEqual(b"# one\r\ntwo\r\n", (self.installed_skill / "mixed.ps1").read_bytes())
        self.assertEqual(b"# one\ntwo\n", (self.installed_skill / "mixed.md").read_bytes())
        self.assertEqual(b"__pycache__/\n", (self.installed_skill / ".gitignore").read_bytes())
        self.assertEqual(b"", (self.installed_skill / ".gitkeep").read_bytes())
        self.assertEqual(b"root = true\n", (self.installed_skill / ".editorconfig").read_bytes())
        self.assertEqual(b"# Notes\n", (self.installed_skill / "notes.md").read_bytes())
        self.assertEqual(b"name: extra\n", (self.installed_skill / "agents/extra.yaml").read_bytes())
        self.assertIn(f"skills/{self.skill_name}/{script.name}", json.loads(self.manifest.read_bytes())["managed_files"])
        self.assertTrue(audit.verify_promotion(**self.install_args)["ready_for_old_skill_removal"])


if __name__ == "__main__":
    unittest.main()
