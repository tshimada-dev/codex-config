#!/usr/bin/env python3
"""Compare a completed cleanup with its backups, plan, and quarantine."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from cleanup_stale_codex_sessions import (
    check_live_state, filesystem_id, inspect_quarantine, read_artifact, reconcile_purge, require_backups,
    require_completed_run, validate_output_dir, write_json, write_new_json,
)


def verify_cleanup(root: Path, output: Path) -> dict[str, Any]:
    output = validate_output_dir(root, output, must_not_exist=False)
    root = root.resolve()

    plan_path = output / "execution-plan.json"
    result_path = output / "result.json"
    plan, plan_hash = read_artifact(plan_path)
    result, _ = read_artifact(result_path)
    candidates = {str(item["id"]): item for item in plan["candidates"]}
    backup_dir = output / "backup"
    filesystem_id(backup_dir, directory=True)
    manifest, manifest_hash = read_artifact(backup_dir / "manifest.json")

    require_completed_run(root, output, plan, result, manifest, plan_hash)
    report = output / "verification.json"
    incomplete = {"passed": False, "status": "verification-incomplete", "execution_plan_sha256": plan_hash}
    if os.path.lexists(report):
        previous, _ = read_artifact(report)
        if previous.get("execution_plan_sha256") != plan_hash or not isinstance(previous.get("passed"), bool):
            raise RuntimeError("refusing to replace an unrelated verification report")
        write_json(report, incomplete)
    else:
        write_new_json(report, incomplete)
    journal = output / "purge-journal.jsonl"
    marker = output / "PURGED"
    purged = bool(result.get("quarantine_purged_at_utc"))
    if os.path.lexists(journal) or os.path.lexists(marker) or purged:
        completed = False
        if purged and os.path.lexists(journal) and os.path.lexists(marker):
            filesystem_id(marker, directory=False)
            filesystem_id(journal, directory=False)
            try:
                events = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
                completed = (
                    bool(events) and events[0].get("execution_plan_sha256") == plan_hash
                    and events[-1].get("event") == "completed"
                    and [event["id"] for event in events if event["event"] == "deleted"] == list(candidates)
                    and marker.read_text(encoding="utf-8").strip() == result["quarantine_purged_at_utc"]
                )
            except (ValueError, KeyError, TypeError):
                completed = False
        if not completed:
            checks = {"passed": False, "quarantine_mode": "recovery-required", "execution_plan_sha256": plan_hash,
                      "observed": reconcile_purge(output, plan, manifest)}
            write_json(output / "verification.json", checks)
            return checks

    require_backups(backup_dir, manifest)
    live = check_live_state(root, backup_dir, plan, result, manifest)

    quarantine = output / "quarantine"
    try:
        quarantine_matches = (
            not os.path.lexists(quarantine) if purged
            else inspect_quarantine(output, plan) == manifest.get("quarantine_directories")
        )
    except (OSError, RuntimeError):
        quarantine_matches = False

    checks = {
        **live,
        "result_status_success": result.get("status") == "success",
        "backup_hashes_match": manifest["execution_plan_sha256"] == plan_hash,
        "quarantine_identity_matches": quarantine_matches,
        "manifest_sha256": manifest_hash,
        "manifest_identity": filesystem_id(backup_dir / "manifest.json", directory=False),
        "quarantine_mode": "purged" if purged else "retained",
        "execution_plan_sha256": plan_hash,
        "candidate_ids": sorted(candidates),
    }
    checks["passed"] = all((
        checks["result_status_success"], checks["live_state_valid"],
        checks["backup_hashes_match"], quarantine_matches,
    ))
    write_json(output / "verification.json", checks)
    return checks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.home() / ".codex")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    checks = verify_cleanup(args.root, args.output_dir)
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0 if checks["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
