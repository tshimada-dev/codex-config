#!/usr/bin/env python3
"""Snapshot, install and verify a single promoted Skill before old-Skill removal."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any


SCHEMA_VERSION = 1
SKILL_NAME_PATTERN = re.compile(r"^codex-[a-z0-9-]+$")
IGNORED_FILE_NAMES = {".DS_Store", "Thumbs.db"}
IGNORED_SUFFIXES = {".pyc", ".pyo"}
SENSITIVE_NAME = re.compile(
    r"(?:^|[^a-z0-9])(?:o?auth2?|authrc|authentication|authorization|credentials?|secrets?|passwords?|passwd|"
    r"cookies?|(?:access|refresh|bearer|session|id)?tokens?|(?:client|app)secrets?|api[_-]?key|private[_-]?key|id_(?:rsa|dsa|ecdsa|ed25519)|"
    r"netrc|npmrc|pypirc|pem|key|p12|pfx|ppk|envrc)(?:$|[^a-z0-9])", re.I,
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_ignored(relative_path: Path) -> bool:
    return (
        relative_path.name in IGNORED_FILE_NAMES
        or relative_path.suffix.casefold() in IGNORED_SUFFIXES
    )


def is_sensitive_looking(relative_path: Path) -> bool:
    return any(
        part.casefold().startswith(".env") or re.search(r"\.env(?:$|[^a-z0-9])", part, re.I)
        or SENSITIVE_NAME.search(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", part))
        for part in relative_path.parts
    )


def reject_link(path: Path) -> None:
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        raise RuntimeError(f"unsupported link: {path}")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1)):
        raise RuntimeError(f"unsupported link: {path}")
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise RuntimeError(f"unsupported file type: {path}")


def resolve_unlinked(path: Path) -> Path:
    if ".." in path.parts:
        raise ValueError("paths containing '..' are not supported")
    absolute = path.absolute()
    for part in reversed(absolute.parents):
        reject_link(part)
    reject_link(absolute)
    return absolute.resolve()


def file_record(path: Path) -> dict[str, Any]:
    info = path.stat()
    return {"size_bytes": info.st_size, "sha256": sha256(path),
            "executable": info.st_mode & 0o111 if os.name == "posix" else 0}


def identity(path: Path) -> list[int]:
    info = path.lstat()
    return [info.st_dev, info.st_ino]


@contextmanager
def install_lock(codex_home: Path):
    """Shared create-exclusive lock protocol with scripts/install.ps1."""
    lock = resolve_unlinked(codex_home / ".codex-config-install.lock")
    owner = uuid.uuid4().hex.encode()
    try:
        with lock.open("xb") as handle:
            handle.write(owner)
    except FileExistsError as exc:
        raise RuntimeError("Codex home install lock already exists") from exc
    try:
        yield
    finally:
        reject_link(lock)
        if lock.stat().st_size != len(owner) or lock.read_bytes() != owner:
            raise RuntimeError("install lock ownership changed")
        lock.unlink()


def snapshot_tree(path: Path) -> dict[str, Any]:
    root = resolve_unlinked(path)
    if is_sensitive_looking(root):
        raise RuntimeError("refusing sensitive-looking root")
    if not root.is_dir():
        raise FileNotFoundError(root)
    files: dict[str, dict[str, Any]] = {}
    noise = {}
    directories = []
    sensitive_paths: list[str] = []
    pending = [root]
    while pending:
        for item in sorted(pending.pop().iterdir()):
            reject_link(item)
            relative = item.relative_to(root)
            key = relative.as_posix()
            if item.name.casefold() == ".git":
                raise RuntimeError("unexpected .git in Skill tree")
            if is_sensitive_looking(relative):
                sensitive_paths.append(key)
            elif item.is_dir():
                directories.append(key)
                pending.append(item)
            elif item.is_file():
                inventory = noise if is_ignored(relative) else files
                inventory[key] = file_record(item)
    return {
        "schema_version": SCHEMA_VERSION,
        "root": str(root),
        "identity": identity(root),
        "directories": sorted(directories),
        "runtime_files": noise,
        "files": files,
        "sensitive_paths": sorted(sensitive_paths),
    }


def write_json(path: Path, value: Any) -> None:
    path = resolve_unlinked(path)
    if is_sensitive_looking(path):
        raise RuntimeError("refusing sensitive-looking snapshot output")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    with temp.open("x", encoding="utf-8") as target:
        target.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    os.replace(temp, path)


def write_snapshot(source_path: Path, output_path: Path) -> dict[str, Any]:
    snapshot = checked_snapshot(source_path, "source skill")
    output = resolve_unlinked(output_path)
    if is_sensitive_looking(output):
        raise RuntimeError("refusing sensitive-looking snapshot output")
    if output.is_relative_to(Path(snapshot["root"])):
        raise RuntimeError("snapshot output must be outside the source Skill")
    snapshot["snapshot_path"] = str(output)
    data = (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as handle:
        handle.write(data)
    return {**snapshot, "source_sha256": hashlib.sha256(data).hexdigest()}


def git_bytes(repo_root: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo_root), *arguments],
        capture_output=True,
    )
    if result.returncode:
        raise RuntimeError(f"git {arguments[0]} failed")
    return result.stdout


def run_git(repo_root: Path, *arguments: str) -> str:
    return git_bytes(repo_root, *arguments).decode("utf-8")


def require_direct_child(path: Path, parent: Path, label: str) -> None:
    if path.parent != parent:
        raise ValueError(f"{label} must be a direct child of {parent}")


def compare_snapshots(expected: dict[str, Any], actual: dict[str, Any], label: str) -> None:
    if expected.get("schema_version") != SCHEMA_VERSION:
        raise RuntimeError(f"{label} snapshot uses an unsupported schema_version")
    if expected.get("root") != actual.get("root"):
        raise RuntimeError(f"{label} snapshot root does not match")
    if any(expected.get(field) != actual[field] for field in ("identity", "files", "directories", "runtime_files")):
        raise RuntimeError(f"{label} changed after the approved snapshot")
    if expected.get("sensitive_paths") != actual.get("sensitive_paths"):
        raise RuntimeError(f"{label} sensitive-path inventory changed after the approved snapshot")


def skill_paths(repo_root: Path, codex_home: Path, skill_name: str) -> tuple[Path, Path]:
    if not SKILL_NAME_PATTERN.fullmatch(skill_name):
        raise ValueError("promoted skill name must match codex-[a-z0-9-]+")
    repo_skill = resolve_unlinked(repo_root / "skills" / skill_name)
    target = resolve_unlinked(codex_home / "skills" / skill_name)
    if target.is_relative_to(repo_skill) or repo_skill.is_relative_to(target):
        raise ValueError("repository and installed skill must be separate")
    return repo_skill, target


def checked_snapshot(path: Path, label: str) -> dict[str, Any]:
    snapshot = snapshot_tree(path)
    if snapshot["sensitive_paths"]:
        raise RuntimeError(f"{label} contains sensitive-looking files")
    return snapshot


def check_source(old_skill_path: Path, target: Path, source_snapshot_path: Path, source_sha256: str) -> dict[str, Any]:
    old_skill = resolve_unlinked(old_skill_path)
    require_direct_child(old_skill, target.parent, "old skill")
    path = resolve_unlinked(source_snapshot_path)
    if is_sensitive_looking(path) or path.is_relative_to(old_skill) or path.is_relative_to(target):
        raise RuntimeError("refusing sensitive-looking or internal source snapshot")
    actual = checked_snapshot(old_skill, "old skill")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != source_sha256:
        raise RuntimeError("source snapshot digest does not match")
    expected = json.loads(raw)
    if not source_snapshot_path.is_absolute() or expected.get("snapshot_path") != str(path):
        raise RuntimeError("source snapshot path does not match")
    compare_snapshots(expected, actual, "old skill")
    return actual


def committed_skill(repo_skill: Path, expected_commit: str) -> dict[str, tuple[str, bytes]]:
    """Derive install bytes from pinned Git blobs and their checkout attributes."""
    root = repo_skill.parents[1]
    worktree = checked_snapshot(repo_skill, "repository skill")["files"]
    if run_git(root, "rev-parse", "--show-prefix").strip():
        raise RuntimeError("expected the repository root")
    if run_git(root, "rev-parse", "HEAD").strip() != expected_commit:
        raise RuntimeError("repository HEAD does not match the expected full commit")
    prefix = f"skills/{repo_skill.name}/"
    entries = run_git(root, "ls-tree", "-r", "-z", expected_commit, "--", prefix)
    objects = {}
    for record in entries.split("\0"):
        if not record:
            continue
        metadata, path = record.split("\t", 1)
        mode, kind, oid = metadata.split()
        name = path.removeprefix(prefix)
        if (not path.startswith(prefix) or mode not in {"100644", "100755"} or kind != "blob"
                or any(part in {"", ".", "..", ".git"} or part.endswith((" ", ".")) for part in name.split("/"))
                or "__pycache__" in Path(name).parts or "\\" in name or ":" in name
                or is_sensitive_looking(Path(name)) or is_ignored(Path(name))):
            raise RuntimeError("unsupported or sensitive-looking committed path")
        objects[name] = (mode, oid)
    if "SKILL.md" not in objects or len({name.casefold() for name in objects}) != len(objects):
        raise RuntimeError("invalid committed Skill tree")
    if worktree.keys() != objects.keys() or run_git(
        root, "status", "--porcelain", "--untracked-files=all", "--", prefix
    ):
        raise RuntimeError("repository skill must be fully tracked and committed")

    blobs = {}
    for name, (mode, oid) in objects.items():
        data = git_bytes(root, "cat-file", "blob", oid)
        attrs = run_git(root, "check-attr", f"--source={expected_commit}", "-z", "text", "eol", "--", prefix + name)
        text, eol = attrs.split("\0")[2::3]
        binary = text == "unset" or b"\0" in data
        # Status alone misses assume-unchanged and skip-worktree edits.
        actual = worktree[name]["sha256"]
        if actual != hashlib.sha256(data).hexdigest():
            if binary:
                matches = False
            elif text in {"set", "auto"} or eol in {"lf", "crlf"}:
                matches = (repo_skill / name).read_bytes().replace(b"\r\n", b"\n") == data
            else:
                # Legacy core.autocrlf checkout with no per-file attributes.
                matches = actual == hashlib.sha256(data.replace(b"\n", b"\r\n")).hexdigest()
            if not matches:
                raise RuntimeError("repository skill differs from committed content")
        if not binary and eol == "crlf":
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        blobs[name] = (mode, data)
    return blobs


def file_inventory(blobs: dict[str, tuple[str, bytes]]) -> dict[str, Any]:
    return {name: {"sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data),
                   "executable": 0o111 if os.name == "posix" and mode == "100755" else 0}
            for name, (mode, data) in blobs.items()}


def read_manifest(path: Path) -> tuple[dict[str, Any], bytes]:
    path = resolve_unlinked(path)
    if not path.exists():
        return {"schema_version": 1, "managed_files": []}, b""
    raw = path.read_bytes()
    if not raw.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
        raise RuntimeError("unsupported or legacy managed manifest; review scripts/install.ps1 sync "
                           "from a checkout without the new Skill before starting promotion")
    manifest = json.loads(raw)
    files = manifest.get("managed_files")
    if (manifest.get("schema_version") != 1 or not isinstance(files, list)
            or not isinstance(manifest.get("skill_commits", {}), dict)
            or not isinstance(manifest.get("skill_snapshots", {}), dict)
            or any(not isinstance(p, str) or "\\" in p or ":" in p
                   or any(part in {"", ".", ".."} for part in p.split("/")) for p in files)
            or len({p.casefold() for p in files}) != len(files)):
        raise RuntimeError("invalid managed file manifest")
    return manifest, raw


def verify_installed_skill(
    *, repo_root: Path, skill_name: str, codex_home: Path, expected_commit: str,
) -> dict[str, Any]:
    repo_skill, target = skill_paths(repo_root, codex_home, skill_name)
    blobs = committed_skill(repo_skill, expected_commit)
    if checked_snapshot(target, "installed skill")["files"] != file_inventory(blobs):
        raise RuntimeError("installed skill tree does not exactly match the committed repository skill")
    manifest, _ = read_manifest(codex_home / ".codex-config-managed-files")
    source_commit = manifest.get("skill_commits", {}).get(skill_name, manifest.get("source_commit"))
    if source_commit != expected_commit:
        raise RuntimeError("managed file manifest commit does not match repository HEAD")
    prefix = f"skills/{skill_name}/"
    managed = {p for p in manifest["managed_files"] if p.casefold().startswith(prefix)}
    if managed != {prefix + name for name in blobs}:
        raise RuntimeError("managed file manifest does not exactly cover the promoted skill")
    return {
        "status": "verified", "installed_skill_verified": True, "source_commit": source_commit,
        "skill_name": skill_name, "repo_skill": str(repo_skill), "installed_skill": str(target),
        "managed_skill_files": len(blobs),
    }


def install_skill(*, codex_home: Path, apply: str | None = None, **options: Any) -> dict[str, Any]:
    if apply is None:
        if os.path.lexists(resolve_unlinked(codex_home / ".codex-config-install.lock")):
            raise RuntimeError("Codex home install lock already exists")
        return _install_skill(codex_home=codex_home, **options)
    with install_lock(codex_home):
        return _install_skill(codex_home=codex_home, apply=apply, **options)


def _install_skill(
    *, repo_root: Path, skill_name: str, codex_home: Path, expected_commit: str,
    old_skill_path: Path, source_snapshot_path: Path, source_sha256: str, apply: str | None = None,
) -> dict[str, Any]:
    repo_skill, target = skill_paths(repo_root, codex_home, skill_name)
    source = check_source(old_skill_path, target, source_snapshot_path, source_sha256)
    blobs = committed_skill(repo_skill, expected_commit)
    desired = file_inventory(blobs)
    previous = checked_snapshot(target, "installed skill") if target.exists() else None
    existing = previous["files"] if previous else {}
    if existing.keys() - desired.keys():
        raise RuntimeError("unexpected installed files; refusing to prune")
    manifest_path = target.parents[1] / ".codex-config-managed-files"
    manifest, raw = read_manifest(manifest_path)
    prefix = f"skills/{skill_name}/"
    paths = {prefix + name for name in desired}
    if any(p.casefold().startswith(prefix) and p not in paths for p in manifest["managed_files"]):
        raise RuntimeError("unexpected managed paths; refusing to prune")
    state = [str(repo_skill), expected_commit, source, source_sha256, desired,
             str(target), previous, hashlib.sha256(raw).hexdigest()]
    approval = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    if apply is None:
        return {
            "status": "preview", "approval": approval, "source_commit": expected_commit,
            "installed_skill": str(target), "manifest": str(manifest_path), "previous": previous,
            "create": sorted(desired.keys() - existing.keys()),
            "overwrite": sorted(name for name in existing if existing[name] != desired[name]),
        }
    if apply != approval:
        raise RuntimeError("install approval does not match the current source, target, commit or manifest")

    # Stage outside skills/. Keep a recoverable previous tree even after a successful swap.
    staging = Path(tempfile.mkdtemp(prefix=".promotion-", dir=target.parents[1]))
    incoming, backup = staging / "incoming", staging / "previous"
    for name, (mode, data) in blobs.items():
        path = incoming / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(data)
        if mode == "100755":
            path.chmod(0o755)
    if checked_snapshot(incoming, "staged skill")["files"] != desired:
        raise RuntimeError("staged Skill differs from the expected commit")
    # Repeat the read-only preflight immediately before touching the approved tree.
    args = dict(repo_root=repo_root, skill_name=skill_name, codex_home=codex_home, expected_commit=expected_commit)
    latest = _install_skill(**args, old_skill_path=old_skill_path, source_snapshot_path=source_snapshot_path,
                            source_sha256=source_sha256)
    if latest["approval"] != approval:
        raise RuntimeError("install approval expired while staging")
    manifest["managed_files"] = sorted(set(manifest["managed_files"]) | paths)
    manifest.setdefault("skill_commits", {})[skill_name] = expected_commit
    manifest.setdefault("skill_snapshots", {})[skill_name] = source_sha256
    if previous is not None:
        target.rename(backup)
    try:
        incoming.rename(target)
        try:
            write_json(manifest_path, manifest)
        except BaseException:
            target.rename(incoming)
            raise
    except BaseException:
        if previous is not None:
            backup.rename(target)
        raise
    result = verify_installed_skill(**args)
    result["backup"] = str(backup) if previous is not None else None
    return result


def _verified_promotion(
    *, repo_root: Path, skill_name: str, codex_home: Path, expected_commit: str,
    old_skill_path: Path, source_snapshot_path: Path, source_sha256: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    _, target = skill_paths(repo_root, codex_home, skill_name)
    if resolve_unlinked(old_skill_path) == target:
        raise ValueError("old skill path must differ from the promoted installed skill")
    result = verify_installed_skill(
        repo_root=repo_root, skill_name=skill_name, codex_home=codex_home, expected_commit=expected_commit,
    )
    manifest, _ = read_manifest(codex_home / ".codex-config-managed-files")
    if manifest.get("skill_snapshots", {}).get(skill_name) != source_sha256:
        raise RuntimeError("source snapshot is not the one recorded at installation")
    # Check the source last. Git and installed-tree verification can take time.
    source = check_source(old_skill_path, target, source_snapshot_path, source_sha256)
    result.update(ready_for_old_skill_removal=True, old_skill=source["root"], old_skill_files=len(source["files"]))
    return result, source


def verify_promotion(**options: Any) -> dict[str, Any]:
    result, _ = _verified_promotion(**options)
    return result


def remove_old_skill(*, confirm_remove: bool, **options: Any) -> dict[str, Any]:
    """Move out of discovery first, then remove only the audited entries."""
    if not confirm_remove:
        raise RuntimeError("explicit old Skill removal authorization required")
    with install_lock(options["codex_home"]):
        result, expected = _verified_promotion(**options)
        old = Path(result["old_skill"])
        target = Path(result["installed_skill"])
        staging = Path(tempfile.mkdtemp(prefix=".promotion-", dir=target.parents[1]))
        isolated = staging / "quarantine"
        old.rename(isolated)
        try:
            actual = checked_snapshot(isolated, "quarantined skill")
            compare_snapshots(expected, {**actual, "root": str(old)}, "old skill")
            if os.path.lexists(old) or identity(isolated) != expected["identity"]:
                raise RuntimeError("old skill identity changed during quarantine")
        except BaseException:
            # Never replace a new source or restore a substituted link.
            if (not os.path.lexists(old) and resolve_unlinked(isolated) == isolated
                    and identity(isolated) == expected["identity"]):
                isolated.rename(old)
            else:
                raise RuntimeError(f"cannot restore safely, inspect quarantine at {isolated}")
            raise

        # A new file is never recursively swept up. Preserve any remainder on interruption.
        for name, record in (expected["files"] | expected["runtime_files"]).items():
            path = resolve_unlinked(isolated / name)
            if not path.is_relative_to(isolated) or file_record(path) != record:
                raise RuntimeError(f"quarantine changed, inspect {isolated}")
            path.unlink()
        for name in reversed(expected["directories"]):
            resolve_unlinked(isolated / name).rmdir()
        isolated.rmdir()
        staging.rmdir()
        if os.path.lexists(old):
            raise RuntimeError("old Skill path was recreated; inspect it manually")
        result.pop("ready_for_old_skill_removal")
        result["old_skill_removed"] = True
        return result


def main() -> int:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("inspect").add_argument("--path", type=Path, required=True)
    snapshot_parser = subparsers.add_parser("snapshot")
    snapshot_parser.add_argument("--path", type=Path, required=True)
    snapshot_parser.add_argument("--output", type=Path, required=True)
    snapshot_parser.add_argument("--codex-home", type=Path, required=True)

    for command in ("install", "verify-install", "verify-removal", "remove-old"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--repo-root", type=Path, required=True)
        sub.add_argument("--skill-name", required=True)
        sub.add_argument("--codex-home", type=Path, required=True)
        sub.add_argument("--expected-commit", required=True)
        if command != "verify-install":
            sub.add_argument("--old-skill-path", type=Path, required=True)
            sub.add_argument("--source-snapshot", type=Path, dest="source_snapshot_path", required=True)
            sub.add_argument("--source-sha256", required=True)
        if command == "remove-old":
            sub.add_argument("--confirm-remove", action="store_true", required=True)
        if command == "install":
            sub.add_argument("--apply", metavar="APPROVAL", help="Apply an unchanged, reviewed preview digest")

    args = parser.parse_args()
    try:
        if args.command in {"snapshot", "inspect"}:
            if not args.path.is_absolute():
                raise ValueError("absolute paths required")
            if args.command == "snapshot":
                if not args.output.is_absolute() or not args.codex_home.is_absolute():
                    raise ValueError("absolute paths required")
                read_manifest(args.codex_home / ".codex-config-managed-files")
                result = write_snapshot(args.path, args.output)
            else:
                result = snapshot_tree(args.path)
            summary = {
                "status": "snapshotted" if args.command == "snapshot" else "inspected",
                "root": result["root"],
                "file_count": len(result["files"]),
                "sensitive_paths": result["sensitive_paths"],
                "output": result.get("snapshot_path"), "source_sha256": result.get("source_sha256"),
            }
        else:
            actions = {"install": install_skill, "verify-install": verify_installed_skill,
                       "verify-removal": verify_promotion, "remove-old": remove_old_skill}
            options = vars(args).copy()
            action = actions[options.pop("command")]
            summary = action(**options)
    except Exception as exc:
        print(f"audit failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
