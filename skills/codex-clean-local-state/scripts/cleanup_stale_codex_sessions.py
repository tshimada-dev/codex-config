#!/usr/bin/env python3
"""Guarded cleanup for stale local Codex sessions.

Planning uses aggregate metadata only. Execution validates the approved plan,
backs up mutable databases, and retains transcripts in quarantine until a
separate post-verification purge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import ntpath
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
from collections import Counter, defaultdict, deque
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


STATE_TABLES = {
    "threads": {"id", "rollout_path", "updated_at_ms", "archived", "cwd"},
    "thread_spawn_edges": {"parent_thread_id", "child_thread_id"},
    "thread_dynamic_tools": {"thread_id"},
}
OPTIONAL_STATE_TABLES = {"agent_job_items": {"assigned_thread_id"}}
LOG_TABLES = {"logs": {"id"}}
MIB = 1024 * 1024
MIN_VACUUM_RECLAIM_BYTES = 64 * MIB
MIN_VACUUM_RECLAIM_RATIO = 0.10
MIN_SPACE_SAFETY_BYTES = 64 * MIB
SPACE_SAFETY_RATIO = 0.10
VACUUM_WORKSPACE_MULTIPLIER = 2


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def atomic_writer(path: Path, *, binary: bool = False, expected_sha256: str | None = None):
    """Keep a private temporary file in the validated destination directory."""
    parents = directory_ids(path.absolute().parent)
    prior = filesystem_id(path, directory=False) if os.path.lexists(path) else None
    options = {"mode": "wb"} if binary else {"mode": "w", "encoding": "utf-8", "newline": "\n"}
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, **options) as stream:
        temp = Path(stream.name)
        temp_id = filesystem_id(temp, directory=False)[:2]
        try:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            recheck_directories(path.absolute().parent, parents)
            current = filesystem_id(path, directory=False) if os.path.lexists(path) else None
            if prior != current or filesystem_id(temp, directory=False)[:2] != temp_id:
                raise RuntimeError(f"file changed during atomic write: {path.name}")
            if expected_sha256 is not None and sha256(path) != expected_sha256:
                raise RuntimeError(f"file contents changed during atomic write: {path.name}")
            os.replace(temp, path)
        except BaseException:
            stream.close()
            recheck_directories(path.absolute().parent, parents)
            if os.path.lexists(temp) and filesystem_id(temp, directory=False)[:2] == temp_id:
                temp.unlink()
            raise


def write_json(path: Path, value: Any) -> None:
    ensure_directory(path.absolute().parent)
    with atomic_writer(path) as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def write_new(path: Path, content: str) -> None:
    with path.open("x", encoding="utf-8") as stream:
        stream.write(content + "\n")


def write_new_json(path: Path, value: Any) -> str:
    ensure_directory(path.absolute().parent)
    data = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with path.open("xb") as stream:
        stream.write(data)
    return hashlib.sha256(data).hexdigest()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_rollout_path(root: Path, value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def is_within(path: Path, roots: list[Path]) -> bool:
    resolved = path.resolve()
    return any(resolved == root or root in resolved.parents for root in roots)


def normalize_project_cwd(value: str) -> str:
    normalized = value.strip()
    if normalized.startswith("\\\\?\\"):
        normalized = normalized[4:]
    if ntpath.splitdrive(normalized)[0] or "\\" in normalized:
        return ntpath.normcase(ntpath.normpath(normalized))
    return os.path.normcase(os.path.normpath(normalized))


def database_identity(path: Path, expected: list[int] | None = None) -> list[int]:
    directory_ids(path.absolute().parent)
    identity = filesystem_id(path, directory=False)[:2]
    if expected is not None and identity != expected:
        raise RuntimeError(f"database identity changed: {path.name}")
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if os.path.lexists(sidecar):
            filesystem_id(sidecar, directory=False)
    return identity


def connect_readonly(path: Path, *, immutable: bool = False) -> sqlite3.Connection:
    database_identity(path)
    query = "?mode=ro&immutable=1" if immutable else "?mode=ro"
    return sqlite3.connect(path.absolute().as_uri() + query, uri=True, timeout=5)


def connect_existing_database(path: Path, identity: list[int]) -> sqlite3.Connection:
    database_identity(path, identity)
    return sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True, timeout=30)


def table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in connection.execute(f'PRAGMA table_info("{table}")')}


def require_tables(connection: sqlite3.Connection, requirements: dict[str, set[str]], label: str) -> None:
    for table, required_columns in requirements.items():
        columns = table_columns(connection, table)
        if not columns:
            raise RuntimeError(f"{label} is missing required table: {table}")
        missing = required_columns - columns
        if missing:
            raise RuntimeError(f"{label}.{table} is missing required columns: {sorted(missing)}")


def validate_database(path: Path, requirements: dict[str, set[str]], label: str) -> None:
    if not path.is_file():
        raise FileNotFoundError(path)
    connection = connect_readonly(path)
    try:
        require_tables(connection, requirements, label)
        quick_check = connection.execute("PRAGMA quick_check").fetchone()[0]
        if quick_check != "ok":
            raise RuntimeError(f"{label} quick_check failed: {quick_check}")
        foreign_key_errors = list(connection.execute("PRAGMA foreign_key_check"))
        if foreign_key_errors:
            raise RuntimeError(f"{label} foreign_key_check failed")
    finally:
        connection.close()


def validate_runtime_state(root: Path) -> None:
    validate_database(root / "state_5.sqlite", STATE_TABLES, "state_5.sqlite")
    state_connection = connect_readonly(root / "state_5.sqlite")
    try:
        if table_columns(state_connection, "agent_job_items"):
            require_tables(state_connection, OPTIONAL_STATE_TABLES, "state_5.sqlite")
    finally:
        state_connection.close()
    validate_database(root / "logs_2.sqlite", LOG_TABLES, "logs_2.sqlite")
    index_path = root / "session_index.jsonl"
    if os.path.lexists(index_path):
        filesystem_id(index_path, directory=False)


def filesystem_id(path: Path, *, directory: bool) -> list[int]:
    """Inspect the entry itself, never a link target or transcript body."""
    info = path.lstat()
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    valid_type = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if reparse or not valid_type or not info.st_ino:
        raise RuntimeError(f"unsafe or unidentifiable filesystem entry: {path}")
    identity = [info.st_dev, info.st_ino]
    if not directory:
        identity.extend([info.st_size, info.st_mtime_ns])
    return identity


def directory_chain(directory: Path) -> list[Path]:
    return [*reversed(directory.parents), directory]


def directory_ids(directory: Path) -> dict[str, list[int]]:
    return {str(path): filesystem_id(path, directory=True) for path in directory_chain(directory)}


def ensure_directory(directory: Path) -> None:
    if ".." in directory.parts:
        raise ValueError("unsafe parent traversal in output path")
    for parent in directory_chain(directory):
        try:
            filesystem_id(parent, directory=True)
        except FileNotFoundError:
            parent.mkdir()
            filesystem_id(parent, directory=True)


def read_artifact(path: Path) -> tuple[dict[str, Any], str]:
    """Hash the exact metadata bytes parsed, even if the path changes later."""
    filesystem_id(path, directory=False)
    data = path.read_bytes()
    return json.loads(data), hashlib.sha256(data).hexdigest()


def validate_output_dir(root: Path, output_dir: Path, *, must_not_exist: bool) -> Path:
    root = root.absolute()
    output = output_dir.absolute()
    backups_root = root / "backups"
    if ".." in output.parts or ".." in root.parts:
        raise ValueError("unsafe parent traversal in cleanup path")
    if output.parent != backups_root:
        raise ValueError("output directory must be a unique child of CODEX_HOME/backups")
    for directory in directory_chain(output):
        try:
            filesystem_id(directory, directory=True)
        except FileNotFoundError:
            if must_not_exist and root in directory.parents:
                return output
            raise
    if must_not_exist:
        raise FileExistsError(output)
    return output


def build_plan(
    root: Path,
    cutoff: datetime,
    project_cwds: list[str] | None = None,
) -> dict[str, Any]:
    root = root.resolve()
    if cutoff.tzinfo is None:
        raise ValueError("cutoff must include a timezone")
    selected_project_cwds = sorted(
        {
            normalize_project_cwd(str(value))
            for value in (project_cwds or [])
            if str(value).strip()
        }
    )
    allowed_roots = [(root / "sessions").resolve(), (root / "archived_sessions").resolve()]
    state_path = root / "state_5.sqlite"
    if not state_path.is_file():
        raise FileNotFoundError(state_path)

    cutoff_s = cutoff.timestamp()
    cutoff_ms = int(cutoff_s * 1000)
    connection = connect_readonly(state_path)
    connection.row_factory = sqlite3.Row
    try:
        require_tables(
            connection,
            {key: STATE_TABLES[key] for key in ("threads", "thread_spawn_edges")},
            "state_5.sqlite",
        )
        rows = list(connection.execute("SELECT id, rollout_path, updated_at_ms, archived, cwd FROM threads"))
        edges = [tuple(row) for row in connection.execute("SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges")]
        if table_columns(connection, "agent_job_items"):
            require_tables(connection, OPTIONAL_STATE_TABLES, "state_5.sqlite")
            agent_job_reference_source = "agent_job_items"
            job_refs = {
                str(row[0])
                for row in connection.execute(
                    "SELECT assigned_thread_id FROM agent_job_items WHERE assigned_thread_id IS NOT NULL"
                )
            }
        else:
            agent_job_reference_source = "absent"
            job_refs = set()
    finally:
        connection.close()

    stats: Counter[str] = Counter()
    base_candidates: set[str] = set()
    protected_seeds: set[str] = set()
    row_by_id: dict[str, sqlite3.Row] = {}
    path_by_id: dict[str, Path] = {}
    rollout_owners: dict[str, set[str]] = defaultdict(set)

    for row in rows:
        thread_id = str(row["id"])
        row_by_id[thread_id] = row
        raw_path = row["rollout_path"]
        if not raw_path:
            stats["protected_missing_path"] += 1
            protected_seeds.add(thread_id)
            continue
        path = resolve_rollout_path(root, str(raw_path))
        rollout_owners[str(path).casefold()].add(thread_id)
        if not is_within(path, allowed_roots) or path.suffix.lower() != ".jsonl":
            stats["protected_outside_allowed_roots"] += 1
            protected_seeds.add(thread_id)
            continue
        if not path.is_file():
            stats["protected_missing_file"] += 1
            protected_seeds.add(thread_id)
            continue
        path_by_id[thread_id] = path
        file_is_old = path.stat().st_mtime < cutoff_s
        updated_at_ms = row["updated_at_ms"]
        db_is_old = updated_at_ms is not None and int(updated_at_ms) < cutoff_ms
        if file_is_old and db_is_old:
            base_candidates.add(thread_id)
        else:
            protected_seeds.add(thread_id)
            stats["protected_recent_or_unknown_signal"] += 1
            if not file_is_old:
                stats["protected_recent_file_signal"] += 1
            if not db_is_old:
                stats["protected_recent_or_unknown_db_signal"] += 1

    # Establish ownership before project filtering and spawn-tree propagation.
    for owners in rollout_owners.values():
        if len(owners) > 1:
            protected_seeds.update(owners)
            stats["protected_shared_rollout"] += len(owners)
    protected_seeds.update(job_refs)
    adjacency: dict[str, set[str]] = defaultdict(set)
    for parent_id, child_id in edges:
        adjacency[str(parent_id)].add(str(child_id))
        adjacency[str(child_id)].add(str(parent_id))
    connected_protected = set(protected_seeds)
    queue = deque(protected_seeds)
    while queue:
        thread_id = queue.popleft()
        for neighbor in adjacency.get(thread_id, ()):
            if neighbor not in connected_protected:
                connected_protected.add(neighbor)
                queue.append(neighbor)

    candidate_ids = base_candidates - connected_protected
    project_by_id: dict[str, str] = {}
    latest_update_by_project: dict[str, int] = {}
    for row in rows:
        raw_cwd = row["cwd"]
        updated_at_ms = row["updated_at_ms"]
        if not raw_cwd or updated_at_ms is None:
            continue
        project_cwd = normalize_project_cwd(str(raw_cwd))
        if not project_cwd:
            continue
        thread_id = str(row["id"])
        updated_at = int(updated_at_ms)
        project_by_id[thread_id] = project_cwd
        latest_update_by_project[project_cwd] = max(
            updated_at,
            latest_update_by_project.get(project_cwd, updated_at),
        )
    latest_project_thread_ids = {
        thread_id
        for thread_id, project_cwd in project_by_id.items()
        if int(row_by_id[thread_id]["updated_at_ms"]) == latest_update_by_project[project_cwd]
    }
    if selected_project_cwds:
        selected_projects = set(selected_project_cwds)
        candidate_ids = {
            thread_id
            for thread_id in candidate_ids
            if project_by_id.get(thread_id) in selected_projects
        }
    candidates: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for thread_id in sorted(candidate_ids):
        path = path_by_id[thread_id]
        path_key = str(path).casefold()
        if path_key in seen_paths:
            raise RuntimeError(f"duplicate rollout path detected for candidate {thread_id}")
        seen_paths.add(path_key)
        row = row_by_id[thread_id]
        stat = path.stat()
        candidates.append(
            {
                "id": thread_id,
                "relative_path": str(path.relative_to(root)),
                "size_bytes": stat.st_size,
                "file_identity": filesystem_id(path, directory=False),
                "file_mtime_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                "db_updated_at_ms": int(row["updated_at_ms"]),
                "archived": bool(row["archived"]),
                "project_cwd": project_by_id.get(thread_id),
                "is_latest_for_project": thread_id in latest_project_thread_ids,
            }
        )

    latest_project_session_candidates = [
        item for item in candidates if item["is_latest_for_project"]
    ]

    all_files: dict[str, Path] = {}
    for allowed_root in allowed_roots:
        if allowed_root.exists():
            for path in allowed_root.rglob("*.jsonl"):
                all_files[str(path.resolve()).casefold()] = path.resolve()
    mapped_paths = {str(path).casefold() for path in path_by_id.values()}
    unmapped_files = [path for key, path in all_files.items() if key not in mapped_paths]
    cross_boundary_edges = sum(
        (str(parent_id) in candidate_ids) != (str(child_id) in candidate_ids)
        for parent_id, child_id in edges
    )
    if cross_boundary_edges:
        raise RuntimeError("candidate set crosses a protected spawn-tree boundary")

    stats.update(
        {
            "thread_rows": len(rows),
            "base_candidates": len(base_candidates),
            "protected_by_connected_work": len(base_candidates & connected_protected),
            "agent_job_references": len(job_refs),
            "final_candidates": len(candidates),
            "candidate_bytes": sum(item["size_bytes"] for item in candidates),
            "latest_project_session_candidates": len(latest_project_session_candidates),
            "latest_project_session_candidate_bytes": sum(
                item["size_bytes"] for item in latest_project_session_candidates
            ),
            "protected_thread_rows": len(rows) - len(candidates),
            "unmapped_files_preserved": len(unmapped_files),
            "unmapped_old_files_preserved": sum(path.stat().st_mtime < cutoff_s for path in unmapped_files),
            "cross_boundary_edges": cross_boundary_edges,
        }
    )
    return {
        "schema_version": 1,
        "generated_at_utc": utc_now(),
        "root": str(root),
        "cutoff": cutoff.isoformat(),
        "selection": {"project_cwds": selected_project_cwds},
        "policy": {
            "requires_file_mtime_before_cutoff": True,
            "requires_db_updated_at_before_cutoff": True,
            "protects_connected_spawn_tree": True,
            "protects_shared_rollout_paths": True,
            "protects_agent_job_references": agent_job_reference_source == "agent_job_items",
            "agent_job_reference_source": agent_job_reference_source,
            "preserves_unmapped_files": True,
            "identifies_latest_session_candidate_per_project": True,
        },
        "stats": dict(stats),
        "candidates": candidates,
        "latest_project_session_candidates": latest_project_session_candidates,
    }


def candidate_identity(item: dict[str, Any]) -> tuple[Any, ...]:
    return tuple(
        item.get(key)
        for key in (
            "id",
            "relative_path",
            "size_bytes",
            "file_identity",
            "file_mtime_utc",
            "db_updated_at_ms",
            "archived",
            "project_cwd",
            "is_latest_for_project",
        )
    )


def validate_baseline(baseline: dict[str, Any], plan: dict[str, Any], root: Path, cutoff: datetime) -> set[str]:
    if baseline.get("schema_version") != 1:
        raise RuntimeError("baseline uses an unsupported schema_version")
    if Path(str(baseline.get("root", ""))).resolve() != root.resolve():
        raise RuntimeError("baseline root does not match the execution root")
    baseline_cutoff = datetime.fromisoformat(str(baseline.get("cutoff", "")))
    if baseline_cutoff.tzinfo is None or baseline_cutoff.timestamp() != cutoff.timestamp():
        raise RuntimeError("baseline cutoff does not match the execution cutoff")
    baseline_selection = baseline.get("selection", {"project_cwds": []})
    if baseline_selection != plan["selection"]:
        raise RuntimeError("baseline project selection does not match the execution plan")
    baseline_items = {str(item["id"]): item for item in baseline.get("candidates", [])}
    if len(baseline_items) != len(baseline.get("candidates", [])):
        raise RuntimeError("baseline contains duplicate candidate IDs")
    current_items = {str(item["id"]): item for item in plan["candidates"]}
    unexpected = set(current_items) - set(baseline_items)
    if unexpected:
        raise RuntimeError(f"execution plan introduced {len(unexpected)} candidates absent from baseline")
    changed = [
        thread_id
        for thread_id, item in current_items.items()
        if candidate_identity(item) != candidate_identity(baseline_items[thread_id])
    ]
    if changed:
        raise RuntimeError(f"execution candidates changed materially since approval: {len(changed)}")
    return set(baseline_items)


def backup_sqlite(source_path: Path, destination_path: Path) -> None:
    directory_ids(destination_path.parent)
    destination_path.touch(exist_ok=False)
    destination_id = database_identity(destination_path)
    with closing(connect_readonly(source_path)) as source:
        with closing(connect_existing_database(destination_path, destination_id)) as destination:
            source.backup(destination)


BACKUP_HASHES = {
    "state_5.sqlite": "state_backup_sha256",
    "logs_2.sqlite": "logs_backup_sha256",
    "session_index.jsonl": "session_index_backup_sha256",
}


def require_backups(backup: Path, manifest: dict[str, Any]) -> None:
    recheck_directories(backup, manifest["backup_directories"])
    expected = {"manifest.json", *(name for name, key in BACKUP_HASHES.items() if manifest[key] is not None)}
    if {entry.name for entry in backup.iterdir()} != expected:
        raise RuntimeError("unexpected or missing backup files, including possible SQLite sidecars")
    for name, key in BACKUP_HASHES.items():
        path = backup / name
        if name == "session_index.jsonl" and manifest[key] is None and not os.path.lexists(path):
            continue
        identity = manifest["backup_files"].get(name)
        if (filesystem_id(path, directory=False) != identity or sha256(path) != manifest[key]
                or filesystem_id(path, directory=False) != identity):
            raise RuntimeError(f"backup changed: {name}")
    recheck_directories(backup, manifest["backup_directories"])


def rewrite_session_index(
    index_path: Path, candidate_ids: set[str], original_id: list[int] | None, backup_hash: str | None,
) -> tuple[list[int], str] | None:
    current_id = filesystem_id(index_path, directory=False) if os.path.lexists(index_path) else None
    if current_id != original_id or (current_id is not None and sha256(index_path) != backup_hash):
        raise RuntimeError("session index changed since backup")
    if current_id is None:
        return None
    with atomic_writer(index_path, expected_sha256=backup_hash) as target:
        with index_path.open("r", encoding="utf-8") as source:
            for line in source:
                item = json.loads(line)
                if str(item.get("id", "")) in candidate_ids:
                    continue
                target.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
        target.flush()
        temp = Path(target.name)
        rewritten = (filesystem_id(temp, directory=False)[:2], sha256(temp))
    return rewritten


def remove_empty_parents(path: Path, stop_roots: list[Path], directories: dict[str, list[int]]) -> None:
    current = path
    while any(root in current.parents for root in stop_roots):
        try:
            recheck_directories(current, directories)
            current.rmdir()
        except (OSError, RuntimeError):
            break
        current = current.parent


def move_without_overwrite(source: Path, destination: Path) -> None:
    if os.name == "nt":
        # Windows rename fails if the destination name already exists.
        source.rename(destination)
    else:
        # POSIX rename replaces an existing name. Link creation is exclusive.
        os.link(source, destination, follow_symlinks=False)
        source.unlink()


def restore_index(root: Path, backup_dir: Path, manifest: dict[str, Any], rewritten: tuple[list[int], str]) -> None:
    index = root / "session_index.jsonl"
    require_backups(backup_dir, manifest)
    if filesystem_id(index, directory=False)[:2] != rewritten[0]:
        raise RuntimeError("rewritten index changed before rollback")
    with atomic_writer(index, binary=True, expected_sha256=rewritten[1]) as target, (backup_dir / index.name).open("rb") as source:
        shutil.copyfileobj(source, target)


def sqlite_metrics(path: Path, table: str | None = None) -> dict[str, Any]:
    connection = connect_readonly(path)
    try:
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        page_count = connection.execute("PRAGMA page_count").fetchone()[0]
        freelist_count = connection.execute("PRAGMA freelist_count").fetchone()[0]
        reclaimable_bytes = page_size * freelist_count
        file_bytes = path.stat().st_size
        metrics: dict[str, Any] = {
            "file_bytes": file_bytes,
            "page_size": page_size,
            "page_count": page_count,
            "freelist_count": freelist_count,
            "reclaimable_bytes_estimate": reclaimable_bytes,
            "reclaimable_ratio": reclaimable_bytes / file_bytes if file_bytes else 0.0,
        }
        if table:
            metrics["row_signature"] = list(
                connection.execute(
                    f'SELECT COUNT(*), COALESCE(MIN(id), 0), COALESCE(MAX(id), 0) FROM "{table}"'
                ).fetchone()
            )
        return metrics
    finally:
        connection.close()


def vacuum_reclaim_is_meaningful(metrics: dict[str, Any]) -> bool:
    return (
        int(metrics["reclaimable_bytes_estimate"]) >= MIN_VACUUM_RECLAIM_BYTES
        and float(metrics["reclaimable_ratio"]) >= MIN_VACUUM_RECLAIM_RATIO
    )


def database_reclaim_snapshot(root: Path) -> dict[str, dict[str, Any]]:
    return {
        "state_5.sqlite": sqlite_metrics(root / "state_5.sqlite"),
        "logs_2.sqlite": sqlite_metrics(root / "logs_2.sqlite", "logs"),
    }


def should_skip_cleanup(plan: dict[str, Any], database_reclaim: dict[str, dict[str, Any]]) -> bool:
    return (
        not plan["candidates"]
        and not any(vacuum_reclaim_is_meaningful(metrics) for metrics in database_reclaim.values())
    )


def estimate_space_preflight(
    root: Path,
    plan: dict[str, Any],
    database_reclaim: dict[str, dict[str, Any]],
) -> dict[str, int]:
    index_path = root / "session_index.jsonl"
    index_bytes = index_path.stat().st_size if index_path.exists() else 0
    database_bytes = {
        name: max(int(metrics["file_bytes"]), int(metrics["page_size"]) * int(metrics["page_count"]))
        for name, metrics in database_reclaim.items()
    }
    backup_bytes = sum(database_bytes.values()) + index_bytes
    vacuum_workspace_bytes = VACUUM_WORKSPACE_MULTIPLIER * max(database_bytes.values(), default=0)
    plan_metadata_bytes = len(json.dumps(plan, ensure_ascii=False).encode("utf-8")) + MIB
    estimated_without_margin = backup_bytes + vacuum_workspace_bytes + plan_metadata_bytes
    safety_margin_bytes = max(MIN_SPACE_SAFETY_BYTES, int(estimated_without_margin * SPACE_SAFETY_RATIO))
    required_free_bytes = estimated_without_margin + safety_margin_bytes
    available_free_bytes = int(shutil.disk_usage(root).free)
    return {
        "available_free_bytes": available_free_bytes,
        "required_free_bytes": required_free_bytes,
        "estimated_backup_bytes": backup_bytes,
        "estimated_vacuum_workspace_bytes": vacuum_workspace_bytes,
        "estimated_metadata_bytes": plan_metadata_bytes,
        "safety_margin_bytes": safety_margin_bytes,
    }


def require_sufficient_free_space(space_preflight: dict[str, int]) -> None:
    available = space_preflight["available_free_bytes"]
    required = space_preflight["required_free_bytes"]
    if available < required:
        raise RuntimeError(
            "insufficient free space for guarded cleanup: "
            f"required={required} bytes, available={available} bytes"
        )


def vacuum_and_check(path: Path, identity: list[int], table: str | None = None) -> dict[str, Any]:
    before = sqlite_metrics(path, table)
    connection = connect_existing_database(path, identity)
    try:
        connection.execute("PRAGMA busy_timeout=30000")
        database_identity(path, identity)
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        database_identity(path, identity)
        connection.execute("VACUUM")
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = list(connection.execute("PRAGMA foreign_key_check"))
    finally:
        connection.close()
    after = sqlite_metrics(path, table)
    if integrity != "ok":
        raise RuntimeError(f"integrity_check failed for {path.name}: {integrity}")
    if foreign_key_errors:
        raise RuntimeError(f"foreign_key_check failed for {path.name}")
    if table and before["row_signature"] != after["row_signature"]:
        raise RuntimeError(f"row signature changed during VACUUM for {path.name}")
    return {"before": before, "after": after, "integrity_check": integrity}


def require_latest_approval(plan: dict[str, Any], approved_latest_ids: list[str] | None) -> None:
    expected = sorted(item["id"] for item in plan["candidates"] if item["is_latest_for_project"])
    if sorted(approved_latest_ids or []) != expected:
        raise RuntimeError("explicit approval must match every latest project session ID exactly")


def execute_cleanup(
    root: Path, cutoff: datetime, output_dir: Path, baseline_path: Path, *,
    baseline_sha256: str, approved_latest_ids: list[str] | None = None,
) -> dict[str, Any]:
    output_dir = validate_output_dir(root, output_dir, must_not_exist=True)
    root = root.resolve()
    directory_ids(baseline_path.absolute().parent)
    baseline, approved_hash = read_artifact(baseline_path)
    if approved_hash != baseline_sha256.lower():
        raise RuntimeError("baseline SHA256 does not match the separately approved digest")
    database_ids = {name: database_identity(root / name) for name in ("state_5.sqlite", "logs_2.sqlite")}
    validate_runtime_state(root)
    baseline_selection = baseline.get("selection", {"project_cwds": []})
    project_cwds = baseline_selection.get("project_cwds", []) if isinstance(baseline_selection, dict) else None
    if not isinstance(project_cwds, list) or not all(isinstance(item, str) for item in project_cwds):
        raise RuntimeError("baseline project selection is invalid")
    plan = build_plan(root, cutoff, project_cwds)
    baseline_ids = validate_baseline(baseline, plan, root, cutoff)
    require_latest_approval(plan, approved_latest_ids)
    database_reclaim = database_reclaim_snapshot(root)
    if should_skip_cleanup(plan, database_reclaim):
        return {
            "status": "no-op",
            "reason": "no cleanup candidates and database reclaim is below threshold",
            "cutoff": cutoff.isoformat(),
            "candidate_count": 0,
            "database_reclaim": database_reclaim,
            "vacuum_thresholds": {
                "minimum_reclaim_bytes": MIN_VACUUM_RECLAIM_BYTES,
                "minimum_reclaim_ratio": MIN_VACUUM_RECLAIM_RATIO,
            },
        }
    space_preflight = estimate_space_preflight(root, plan, database_reclaim)
    require_sufficient_free_space(space_preflight)

    ensure_directory(output_dir.parent)
    output_dir.mkdir()
    owned = directory_ids(output_dir)
    try:
        return _run_cleanup(root, cutoff, output_dir, plan, approved_hash, baseline_ids, space_preflight, database_ids)
    except Exception as exc:
        try:
            recheck_directories(output_dir, owned)
            write_new(output_dir / "FAILED.json", json.dumps({
                "status": "failed", "finished_at_utc": utc_now(), "error_type": type(exc).__name__, "error": str(exc),
            }))
        except (OSError, RuntimeError) as report_error:
            print(f"unable to record cleanup failure: {report_error}", file=sys.stderr)
        raise


def _run_cleanup(
    root: Path, cutoff: datetime, output_dir: Path, plan: dict[str, Any], approved_hash: str,
    baseline_ids: set[str], space_preflight: dict[str, int], database_ids: dict[str, list[int]],
) -> dict[str, Any]:
    project_cwds = plan["selection"]["project_cwds"]
    allowed_roots = [root / "sessions", root / "archived_sessions"]
    lock_path = output_dir / "cleanup.lock"
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.write(lock_fd, f"pid={os.getpid()} started={utc_now()}\n".encode("utf-8"))
    os.close(lock_fd)
    result: dict[str, Any] = {"status": "running", "started_at_utc": utc_now()}
    write_new_json(output_dir / "result.json", result)
    plan_hash = write_new_json(output_dir / "execution-plan.json", plan)

    backup_dir = output_dir / "backup"
    backup_dir.mkdir()
    state_path = root / "state_5.sqlite"
    logs_path = root / "logs_2.sqlite"
    index_path = root / "session_index.jsonl"
    state_backup = backup_dir / "state_5.sqlite"
    logs_backup = backup_dir / "logs_2.sqlite"
    for live, backup in ((state_path, state_backup), (logs_path, logs_backup)):
        database_identity(live, database_ids[live.name])
        backup_sqlite(live, backup)
    original_index = filesystem_id(index_path, directory=False) if os.path.lexists(index_path) else None
    if original_index is not None:
        with index_path.open("rb") as source, (backup_dir / index_path.name).open("xb") as target:
            shutil.copyfileobj(source, target)
    manifest = {
        "created_at_utc": utc_now(),
        "baseline_sha256": approved_hash,
        "backup_directories": directory_ids(backup_dir),
        "backup_files": {
            name: filesystem_id(backup_dir / name, directory=False)
            for name in BACKUP_HASHES if os.path.lexists(backup_dir / name)
        },
        "execution_plan_sha256": plan_hash,
        "state_backup_sha256": sha256(state_backup),
        "logs_backup_sha256": sha256(logs_backup),
        "session_index_backup_sha256": sha256(backup_dir / "session_index.jsonl")
        if (backup_dir / "session_index.jsonl").exists()
        else None,
        "candidate_count": len(plan["candidates"]),
        "candidate_bytes": plan["stats"]["candidate_bytes"],
        "space_preflight": space_preflight,
    }
    write_new_json(backup_dir / "manifest.json", manifest)
    require_backups(backup_dir, manifest)

    candidate_ids = {str(item["id"]) for item in plan["candidates"]}
    quarantine = output_dir / "quarantine"
    moved: list[tuple[Path, Path, dict[str, Any]]] = []
    move_directories = directory_ids(output_dir)
    index_rewritten = None
    db_committed = False
    state_id = database_ids[state_path.name]
    database_identity(logs_path, database_ids[logs_path.name])
    connection = connect_existing_database(state_path, state_id)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        database_identity(state_path, state_id)
        connection.execute("BEGIN IMMEDIATE")
        # Backups can take time. Block competing writers while rechecking the
        # full selection, including rollout ownership, through metadata commit.
        locked_plan = build_plan(root, cutoff, project_cwds)
        if read_artifact(output_dir / "execution-plan.json")[1] != plan_hash:
            raise RuntimeError("execution plan changed during backup")
        if locked_plan["candidates"] != plan["candidates"]:
            raise RuntimeError("rollout candidates changed after execution planning")
        for item in plan["candidates"]:
            relative = Path(item["relative_path"])
            source = root / relative
            if not any(base in source.parents for base in allowed_roots) or source.suffix.lower() != ".jsonl":
                raise RuntimeError(f"unsafe candidate path for {item['id']}")
            current_stat = source.stat()
            current_identity = (
                current_stat.st_size,
                datetime.fromtimestamp(current_stat.st_mtime, timezone.utc).isoformat(),
            )
            approved_identity = (item["size_bytes"], item["file_mtime_utc"])
            if current_identity != approved_identity or filesystem_id(source, directory=False) != item["file_identity"]:
                raise RuntimeError(f"candidate file changed after execution planning: {item['id']}")
            destination = quarantine / relative
            if quarantine not in destination.parents or ".." in relative.parts:
                raise RuntimeError(f"unsafe quarantine path for {item['id']}")
            ensure_directory(destination.parent)
            for parent in (source.parent, destination.parent):
                for name, identity in directory_ids(parent).items():
                    if move_directories.setdefault(name, identity) != identity:
                        raise RuntimeError("directory changed while moving transcripts")
            require_quarantine_file(source, item)
            move_without_overwrite(source, destination)
            moved.append((source, destination, item))

        manifest["quarantine_directories"] = inspect_quarantine(output_dir, plan)
        write_json(backup_dir / "manifest.json", manifest)
        database_identity(state_path, state_id)
        index_rewritten = rewrite_session_index(
            index_path, candidate_ids, original_index, manifest["session_index_backup_sha256"],
        )
        connection.execute("CREATE TEMP TABLE cleanup_candidate_ids (id TEXT PRIMARY KEY)")
        connection.executemany("INSERT INTO cleanup_candidate_ids(id) VALUES (?)", [(item,) for item in candidate_ids])
        active_job_refs = 0
        if table_columns(connection, "agent_job_items"):
            require_tables(connection, OPTIONAL_STATE_TABLES, "state_5.sqlite")
            active_job_refs = connection.execute(
                "SELECT COUNT(*) FROM agent_job_items "
                "WHERE assigned_thread_id IN (SELECT id FROM cleanup_candidate_ids)"
            ).fetchone()[0]
        if active_job_refs:
            raise RuntimeError("a cleanup candidate became referenced by an agent job")
        database_identity(state_path, state_id)
        connection.execute(
            "DELETE FROM thread_spawn_edges WHERE parent_thread_id IN (SELECT id FROM cleanup_candidate_ids) "
            "OR child_thread_id IN (SELECT id FROM cleanup_candidate_ids)"
        )
        connection.execute("DELETE FROM thread_dynamic_tools WHERE thread_id IN (SELECT id FROM cleanup_candidate_ids)")
        connection.execute("DELETE FROM threads WHERE id IN (SELECT id FROM cleanup_candidate_ids)")
        deleted_threads = connection.execute("SELECT changes()").fetchone()[0]
        if deleted_threads != len(candidate_ids):
            raise RuntimeError(
                f"thread deletion count mismatch: expected {len(candidate_ids)}, got {deleted_threads}"
            )
        database_identity(state_path, state_id)
        connection.commit()
        db_committed = True
    except Exception as exc:
        if not db_committed:
            failures = []
            try:
                connection.rollback()
            except Exception as error:
                failures.append(f"database: {error}")
            if index_rewritten is not None:
                try:
                    restore_index(root, backup_dir, manifest, index_rewritten)
                except Exception as error:
                    failures.append(f"session_index.jsonl: {error}")
            for source, destination, item in reversed(moved):
                try:
                    recheck_directories(source.parent, move_directories)
                    recheck_directories(destination.parent, move_directories)
                    require_quarantine_file(destination, item)
                    move_without_overwrite(destination, source)
                except Exception as error:
                    failures.append(f"{item['id']}: {error}")
            if failures:
                raise RuntimeError(f"{exc}. Manual recovery required for " + ", ".join(failures)) from exc
        raise
    finally:
        connection.close()

    for source, _, _ in moved:
        remove_empty_parents(source.parent, allowed_roots, move_directories)
    state_vacuum = vacuum_and_check(state_path, state_id)
    logs_vacuum = vacuum_and_check(logs_path, database_ids[logs_path.name], "logs")
    result = {
        "status": "success",
        "started_at_utc": result["started_at_utc"],
        "finished_at_utc": utc_now(),
        "cutoff": cutoff.isoformat(),
        "removed_thread_rows": len(candidate_ids),
        "quarantined_transcripts": len(moved),
        "transcript_bytes_pending_purge": plan["stats"]["candidate_bytes"],
        "baseline_candidates": len(baseline_ids),
        "protected_since_baseline": len(baseline_ids - candidate_ids),
        "state_db": state_vacuum,
        "logs_db": logs_vacuum,
        "space_preflight": space_preflight,
        "backup_dir": str(backup_dir),
        "quarantine_dir": str(quarantine),
    }
    write_json(output_dir / "result.json", result)
    write_new(output_dir / "SUCCESS", result["finished_at_utc"])
    lock_path.unlink(missing_ok=True)
    return result


def inspect_quarantine(output: Path, plan: dict[str, Any]) -> dict[str, list[int]]:
    """Check every planned entry without resolving links or walking unplanned directories."""
    quarantine = output / "quarantine"
    directories: dict[str, list[int]] = {}
    children: dict[Path, set[str]] = defaultdict(set)
    files: dict[Path, dict[str, Any]] = {}
    for item in plan["candidates"]:
        relative = Path(item["relative_path"])
        if (
            relative.anchor or ".." in relative.parts or len(relative.parts) < 2
            or relative.parts[0] not in ("sessions", "archived_sessions") or relative.suffix.lower() != ".jsonl"
        ):
            raise RuntimeError("unsafe quarantine candidate path")
        path = quarantine / relative
        if path in files:
            raise RuntimeError("duplicate quarantine candidate path")
        files[path] = item
        while path != quarantine:
            children[path.parent].add(path.name)
            path = path.parent

    if not files and os.path.lexists(quarantine):
        raise RuntimeError("unexpected quarantine directory")
    for directory in [*directory_chain(output), *sorted(children, key=lambda path: len(path.parts))]:
        directories[str(directory)] = filesystem_id(directory, directory=True)
        if directory in children and {entry.name for entry in directory.iterdir()} != children[directory]:
            raise RuntimeError("quarantine contents do not exactly match the verified execution plan")
    for path, item in files.items():
        require_quarantine_file(path, item)
    return directories


def require_quarantine_file(path: Path, item: dict[str, Any]) -> None:
    identity = filesystem_id(path, directory=False)
    if identity != item.get("file_identity") or identity[2] != item["size_bytes"]:
        raise RuntimeError(f"quarantined transcript identity changed: {item['id']}")


def recheck_directories(directory: Path, expected: dict[str, list[int]]) -> None:
    for ancestor in directory_chain(directory):
        if filesystem_id(ancestor, directory=True) != expected.get(str(ancestor)):
            raise RuntimeError("quarantine directory identity changed")


def journal_event(journal, event: str, **details: Any) -> None:
    journal.write(json.dumps({"event": event, "at_utc": utc_now(), **details}) + "\n")
    journal.flush()
    os.fsync(journal.fileno())


def reconcile_purge(output: Path, plan: dict[str, Any], manifest: dict[str, Any]) -> dict[str, list[str]]:
    """Report current observations only. Absence does not prove who deleted a file."""
    observed: dict[str, list[str]] = {"absent": [], "retained": [], "unresolved": []}
    for item in plan["candidates"]:
        path = output / "quarantine" / item["relative_path"]
        try:
            recheck_directories(path.parent, manifest["quarantine_directories"])
            require_quarantine_file(path, item)
            state = "retained"
        except FileNotFoundError:
            state = "absent"
        except (OSError, RuntimeError):
            state = "unresolved"
        observed[state].append(item["id"])
    return observed


def require_completed_run(
    root: Path, output: Path, plan: dict[str, Any], result: dict[str, Any], manifest: dict[str, Any], plan_hash: str
) -> None:
    """A directory under backups is not necessarily one of our completed runs."""
    recheck_directories(output, manifest.get("quarantine_directories", {}))
    success = output / "SUCCESS"
    filesystem_id(success, directory=False)
    if (plan.get("schema_version") != 1 or plan.get("root") != str(root.resolve())
            or result.get("status") != "success"
            or result.get("backup_dir") != str(output / "backup")
            or result.get("quarantine_dir") != str(output / "quarantine")
            or manifest.get("execution_plan_sha256") != plan_hash
            or success.read_text(encoding="utf-8").strip() != result.get("finished_at_utc")
            or os.path.lexists(output / "cleanup.lock") or os.path.lexists(output / "FAILED.json")):
        raise RuntimeError("output is not a completed cleanup run for this root")


def index_thread_ids(path: Path) -> set[str]:
    filesystem_id(path, directory=False)
    with path.open("r", encoding="utf-8") as source:
        return {str(json.loads(line)["id"]) for line in source}


def check_live_state(
    root: Path, backup_dir: Path, plan: dict[str, Any], result: dict[str, Any], manifest: dict[str, Any],
) -> dict[str, Any]:
    """Read fresh evidence both at restart and just before the first irreversible operation."""
    candidates = {str(item["id"]) for item in plan["candidates"]}
    cutoff_ms = int(datetime.fromisoformat(plan["cutoff"]).timestamp() * 1000)
    state_path = root / "state_5.sqlite"
    logs_path = root / "logs_2.sqlite"
    filesystem_id(state_path, directory=False)
    filesystem_id(logs_path, directory=False)
    with closing(connect_readonly(backup_dir / "state_5.sqlite", immutable=True)) as backup:
        before = {
            str(row[0]): (row[1], row[2])
            for row in backup.execute("SELECT id, rollout_path, updated_at_ms FROM threads")
        }
    with closing(connect_readonly(state_path)) as current:
        require_tables(current, STATE_TABLES, state_path.name)
        after = {str(row[0]): row[1] for row in current.execute("SELECT id, rollout_path FROM threads")}
        state_integrity = current.execute("PRAGMA integrity_check").fetchone()[0]
        state_fk_errors = len(list(current.execute("PRAGMA foreign_key_check")))
    with closing(connect_readonly(logs_path)) as logs:
        require_tables(logs, LOG_TABLES, logs_path.name)
        logs_integrity = logs.execute("PRAGMA integrity_check").fetchone()[0]
        logs_fk_errors = len(list(logs.execute("PRAGMA foreign_key_check")))
        current_log_rows = logs.execute("SELECT COUNT(*) FROM logs").fetchone()[0]

    removed = set(before) - set(after)
    protected = set(before) - candidates
    recent = {
        thread_id for thread_id, (_, updated) in before.items()
        if updated is None or int(updated) >= cutoff_ms
    }
    allowed = [root / "sessions", root / "archived_sessions"]
    missing_protected_files = 0
    redirected_protected_files = 0
    for thread_id in protected & set(after):
        original = root / str(before[thread_id][0])
        current_path = resolve_rollout_path(root, str(after[thread_id]))
        if original.resolve() != current_path:
            redirected_protected_files += 1
        if any(base in current_path.parents for base in allowed):
            missing_protected_files += not current_path.is_file()
        elif any(base in original.parents for base in allowed):
            missing_protected_files += 1

    index_path = root / "session_index.jsonl"
    index_required = manifest["session_index_backup_sha256"] is not None
    expected_index = index_thread_ids(backup_dir / index_path.name) - candidates if index_required else set()
    index_present = os.path.lexists(index_path)
    index_ids = index_thread_ids(index_path) if index_present else set()
    result_before = result["logs_db"]["before"]["row_signature"]
    result_after = result["logs_db"]["after"]["row_signature"]
    checks = {
        "removed_exactly_execution_candidates": removed == candidates,
        "removed_count": len(removed),
        "new_threads_after_restart": len(set(after) - set(before)),
        "missing_protected_rows": len(protected - set(after)),
        "missing_recent_rows": len(recent - set(after)),
        "missing_protected_files": missing_protected_files,
        "redirected_protected_files": redirected_protected_files,
        "missing_required_index": index_required and not index_present,
        "missing_protected_index_entries": len(expected_index - index_ids),
        "candidate_files_remaining": sum(os.path.lexists(root / item["relative_path"]) for item in plan["candidates"]),
        "candidate_index_entries_remaining": len(candidates & index_ids),
        "state_integrity": state_integrity,
        "state_foreign_key_errors": state_fk_errors,
        "logs_integrity": logs_integrity,
        "logs_foreign_key_errors": logs_fk_errors,
        "vacuum_preserved_log_signature": result_before == result_after,
        "current_log_rows_not_less_than_post_vacuum": current_log_rows >= result_after[0],
    }
    checks["live_state_valid"] = all((
        checks["removed_exactly_execution_candidates"],
        checks["missing_protected_rows"] == checks["missing_recent_rows"] == 0,
        missing_protected_files == redirected_protected_files == 0,
        not checks["missing_required_index"],
        checks["missing_protected_index_entries"] == 0,
        checks["candidate_files_remaining"] == checks["candidate_index_entries_remaining"] == 0,
        state_integrity == logs_integrity == "ok",
        state_fk_errors == logs_fk_errors == 0,
        checks["vacuum_preserved_log_signature"],
        checks["current_log_rows_not_less_than_post_vacuum"],
    ))
    return checks


def purge_quarantine(
    root: Path, output_dir: Path, *, approved_latest_ids: list[str] | None = None
) -> dict[str, Any]:
    output_dir = validate_output_dir(root, output_dir, must_not_exist=False)
    marker = output_dir / "PURGED"
    journal_path = output_dir / "purge-journal.jsonl"
    if os.path.lexists(marker) or os.path.lexists(journal_path):
        raise FileExistsError("purge already started or marker present. Preserve remaining files for recovery")
    plan_path = output_dir / "execution-plan.json"
    result_path = output_dir / "result.json"
    verification_path = output_dir / "verification.json"
    plan, plan_hash = read_artifact(plan_path)
    result, _ = read_artifact(result_path)
    verification, _ = read_artifact(verification_path)
    if result.get("status") != "success" or result.get("quarantine_purged_at_utc"):
        raise RuntimeError("cleanup result is not eligible for quarantine purge")
    if verification.get("passed") is not True:
        raise RuntimeError("post-restart verification has not passed")
    if verification.get("execution_plan_sha256") != plan_hash:
        raise RuntimeError("verification does not match the execution plan")
    expected_ids = sorted(str(item["id"]) for item in plan["candidates"])
    if verification.get("candidate_ids") != expected_ids or verification.get("quarantine_mode") != "retained":
        raise RuntimeError("verification is not for the retained candidate quarantine")

    require_latest_approval(plan, approved_latest_ids)
    filesystem_id(output_dir / "backup", directory=True)
    manifest, manifest_hash = read_artifact(output_dir / "backup" / "manifest.json")
    if (
        verification.get("manifest_sha256") != manifest_hash
        or manifest.get("execution_plan_sha256") != plan_hash
        or verification.get("manifest_identity") != filesystem_id(output_dir / "backup" / "manifest.json", directory=False)
    ):
        raise RuntimeError("verification does not match the backup manifest")
    require_completed_run(root, output_dir, plan, result, manifest, plan_hash)
    directories = inspect_quarantine(output_dir, plan)
    if directories != manifest.get("quarantine_directories"):
        raise RuntimeError("quarantine directory identity changed")

    quarantine = output_dir / "quarantine"
    purged_bytes = 0
    require_backups(output_dir / "backup", manifest)
    live = check_live_state(root.resolve(), output_dir / "backup", plan, result, manifest)
    if not live["live_state_valid"]:
        raise RuntimeError("current live state failed verification. Preserve the quarantine")
    if (
        os.path.lexists(marker) or read_artifact(verification_path)[0] != verification
        or read_artifact(output_dir / "backup" / "manifest.json")[1] != manifest_hash
        or read_artifact(plan_path)[1] != plan_hash
    ):
        raise RuntimeError("purge marker or verification changed during preflight")
    with journal_path.open("x", encoding="utf-8") as journal:
        journal_event(journal, "started", execution_plan_sha256=plan_hash, candidate_ids=expected_ids)
        try:
            for item in plan["candidates"]:
                path = quarantine / item["relative_path"]
                journal_event(journal, "intent", id=item["id"])
                recheck_directories(path.parent, directories)
                require_quarantine_file(path, item)
                path.unlink()
                journal_event(journal, "deleted", id=item["id"])
                purged_bytes += item["size_bytes"]
            for directory in sorted(map(Path, directories), key=lambda path: len(path.parts), reverse=True):
                if directory == quarantine or quarantine in directory.parents:
                    recheck_directories(directory, directories)
                    directory.rmdir()
            recheck_directories(output_dir, directories)
            result["quarantine_purged_at_utc"] = utc_now()
            result["purged_transcript_bytes"] = purged_bytes
            result["transcript_bytes_pending_purge"] = 0
            write_json(result_path, result)
            write_new(marker, result["quarantine_purged_at_utc"])
            journal_event(journal, "completed", purged_bytes=purged_bytes)
        except Exception as exc:
            journal_event(journal, "recovery-required", error_type=type(exc).__name__,
                          observed=reconcile_purge(output_dir, plan, manifest))
            raise
    return result


def parse_cutoff(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("cutoff must include an explicit timezone offset")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.home() / ".codex")
    parser.add_argument("--cutoff", type=parse_cutoff)
    parser.add_argument("--plan-output", type=Path)
    parser.add_argument("--project-cwd", action="append")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--purge-quarantine", action="store_true")
    parser.add_argument("--ack-app-stopped", action="store_true")
    parser.add_argument("--ack-verified", action="store_true")
    parser.add_argument("--approve-latest-id", action="append", help="Explicitly approved latest thread ID (repeatable)")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--baseline-sha256")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    if args.purge_quarantine:
        if not args.ack_verified:
            parser.error("--purge-quarantine requires --ack-verified")
        if not args.output_dir:
            parser.error("--purge-quarantine requires --output-dir")
        try:
            result = purge_quarantine(args.root, args.output_dir, approved_latest_ids=args.approve_latest_id)
        except Exception as exc:
            print(f"purge failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        print(json.dumps({"status": "purged", "purged_transcript_bytes": result["purged_transcript_bytes"]}))
        return 0

    if args.cutoff is None:
        parser.error("--cutoff is required for planning and execution")
    if not args.execute:
        plan = build_plan(args.root, args.cutoff, args.project_cwd)
        baseline_hash = write_new_json(args.plan_output, plan) if args.plan_output else None
        print(
            json.dumps(
                {
                    "status": "dry-run",
                    "baseline_sha256": baseline_hash,
                    "cutoff": plan["cutoff"],
                    "candidate_count": plan["stats"]["final_candidates"],
                    "candidate_mb": round(plan["stats"]["candidate_bytes"] / 1048576, 2),
                    "protected_thread_rows": plan["stats"]["protected_thread_rows"],
                    "unmapped_files_preserved": plan["stats"]["unmapped_files_preserved"],
                },
                ensure_ascii=False,
            )
        )
        return 0

    if not args.ack_app_stopped:
        parser.error("--execute requires --ack-app-stopped")
    if not args.baseline or not args.output_dir or not args.baseline_sha256:
        parser.error("--execute requires --baseline, --baseline-sha256 and --output-dir")
    try:
        result = execute_cleanup(
            args.root, args.cutoff, args.output_dir, args.baseline,
            baseline_sha256=args.baseline_sha256, approved_latest_ids=args.approve_latest_id,
        )
    except Exception as exc:
        print(f"cleanup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if result["status"] == "no-op":
        print(
            json.dumps(
                {
                    "status": result["status"],
                    "reason": result["reason"],
                    "candidate_count": result["candidate_count"],
                }
            )
        )
    else:
        print(
            json.dumps(
                {
                    "status": result["status"],
                    "removed_thread_rows": result["removed_thread_rows"],
                    "quarantined_transcripts": result["quarantined_transcripts"],
                }
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
