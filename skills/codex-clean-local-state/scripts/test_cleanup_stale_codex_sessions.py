import json
import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import cleanup_stale_codex_sessions as cleanup
import inspect_codex_state as inspector
import verify_cleanup as verifier


class CleanupStaleCodexSessionsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / (".codex#fixture" if os.name == "nt" else ".codex#fixture?")
        self.sessions = self.root / "sessions" / "2026" / "07" / "01"
        self.archived = self.root / "archived_sessions"
        self.sessions.mkdir(parents=True)
        self.archived.mkdir(parents=True)
        self.cutoff = datetime(2026, 7, 2, 12, 0, tzinfo=timezone(timedelta(hours=9)))
        self.old_s = self.cutoff.timestamp() - 86400
        self.recent_s = self.cutoff.timestamp() + 86400
        self.old_ms = int(self.old_s * 1000)
        self.recent_ms = int(self.recent_s * 1000)
        self._create_state_db()
        self._create_logs_db()

    def tearDown(self):
        self.temp.cleanup()

    def _create_state_db(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.executescript(
            """
            CREATE TABLE threads (
                id TEXT PRIMARY KEY,
                rollout_path TEXT NOT NULL,
                updated_at_ms INTEGER,
                archived INTEGER NOT NULL DEFAULT 0,
                cwd TEXT
            );
            CREATE TABLE thread_dynamic_tools (
                thread_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                PRIMARY KEY(thread_id, position),
                FOREIGN KEY(thread_id) REFERENCES threads(id) ON DELETE CASCADE
            );
            CREATE TABLE thread_spawn_edges (
                parent_thread_id TEXT NOT NULL,
                child_thread_id TEXT NOT NULL PRIMARY KEY,
                status TEXT NOT NULL
            );
            CREATE TABLE agent_jobs (id TEXT PRIMARY KEY);
            CREATE TABLE agent_job_items (
                job_id TEXT NOT NULL,
                item_id TEXT NOT NULL,
                assigned_thread_id TEXT,
                PRIMARY KEY(job_id, item_id)
            );
            """
        )
        cases = {
            "old-isolated": (self.old_s, self.old_ms),
            "recent": (self.recent_s, self.recent_ms),
            "old-connected": (self.old_s, self.old_ms),
            "old-file-recent-db": (self.old_s, self.recent_ms),
            "recent-file-old-db": (self.recent_s, self.old_ms),
        }
        for session_id, (mtime, db_ms) in cases.items():
            path = self.sessions / f"rollout-{session_id}.jsonl"
            path.write_text("{}\n", encoding="utf-8")
            os.utime(path, (mtime, mtime))
            connection.execute(
                "INSERT INTO threads(id, rollout_path, updated_at_ms) VALUES (?, ?, ?)",
                (session_id, str(path), db_ms),
            )
        connection.execute(
            "INSERT INTO thread_spawn_edges(parent_thread_id, child_thread_id, status) VALUES (?, ?, ?)",
            ("old-connected", "recent", "completed"),
        )
        connection.execute(
            "INSERT INTO thread_dynamic_tools(thread_id, position) VALUES (?, ?)",
            ("old-isolated", 0),
        )
        connection.commit()
        connection.close()
        with (self.root / "session_index.jsonl").open("w", encoding="utf-8") as target:
            for session_id in cases:
                target.write(json.dumps({"id": session_id, "thread_name": session_id, "updated_at": "x"}) + "\n")

    def _create_logs_db(self, *, correct_schema=True):
        connection = sqlite3.connect(self.root / "logs_2.sqlite")
        if correct_schema:
            connection.execute("CREATE TABLE logs (id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT)")
            connection.execute("INSERT INTO logs(body) VALUES (?)", ("preserve-me",))
        else:
            connection.execute("CREATE TABLE unsupported (value TEXT)")
        connection.commit()
        connection.close()

    def _baseline(self) -> Path:
        baseline = self.root / "audit" / "baseline-plan.json"
        cleanup.write_json(baseline, cleanup.build_plan(self.root, self.cutoff))
        return baseline

    def _run_approved(self, output, baseline, **options):
        digest = cleanup.sha256(baseline)
        return cleanup.execute_cleanup(self.root, self.cutoff, output, baseline, baseline_sha256=digest, **options)

    def _execute(self, name="test-cleanup"):
        baseline = self._baseline()
        output = self.root / "backups" / name
        result = self._run_approved(output, baseline)
        return output, result

    def test_plan_protects_any_recent_signal_connected_work_and_job_refs(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute("INSERT INTO agent_jobs(id) VALUES ('job-1')")
        connection.execute(
            "INSERT INTO agent_job_items(job_id, item_id, assigned_thread_id) VALUES ('job-1', 'item-1', 'old-isolated')"
        )
        connection.commit()
        connection.close()
        plan = cleanup.build_plan(self.root, self.cutoff)
        self.assertEqual([], [item["id"] for item in plan["candidates"]])
        self.assertEqual(0, plan["stats"]["cross_boundary_edges"])

    def test_plan_marks_latest_session_candidate_for_each_project(self):
        earlier_path = self.sessions / "rollout-old-earlier-same-project.jsonl"
        earlier_path.write_text("{}\n", encoding="utf-8")
        os.utime(earlier_path, (self.old_s - 3600, self.old_s - 3600))
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute(
            "UPDATE threads SET cwd = ? WHERE id = 'old-isolated'",
            (r"C:\Projects\example",),
        )
        connection.execute(
            "INSERT INTO threads(id, rollout_path, updated_at_ms, cwd) VALUES (?, ?, ?, ?)",
            (
                "old-earlier-same-project",
                str(earlier_path),
                self.old_ms - 3600 * 1000,
                r"\\?\C:\Projects\example",
            ),
        )
        connection.commit()
        connection.close()

        plan = cleanup.build_plan(self.root, self.cutoff)
        candidates = {item["id"]: item for item in plan["candidates"]}

        self.assertTrue(candidates["old-isolated"]["is_latest_for_project"])
        self.assertFalse(candidates["old-earlier-same-project"]["is_latest_for_project"])
        self.assertEqual(r"c:\projects\example", candidates["old-isolated"]["project_cwd"])
        self.assertEqual(1, plan["stats"]["latest_project_session_candidates"])
        self.assertEqual(
            ["old-isolated"],
            [item["id"] for item in plan["latest_project_session_candidates"]],
        )

    def _share_rollout(self, updated_at_ms):
        path = self.sessions / "rollout-old-isolated.jsonl"
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        try:
            connection.execute("UPDATE threads SET cwd = '/chosen' WHERE id = 'old-isolated'")
            connection.execute(
                "INSERT INTO threads(id, rollout_path, updated_at_ms, cwd) VALUES (?, ?, ?, ?)",
                ("shared", str(path.relative_to(self.root)), updated_at_ms, "/other"),
            )
            connection.commit()
        finally:
            connection.close()

    def test_shared_rollout_protects_owners_and_connected_threads(self):
        self._share_rollout(self.recent_ms)
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute("UPDATE threads SET updated_at_ms = ? WHERE id = 'old-file-recent-db'", (self.old_ms,))
        connection.execute("INSERT INTO thread_spawn_edges VALUES ('old-isolated', 'old-file-recent-db', 'done')")
        connection.commit()
        connection.close()
        plan = cleanup.build_plan(self.root, self.cutoff)
        self.assertEqual([], plan["candidates"])
        self.assertEqual(0, plan["stats"]["cross_boundary_edges"])

    def test_project_filter_cannot_hide_other_rollout_owner(self):
        self._share_rollout(self.old_ms)
        plan = cleanup.build_plan(self.root, self.cutoff, ["/chosen"])
        self.assertEqual([], plan["candidates"])

    def test_rollout_becoming_shared_during_backup_aborts_before_first_move(self):
        baseline = self._baseline()
        output = self.root / "backups" / "shared-after-plan"
        original_backup = cleanup.backup_sqlite

        def backup_then_share(source, destination):
            original_backup(source, destination)
            if source.name == "state_5.sqlite":
                self._share_rollout(self.recent_ms)

        with mock.patch.object(cleanup, "backup_sqlite", side_effect=backup_then_share):
            with self.assertRaisesRegex(RuntimeError, "rollout"):
                self._run_approved(output, baseline)
        self.assertFalse((output / "quarantine").exists())
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())

    def test_plan_accepts_schema_without_agent_job_items(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute("DROP TABLE agent_job_items")
        connection.commit()
        connection.close()

        plan = cleanup.build_plan(self.root, self.cutoff)

        self.assertEqual("absent", plan["policy"]["agent_job_reference_source"])
        self.assertEqual(0, plan["stats"]["agent_job_references"])
        self.assertEqual(["old-isolated"], [item["id"] for item in plan["candidates"]])

    def test_execute_accepts_schema_without_agent_job_items(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute("DROP TABLE agent_job_items")
        connection.commit()
        connection.close()

        output, result = self._execute("without-agent-job-items")

        self.assertEqual("success", result["status"])
        self.assertEqual(1, result["removed_thread_rows"])
        self.assertTrue((output / "backup" / "state_5.sqlite").exists())

    def test_project_filter_limits_plan_and_execution(self):
        other_path = self.sessions / "rollout-old-other-project.jsonl"
        other_path.write_text("{}\n", encoding="utf-8")
        os.utime(other_path, (self.old_s, self.old_s))
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute(
            "UPDATE threads SET cwd = ? WHERE id = 'old-isolated'",
            (r"C:\Projects\quote",),
        )
        connection.execute(
            "INSERT INTO threads(id, rollout_path, updated_at_ms, cwd) VALUES (?, ?, ?, ?)",
            ("old-other-project", str(other_path), self.old_ms, r"C:\Projects\other"),
        )
        connection.commit()
        connection.close()

        baseline = self.root / "audit" / "quote-only-plan.json"
        plan = cleanup.build_plan(self.root, self.cutoff, [r"\\?\C:\Projects\quote"])
        cleanup.write_json(baseline, plan)
        output = self.root / "backups" / "quote-only"
        with self.assertRaisesRegex(RuntimeError, "latest"):
            self._run_approved(output, baseline)
        self.assertFalse(output.exists())
        with self.assertRaisesRegex(RuntimeError, "latest"):
            self._run_approved(output, baseline, approved_latest_ids=["old-other-project"])
        self.assertFalse(output.exists())
        result = self._run_approved(output, baseline, approved_latest_ids=["old-isolated"])

        self.assertEqual([r"c:\projects\quote"], plan["selection"]["project_cwds"])
        self.assertEqual(["old-isolated"], [item["id"] for item in plan["candidates"]])
        self.assertEqual(1, result["removed_thread_rows"])
        self.assertTrue(other_path.exists())
        self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])
        with self.assertRaisesRegex(RuntimeError, "latest"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue((output / "quarantine").exists())
        cleanup.purge_quarantine(self.root, output, approved_latest_ids=["old-isolated"])
        self.assertTrue(other_path.exists())

    def test_execute_retains_quarantine_backs_up_both_databases_and_purges_after_verification(self):
        output, result = self._execute()
        source = self.sessions / "rollout-old-isolated.jsonl"
        quarantined = output / "quarantine" / source.relative_to(self.root)
        self.assertFalse(source.exists())
        self.assertTrue(quarantined.exists())
        self.assertTrue((output / "backup" / "state_5.sqlite").exists())
        self.assertTrue((output / "backup" / "logs_2.sqlite").exists())
        self.assertEqual(1, result["quarantined_transcripts"])
        self.assertGreater(result["space_preflight"]["required_free_bytes"], 0)
        manifest = json.loads((output / "backup" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(result["space_preflight"], manifest["space_preflight"])
        checks = verifier.verify_cleanup(self.root, output)
        self.assertTrue(checks["passed"])
        self.assertEqual("retained", checks["quarantine_mode"])
        purged = cleanup.purge_quarantine(self.root, output)
        self.assertFalse((output / "quarantine").exists())
        self.assertGreater(purged["purged_transcript_bytes"], 0)
        self.assertEqual(0, purged["transcript_bytes_pending_purge"])
        self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])

    def test_execute_noops_before_output_when_no_candidates_and_reclaim_is_small(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute("INSERT INTO agent_jobs(id) VALUES ('job-1')")
        connection.execute(
            "INSERT INTO agent_job_items(job_id, item_id, assigned_thread_id) VALUES ('job-1', 'item-1', 'old-isolated')"
        )
        connection.commit()
        connection.close()
        baseline = self._baseline()
        output = self.root / "backups" / "no-op"
        state_before = (self.root / "state_5.sqlite").stat().st_size
        logs_before = (self.root / "logs_2.sqlite").stat().st_size

        result = self._run_approved(output, baseline)

        self.assertEqual("no-op", result["status"])
        self.assertEqual("no cleanup candidates and database reclaim is below threshold", result["reason"])
        self.assertFalse(output.exists())
        self.assertEqual(state_before, (self.root / "state_5.sqlite").stat().st_size)
        self.assertEqual(logs_before, (self.root / "logs_2.sqlite").stat().st_size)
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())

    def test_insufficient_free_space_fails_before_output_or_session_mutation(self):
        baseline = self._baseline()
        output = self.root / "backups" / "insufficient-space"
        with mock.patch.object(
            cleanup.shutil,
            "disk_usage",
            return_value=SimpleNamespace(total=1024, used=1024, free=0),
        ):
            with self.assertRaisesRegex(RuntimeError, "insufficient free space"):
                self._run_approved(output, baseline)
        self.assertFalse(output.exists())
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())

    def test_missing_logs_database_fails_before_output_or_session_mutation(self):
        (self.root / "logs_2.sqlite").unlink()
        baseline = self._baseline()
        output = self.root / "backups" / "missing-logs"
        with self.assertRaises(FileNotFoundError):
            self._run_approved(output, baseline)
        self.assertFalse(output.exists())
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())

    def test_unsupported_logs_schema_fails_before_output_or_session_mutation(self):
        (self.root / "logs_2.sqlite").unlink()
        self._create_logs_db(correct_schema=False)
        baseline = self._baseline()
        output = self.root / "backups" / "bad-logs-schema"
        with self.assertRaisesRegex(RuntimeError, "missing required table"):
            self._run_approved(output, baseline)
        self.assertFalse(output.exists())
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())

    def test_materially_changed_baseline_candidate_is_rejected_before_mutation(self):
        baseline = self._baseline()
        value = json.loads(baseline.read_text(encoding="utf-8"))
        value["candidates"][0]["size_bytes"] += 1
        cleanup.write_json(baseline, value)
        output = self.root / "backups" / "changed-baseline"
        with self.assertRaisesRegex(RuntimeError, "changed materially"):
            self._run_approved(output, baseline)
        self.assertFalse(output.exists())
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())

    def test_output_must_be_under_codex_home_backups(self):
        baseline = self._baseline()
        output = self.root.parent / "outside-output"
        with self.assertRaisesRegex(ValueError, "CODEX_HOME/backups"):
            self._run_approved(output, baseline)
        self.assertFalse(output.exists())

    def test_index_parse_failure_restores_moved_transcripts_before_db_commit(self):
        baseline = self._baseline()
        with (self.root / "session_index.jsonl").open("a", encoding="utf-8") as target:
            target.write("not-json\n")
        output = self.root / "backups" / "bad-index"
        with self.assertRaises(json.JSONDecodeError):
            self._run_approved(output, baseline)
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        ids = {row[0] for row in connection.execute("SELECT id FROM threads")}
        connection.close()
        self.assertIn("old-isolated", ids)

    def test_purge_refuses_unexpected_quarantine_file(self):
        output, _ = self._execute("unexpected-quarantine")
        self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])
        extra = output / "quarantine" / "unexpected.txt"
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_text("unexpected", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "exactly match"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(extra.exists())

    def _verified_file(self):
        output, _ = self._execute()
        self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])
        return output, output / "quarantine" / self.sessions.relative_to(self.root) / "rollout-old-isolated.jsonl"

    def test_execute_rejects_nested_output(self):
        with self.assertRaisesRegex(ValueError, "CODEX_HOME/backups"):
            self._execute("nested/not-direct")

    def test_inspector_handles_uri_delimiters(self):
        self.assertEqual("ok", inspector.sqlite_metrics(self.root / "state_5.sqlite")["status"])

    def test_cli_plan_digest_matches_exact_bytes_and_refuses_reuse(self):
        plan = self.root / "audit" / "new.json"
        args = ["cleanup", "--root", str(self.root), "--cutoff", self.cutoff.isoformat(), "--plan-output", str(plan)]
        with mock.patch.object(sys, "argv", args), mock.patch("builtins.print") as report:
            self.assertEqual(0, cleanup.main())
            digest = json.loads(report.call_args.args[0])["baseline_sha256"]
            self.assertEqual(cleanup.sha256(plan), digest)
            with self.assertRaises(FileExistsError):
                cleanup.main()
        self.assertEqual(cleanup.sha256(plan), digest)

    def test_existing_temporary_name_and_linked_verification_target_are_not_overwritten(self):
        output, path = self._verified_file()
        temporary = output / f"verification.json.tmp-{os.getpid()}"
        temporary.write_text("preserve", encoding="utf-8")
        self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])
        self.assertEqual("preserve", temporary.read_text(encoding="utf-8"))
        verification = output / "verification.json"
        verification.unlink()
        os.link(temporary, verification)
        with self.assertRaises(RuntimeError):
            verifier.verify_cleanup(self.root, output)
        with self.assertRaises(RuntimeError):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        self.assertEqual("preserve", temporary.read_text(encoding="utf-8"))

    def test_replaced_baseline_cannot_redefine_approved_selection(self):
        baseline = self._baseline()
        digest = cleanup.sha256(baseline)
        cleanup.write_json(baseline, cleanup.build_plan(self.root, self.cutoff, ["/other"]))
        output = self.root / "backups" / "changed-selection"
        with self.assertRaisesRegex(RuntimeError, "SHA256"):
            cleanup.execute_cleanup(self.root, self.cutoff, output, baseline, baseline_sha256=digest)
        self.assertFalse(output.exists())

    def test_manifest_uses_approved_bytes_even_if_plan_path_changes_after_read(self):
        baseline = self._baseline()
        digest = cleanup.sha256(baseline)
        output = self.root / "backups" / "pinned"
        original = cleanup.backup_sqlite

        def swap_baseline(*args):
            baseline.write_text("{}", encoding="utf-8")
            original(*args)

        with mock.patch.object(cleanup, "backup_sqlite", side_effect=swap_baseline):
            cleanup.execute_cleanup(self.root, self.cutoff, output, baseline, baseline_sha256=digest.upper())
        manifest, _ = cleanup.read_artifact(output / "backup" / "manifest.json")
        self.assertEqual(digest, manifest["baseline_sha256"])

    def test_cli_cannot_write_failure_marker_to_existing_directory(self):
        baseline = self._baseline()
        for output in (self.root.parent, self.root / "backups" / "existing"):
            output.mkdir(parents=True, exist_ok=True)
            args = ["cleanup", "--root", str(self.root), "--output-dir", str(output), "--execute",
                    "--ack-app-stopped", "--cutoff", self.cutoff.isoformat(), "--baseline", str(baseline),
                    "--baseline-sha256", cleanup.sha256(baseline)]
            with mock.patch.object(sys, "argv", args), mock.patch("builtins.print"):
                self.assertEqual(1, cleanup.main())
            self.assertFalse((output / "FAILED.json").exists())

    def test_verification_rejects_unrelated_folders_before_writing(self):
        other = self.root / "backups" / "unrelated"
        other.mkdir(parents=True)
        report = other / "verification.json"
        with self.assertRaises((OSError, RuntimeError)):
            verifier.verify_cleanup(self.root, other)
        self.assertFalse(report.exists())
        report.write_text('{"from": "other task"}', encoding="utf-8")
        with self.assertRaises((OSError, RuntimeError)):
            verifier.verify_cleanup(self.root, other)
        self.assertEqual(report.read_text(encoding="utf-8"), '{"from": "other task"}')

    def test_verification_will_not_replace_foreign_report_in_valid_run(self):
        output, path = self._verified_file()
        report = output / "verification.json"
        report.write_text('{"from": "other task"}', encoding="utf-8")
        with self.assertRaises(RuntimeError):
            verifier.verify_cleanup(self.root, output)
        self.assertEqual(report.read_text(encoding="utf-8"), '{"from": "other task"}')
        self.assertTrue(path.exists())

    def test_failed_reverification_revokes_previous_pass(self):
        output, path = self._verified_file()
        (self.root / "session_index.jsonl").write_text("broken", encoding="utf-8")
        with self.assertRaises(json.JSONDecodeError):
            verifier.verify_cleanup(self.root, output)
        self.assertFalse(cleanup.read_artifact(output / "verification.json")[0]["passed"])
        with self.assertRaises(RuntimeError):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_rechecks_live_index_when_previous_pass_cannot_be_invalidated(self):
        output, path = self._verified_file()
        (self.root / "session_index.jsonl").unlink()
        with mock.patch.object(verifier, "write_json", side_effect=PermissionError("read-only report")):
            with self.assertRaises(PermissionError):
                verifier.verify_cleanup(self.root, output)
        self.assertTrue(cleanup.read_artifact(output / "verification.json")[0]["passed"])
        with self.assertRaisesRegex(RuntimeError, "live state"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        self.assertFalse((output / "purge-journal.jsonl").exists())
        self.assertFalse(verifier.verify_cleanup(self.root, output)["passed"])

    def test_purge_rechecks_protected_transcripts_without_reverification(self):
        output, path = self._verified_file()
        (self.sessions / "rollout-recent.jsonl").unlink()
        with self.assertRaisesRegex(RuntimeError, "live state"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_rechecks_current_db_after_previous_verification(self):
        output, path = self._verified_file()
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        try:
            connection.execute("DELETE FROM threads WHERE id = 'recent'")
            connection.commit()
        finally:
            connection.close()
        with self.assertRaisesRegex(RuntimeError, "live state"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_allows_index_absent_from_start(self):
        (self.root / "session_index.jsonl").unlink()
        output, path = self._verified_file()
        cleanup.purge_quarantine(self.root, output)
        self.assertFalse(path.exists())

    def test_execution_refuses_linked_state_database_before_output(self):
        baseline = self._baseline()
        state = self.root / "state_5.sqlite"
        external = self.root.parent / "linked.sqlite"
        os.link(state, external)
        digest = cleanup.sha256(external)
        output = self.root / "backups" / "linked"
        with self.assertRaisesRegex(RuntimeError, "unsafe"):
            self._run_approved(output, baseline)
        self.assertEqual(digest, cleanup.sha256(external))
        self.assertFalse(output.exists())

    def test_refuses_index_append_between_backup_and_rewrite(self):
        index = self.root / "session_index.jsonl"
        original = cleanup.rewrite_session_index
        before = index.read_bytes()
        extra = b'{"id":"appended"}\n'

        def append_and_rewrite(*args):
            with index.open("ab") as stream:
                stream.write(extra)
            return original(*args)

        with mock.patch.object(cleanup, "rewrite_session_index", side_effect=append_and_rewrite):
            with self.assertRaisesRegex(RuntimeError, "index"):
                self._execute()
        self.assertEqual(before + extra, index.read_bytes())
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").is_file())

    def test_purge_refuses_backup_sidecar_after_verification(self):
        output, path = self._verified_file()
        (output / "backup" / "logs_2.sqlite-wal").write_bytes(b"unexpected")
        with self.assertRaisesRegex(RuntimeError, "backup"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_rejects_protected_row_redirect_to_another_existing_rollout(self):
        output, path = self._verified_file()
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        try:
            connection.execute("UPDATE threads SET rollout_path = ? WHERE id = 'recent'",
                               (str(self.sessions / "rollout-old-connected.jsonl"),))
            connection.commit()
        finally:
            connection.close()
        with self.assertRaisesRegex(RuntimeError, "live state"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_rechecks_existing_index_for_missing_protected_ids(self):
        output, path = self._verified_file()
        (self.root / "session_index.jsonl").write_text("", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "live state"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        checks = verifier.verify_cleanup(self.root, output)
        self.assertGreater(checks["missing_protected_index_entries"], 0)
        self.assertFalse(checks["passed"])

    def test_purge_rechecks_actual_backup_contents(self):
        output, path = self._verified_file()
        backup = output / "backup" / "session_index.jsonl"
        original = backup.stat()
        backup.write_bytes(b"x" * original.st_size)
        os.utime(backup, ns=(original.st_atime_ns, original.st_mtime_ns))
        with self.assertRaisesRegex(RuntimeError, "backup"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_refuses_identical_backup_replacement(self):
        output, path = self._verified_file()
        backup = output / "backup" / "state_5.sqlite"
        replacement = self.root / "replica"
        cleanup.shutil.copy2(backup, replacement)
        os.replace(replacement, backup)
        with self.assertRaisesRegex(RuntimeError, "backup"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_refuses_preexisting_marker(self):
        output, path = self._verified_file()
        marker = output / "PURGED"
        marker.write_text("preserve", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            cleanup.purge_quarantine(self.root, output)
        self.assertEqual("preserve", marker.read_text(encoding="utf-8"))
        self.assertTrue(path.exists())

    def test_logs_foreign_key_failure_blocks_verification(self):
        output, path = self._verified_file()
        connection = sqlite3.connect(self.root / "logs_2.sqlite")
        try:
            connection.executescript("CREATE TABLE ref (id INTEGER REFERENCES logs(id)); INSERT INTO ref VALUES(500);")
        finally:
            connection.close()
        with self.assertRaisesRegex(RuntimeError, "live state"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        self.assertFalse(verifier.verify_cleanup(self.root, output)["passed"])

    def test_rollback_refuses_replaced_transcript(self):
        source = self.sessions / "rollout-old-isolated.jsonl"
        output = self.root / "backups" / "test-cleanup"
        destination = output / "quarantine" / source.relative_to(self.root)

        def replace_then_fail(*args):
            destination.rename(self.root / "original")
            destination.write_bytes(b"substitute")
            raise ValueError("mock index failure")

        with mock.patch.object(cleanup, "rewrite_session_index", side_effect=replace_then_fail):
            with self.assertRaises((ValueError, RuntimeError)):
                self._execute()
        self.assertFalse(source.exists())
        self.assertTrue(destination.exists())
        self.assertIn("old-isolated", (output / "FAILED.json").read_text(encoding="utf-8"))

    def test_rollback_refuses_reappeared_original(self):
        source = self.sessions / "rollout-old-isolated.jsonl"
        output = self.root / "backups" / "test-cleanup"

        def reappear_then_fail(*args):
            source.write_bytes(b"new file")
            raise RuntimeError("index failure")

        with mock.patch.object(cleanup, "rewrite_session_index", side_effect=reappear_then_fail):
            with self.assertRaisesRegex(RuntimeError, "Manual recovery required"):
                self._execute()
        self.assertEqual(b"new file", source.read_bytes())
        self.assertTrue((output / "quarantine" / source.relative_to(self.root)).exists())

    def test_rollback_refuses_changed_live_ancestor(self):
        source = self.sessions / "rollout-old-isolated.jsonl"
        output = self.root / "backups" / "test-cleanup"

        def swap_then_fail(*args):
            self.sessions.rename(self.root / "original")
            self.sessions.mkdir()
            raise RuntimeError("index failure")

        with mock.patch.object(cleanup, "rewrite_session_index", side_effect=swap_then_fail):
            with self.assertRaisesRegex(RuntimeError, "Manual recovery required"):
                self._execute()
        self.assertFalse(source.exists())
        self.assertTrue((output / "quarantine" / source.relative_to(self.root)).exists())

    def test_index_recovery_failure_does_not_skip_transcript_restoration(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        try:
            connection.executescript(
                "CREATE TRIGGER stop_delete BEFORE DELETE ON threads BEGIN SELECT RAISE(ABORT,'injected failure'); END;"
            )
        finally:
            connection.close()
        with mock.patch.object(cleanup, "restore_index", side_effect=OSError("index unavailable")):
            with self.assertRaisesRegex(RuntimeError, "session_index.jsonl"):
                self._execute()
        self.assertTrue((self.sessions / "rollout-old-isolated.jsonl").exists())
        self.assertTrue((self.root / "backups" / "test-cleanup" / "backup" / "session_index.jsonl").exists())

    def test_partial_purge_records_and_reconciles_without_retry(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        try:
            connection.execute("UPDATE threads SET updated_at_ms = ? WHERE id = 'old-file-recent-db'", (self.old_ms,))
            connection.commit()
        finally:
            connection.close()
        output, path = self._verified_file()
        unlink = Path.unlink

        def interrupt(entry, *args, **kwargs):
            if entry == path:
                raise OSError("injected interruption")
            return unlink(entry, *args, **kwargs)

        with mock.patch.object(Path, "unlink", interrupt):
            with self.assertRaisesRegex(OSError, "interruption"):
                cleanup.purge_quarantine(self.root, output)
        events = [json.loads(line) for line in (output / "purge-journal.jsonl").read_text().splitlines()]
        self.assertEqual(["started", "intent", "deleted", "intent", "recovery-required"], [e["event"] for e in events])
        checks = verifier.verify_cleanup(self.root, output)
        self.assertFalse(checks["passed"])
        self.assertEqual(["old-isolated"], checks["observed"]["retained"])
        self.assertEqual(["old-file-recent-db"], checks["observed"]["absent"])
        with self.assertRaises(FileExistsError):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        self.assertFalse((output / "PURGED").exists())

    def test_purge_refuses_same_size_replacement_even_with_original_mtime(self):
        output, path = self._verified_file()
        previous = path.stat()
        replacement = self.root / "replacement"
        replacement.write_bytes(b"x" * previous.st_size)
        os.utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        os.replace(replacement, path)
        with self.assertRaises(RuntimeError):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        self.assertFalse(verifier.verify_cleanup(self.root, output)["passed"])

    def test_cli_requires_all_latest_ids_for_tied_sessions_at_both_stages(self):
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        try:
            connection.execute(
                "UPDATE threads SET cwd = '/project', updated_at_ms = ? WHERE id IN ('old-isolated', 'old-file-recent-db')",
                (self.old_ms,),
            )
            connection.commit()
        finally:
            connection.close()
        output = self.root / "backups" / "tied"
        common = ["cleanup", "--root", str(self.root), "--output-dir", str(output)]
        baseline = self._baseline()
        execute = common + ["--execute", "--ack-app-stopped", "--cutoff", self.cutoff.isoformat(),
                            "--baseline", str(baseline), "--baseline-sha256", cleanup.sha256(baseline)]
        purge = common + ["--purge-quarantine", "--ack-verified"]
        first = ["--approve-latest-id=old-isolated"]
        both = first + ["--approve-latest-id=old-file-recent-db"]
        with mock.patch("builtins.print"):
            with mock.patch.object(sys, "argv", execute + first):
                self.assertEqual(1, cleanup.main())
            self.assertFalse(output.exists())
            with mock.patch.object(sys, "argv", execute + both):
                self.assertEqual(0, cleanup.main())
            self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])
            with mock.patch.object(sys, "argv", purge + first):
                self.assertEqual(1, cleanup.main())
            self.assertEqual(2, len(list((output / "quarantine").rglob("*.jsonl"))))
            with mock.patch.object(sys, "argv", purge + both):
                self.assertEqual(0, cleanup.main())
        self.assertTrue(verifier.verify_cleanup(self.root, output)["passed"])

    def test_purge_refuses_replaced_directory_even_with_same_file(self):
        output, path = self._verified_file()
        original = path.parent.rename(self.root / "original")
        path.parent.mkdir()
        (original / path.name).rename(path)
        with self.assertRaises(RuntimeError):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_rechecks_ancestors_after_full_preflight(self):
        output, path = self._verified_file()
        inspect = cleanup.inspect_quarantine

        def swap_after_inspection(*args):
            snapshot = inspect(*args)
            original = path.parent.rename(self.root / "original")
            path.parent.mkdir()
            (original / path.name).rename(path)
            return snapshot

        with mock.patch.object(cleanup, "inspect_quarantine", side_effect=swap_after_inspection):
            with self.assertRaisesRegex(RuntimeError, "directory identity"):
                cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())
        self.assertFalse((output / "PURGED").exists())

    def test_purge_rejects_reparse_flag_even_if_ids_match(self):
        output, path = self._verified_file()
        original = Path.lstat

        def mark_reparse(entry):
            info = original(entry)
            if entry == path.parent:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return info

        with mock.patch.object(Path, "lstat", mark_reparse):
            with self.assertRaisesRegex(RuntimeError, "unsafe"):
                cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_refuses_changed_manifest(self):
        output, path = self._verified_file()
        manifest = output / "backup" / "manifest.json"
        with manifest.open("a", encoding="utf-8") as target:
            target.write("\n")
        with self.assertRaisesRegex(RuntimeError, "manifest"):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_purge_refuses_redirected_backup_ancestor(self):
        output, path = self._verified_file()
        target = output.parent.rename(self.root / "redirected")
        if os.name == "nt":
            import _winapi
            try:
                _winapi.CreateJunction(str(target), str(output.parent))
            except PermissionError:
                self.skipTest("Windows denied junction creation in the fixture directory")
        else:
            output.parent.symlink_to(target, target_is_directory=True)
        with self.assertRaises((ValueError, RuntimeError)):
            cleanup.purge_quarantine(self.root, output)
        self.assertTrue(path.exists())

    def test_verification_resolves_protected_relative_rollout_paths_from_codex_home(self):
        recent_path = self.sessions / "rollout-recent.jsonl"
        connection = sqlite3.connect(self.root / "state_5.sqlite")
        connection.execute(
            "UPDATE threads SET rollout_path = ? WHERE id = 'recent'",
            (str(recent_path.relative_to(self.root)),),
        )
        connection.commit()
        connection.close()
        output, _ = self._execute("relative-protected-path")
        checks = verifier.verify_cleanup(self.root, output)
        self.assertTrue(checks["passed"])
        self.assertEqual(0, checks["missing_protected_files"])


if __name__ == "__main__":
    unittest.main()
