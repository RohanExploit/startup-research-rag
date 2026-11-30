#!/usr/bin/env python3
"""Idempotent, checkpointed Google Drive backup sync for startup-research-rag.

Uploads:
  1. ``startup-research-rag.bundle`` (full lossless git bundle of all refs)
  2. ``startup-research-rag-snapshot.zip`` (clean HEAD archive)
  3. In ``--mode full``, mirrors all git-tracked repository files (excluding
     ``.git/`` and ``.agents/``) into matching Google Drive subdirectories.

All temporary archives are built inside a ``tempfile.TemporaryDirectory`` so
nothing is left behind in the repository working tree. Progress is persisted
atomically to an external JSON checkpoint manifest so interrupted runs resume
cleanly without creating duplicate folders or files.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

FOLDER_MIME = "application/vnd.google-apps.folder"
DEFAULT_GDRIVE_FALLBACK = "/opt/antigravity/plugins/gdrive/skills/gdrive/scripts/gdrive"
DEFAULT_MANIFEST_PATH = Path.home() / ".cache" / "startup-research-rag" / "gdrive_backup_manifest.json"
EXCLUDED_TOP_LEVEL_DIRS = {".git", ".agents"}
TEXT_ID_RE = re.compile(r"\bID:\s*([A-Za-z0-9_-]+)")

TRANSIENT_ERROR_TOKENS = (
    "429",
    "500",
    "502",
    "503",
    "504",
    "ratelimitexceeded",
    "userratelimitexceeded",
    "rate limit",
    "quota exceeded",
    "backenderror",
    "backend error",
    "internal error",
    "timeout",
    "timed out",
    "temporarily unavailable",
    "connection reset",
    "broken pipe",
    "eof",
    "tls handshake",
)


class GDriveError(RuntimeError):
    """Raised when a gdrive CLI invocation fails."""

    def __init__(self, message: str, returncode: int = 1, stderr: str = "") -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stderr = stderr


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> tuple[str, int]:
    hasher = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            hasher.update(chunk)
            size += len(chunk)
    return hasher.hexdigest(), size


def detect_repo_root(explicit_root: str | None) -> Path:
    if explicit_root:
        root = Path(explicit_root).expanduser().resolve()
        if not root.is_dir():
            raise SystemExit(f"Error: --repo-root is not a directory: {root}")
        return root
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            text=True,
            stderr=subprocess.PIPE,
        ).strip()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Error: failed to auto-detect git repo root: {exc.stderr.strip()}") from exc
    return Path(out).resolve()


def detect_gdrive_bin(explicit_bin: str | None) -> str:
    if explicit_bin:
        resolved = shutil.which(explicit_bin) or explicit_bin
        if not Path(resolved).is_file():
            raise SystemExit(f"Error: --gdrive-bin not found: {explicit_bin}")
        return str(resolved)
    found = shutil.which("gdrive")
    if found:
        return found
    if Path(DEFAULT_GDRIVE_FALLBACK).is_file():
        return DEFAULT_GDRIVE_FALLBACK
    raise SystemExit(
        "Error: could not locate 'gdrive' CLI on PATH or at "
        f"{DEFAULT_GDRIVE_FALLBACK}"
    )


def validate_workers(value: str) -> int:
    try:
        workers = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"workers must be an integer, got {value!r}") from exc
    if not 1 <= workers <= 4:
        raise argparse.ArgumentTypeError("workers must be between 1 and 4 (inclusive)")
    return workers


def is_transient_error(stderr: str, stdout: str) -> bool:
    combined = f"{stderr}\n{stdout}".lower()
    return any(token in combined for token in TRANSIENT_ERROR_TOKENS)


def is_not_found_error(stderr: str, stdout: str) -> bool:
    combined = f"{stderr}\n{stdout}".lower()
    return "404" in combined or "not found" in combined or "filenotfound" in combined


class GDriveClient:
    """Thin, retry-hardened wrapper around the gdrive CLI."""

    def __init__(self, gdrive_bin: str, max_retries: int = 6, base_delay: float = 1.5) -> None:
        self.gdrive_bin = gdrive_bin
        self.max_retries = max_retries
        self.base_delay = base_delay

    def _run_raw(self, args: list[str], *, retry: bool = True) -> str:
        cmd = [self.gdrive_bin, *args, "--json"]
        attempts = self.max_retries if retry else 1
        last_err: GDriveError | None = None

        for attempt in range(1, attempts + 1):
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=180,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                last_err = GDriveError(
                    f"Command timed out: {' '.join(cmd)}", returncode=124, stderr=str(exc)
                )
                if attempt < attempts:
                    self._sleep_backoff(attempt)
                    continue
                raise last_err from exc

            if proc.returncode == 0:
                return proc.stdout.strip()

            last_err = GDriveError(
                f"gdrive failed (rc={proc.returncode}): {' '.join(cmd)}\n"
                f"stderr: {proc.stderr.strip()}\nstdout: {proc.stdout.strip()}",
                returncode=proc.returncode,
                stderr=proc.stderr,
            )
            if attempt < attempts and is_transient_error(proc.stderr, proc.stdout):
                self._sleep_backoff(attempt)
                continue
            raise last_err

        assert last_err is not None
        raise last_err

    def run_json(self, args: list[str], *, retry: bool = True) -> Any:
        raw = self._run_raw(args, retry=retry)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GDriveError(
                f"Non-JSON output from {self.gdrive_bin} {' '.join(args)} --json: {raw[:300]}"
            ) from exc

    def _run_mutate(
        self,
        args: list[str],
        *,
        fallback_name: str,
        fallback_mime: str = "",
        fallback_id: str | None = None,
    ) -> dict[str, Any]:
        raw = self._run_raw(args, retry=True)
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed.get("id"):
                    return parsed
            except json.JSONDecodeError:
                pass
            match = TEXT_ID_RE.search(raw)
            if match:
                return {
                    "id": match.group(1),
                    "name": fallback_name,
                    "mimeType": fallback_mime,
                }
        if fallback_id:
            return {
                "id": fallback_id,
                "name": fallback_name,
                "mimeType": fallback_mime,
            }
        raise GDriveError(
            f"Could not extract Drive ID from {self.gdrive_bin} {' '.join(args)}: {raw[:300]}"
        )

    def _sleep_backoff(self, attempt: int) -> None:
        delay = min(30.0, self.base_delay * (2 ** (attempt - 1))) + random.uniform(0.1, 0.75)
        time.sleep(delay)

    def info(self, file_id: str) -> dict[str, Any]:
        data = self.run_json(["readonly", "info", file_id])
        if not isinstance(data, dict):
            raise GDriveError(f"Unexpected info payload for {file_id}: {data!r}")
        return data

    def ls(self, folder_id: str) -> list[dict[str, Any]]:
        data = self.run_json(["readonly", "ls", folder_id, "--max", "0"])
        if data is None:
            return []
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict) and isinstance(data.get("files"), list):
            return [item for item in data["files"] if isinstance(item, dict)]
        raise GDriveError(f"Unexpected ls payload for {folder_id}: {data!r}")

    def mkdir(self, name: str, parent_id: str | None = None) -> dict[str, Any]:
        args = ["mutate", "mkdir", name]
        if parent_id:
            args.extend(["--parent", parent_id])
        return self._run_mutate(args, fallback_name=name, fallback_mime=FOLDER_MIME)

    def upload(self, local_path: Path, parent_id: str) -> dict[str, Any]:
        args = ["mutate", "upload", str(local_path), "--parent", parent_id]
        return self._run_mutate(args, fallback_name=local_path.name)

    def update(self, file_id: str, local_path: Path) -> dict[str, Any]:
        args = ["mutate", "update", file_id, str(local_path)]
        return self._run_mutate(args, fallback_name=local_path.name, fallback_id=file_id)


class ManifestStore:
    """Thread-safe, atomically persisted checkpoint manifest."""

    def __init__(self, path: Path, folder_name: str, dry_run: bool = False) -> None:
        self.path = path
        self.folder_name = folder_name
        self.dry_run = dry_run
        self._lock = threading.Lock()
        self.data: dict[str, Any] = self._load_or_init()

    def _empty(self) -> dict[str, Any]:
        return {
            "version": 1,
            "folder_name": self.folder_name,
            "root_folder_id": None,
            "root_folder_url": None,
            "updated_at_utc": utc_now_iso(),
            "folders": {},
            "archives": {},
            "files": {},
        }

    def _load_or_init(self) -> dict[str, Any]:
        if not self.path.is_file():
            return self._empty()
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[warn] Ignoring unreadable manifest {self.path}: {exc}", file=sys.stderr)
            return self._empty()
        if not isinstance(loaded, dict) or loaded.get("folder_name") != self.folder_name:
            return self._empty()
        base = self._empty()
        base.update(loaded)
        for key in ("folders", "archives", "files"):
            if not isinstance(base.get(key), dict):
                base[key] = {}
        return base

    def save(self) -> None:
        if self.dry_run:
            return
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        self.data["updated_at_utc"] = utc_now_iso()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.parent / f".{self.path.name}.tmp.{os.getpid()}.{threading.get_ident()}"
        payload = json.dumps(self.data, indent=2, sort_keys=True) + "\n"
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.path)

    def set_root(self, folder_id: str, url: str) -> None:
        with self._lock:
            self.data["root_folder_id"] = folder_id
            self.data["root_folder_url"] = url
            if not self.dry_run:
                self._save_locked()

    def set_folder(self, rel_dir: str, folder_id: str) -> None:
        with self._lock:
            self.data["folders"][rel_dir] = folder_id
            if not self.dry_run:
                self._save_locked()

    def set_archive(self, name: str, record: dict[str, Any]) -> None:
        with self._lock:
            self.data["archives"][name] = record
            if not self.dry_run:
                self._save_locked()

    def set_file(self, rel_path: str, record: dict[str, Any]) -> None:
        with self._lock:
            self.data["files"][rel_path] = record
            if not self.dry_run:
                self._save_locked()

    def get_folder(self, rel_dir: str) -> str | None:
        with self._lock:
            val = self.data["folders"].get(rel_dir)
            return val if isinstance(val, str) and val else None

    def get_archive(self, name: str) -> dict[str, Any] | None:
        with self._lock:
            val = self.data["archives"].get(name)
            return dict(val) if isinstance(val, dict) else None

    def get_file(self, rel_path: str) -> dict[str, Any] | None:
        with self._lock:
            val = self.data["files"].get(rel_path)
            return dict(val) if isinstance(val, dict) else None


@dataclass
class SyncStats:
    folders_created: int = 0
    folders_reused: int = 0
    archives_uploaded: int = 0
    archives_updated: int = 0
    archives_skipped: int = 0
    files_uploaded: int = 0
    files_updated: int = 0
    files_skipped: int = 0
    errors: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def inc(self, attr: str, amount: int = 1) -> None:
        with self._lock:
            setattr(self, attr, getattr(self, attr) + amount)

    def add_error(self, message: str) -> None:
        with self._lock:
            self.errors.append(message)


def list_tracked_files(repo_root: Path) -> list[str]:
    raw = subprocess.check_output(
        ["git", "-C", str(repo_root), "ls-files", "-z"],
        stderr=subprocess.PIPE,
    )
    tracked: list[str] = []
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        rel = entry.decode("utf-8")
        parts = PurePosixPath(rel).parts
        if not parts or parts[0] in EXCLUDED_TOP_LEVEL_DIRS:
            continue
        full_path = repo_root / rel
        if not full_path.is_file():
            continue
        tracked.append(rel)
    tracked.sort()
    return tracked


def compute_required_subdirs(rel_files: list[str]) -> list[str]:
    dirs: set[str] = set()
    for rel in rel_files:
        parent = PurePosixPath(rel).parent
        while str(parent) not in ("", "."):
            dirs.add(str(parent))
            parent = parent.parent
    return sorted(dirs, key=lambda d: (len(PurePosixPath(d).parts), d))


def git_fingerprints(repo_root: Path) -> tuple[str, str]:
    head = subprocess.check_output(
        ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
        text=True,
        stderr=subprocess.PIPE,
    ).strip()
    refs_raw = subprocess.check_output(
        ["git", "-C", str(repo_root), "show-ref"],
        stderr=subprocess.PIPE,
    )
    refs_sha = hashlib.sha256(refs_raw).hexdigest()
    return head, refs_sha


def build_archives(repo_root: Path, tmp_dir: Path) -> list[tuple[str, Path, str]]:
    head, refs_sha = git_fingerprints(repo_root)
    bundle_name = "startup-research-rag.bundle"
    zip_name = "startup-research-rag-snapshot.zip"
    bundle_path = tmp_dir / bundle_name
    zip_path = tmp_dir / zip_name

    subprocess.run(
        ["git", "-C", str(repo_root), "bundle", "create", str(bundle_path), "--all"],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(repo_root),
            "archive",
            "--format=zip",
            f"--output={zip_path}",
            "HEAD",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return [
        (bundle_name, bundle_path, f"refs:{refs_sha}"),
        (zip_name, zip_path, f"head:{head}"),
    ]


class RemoteFolderCache:
    """Lazily caches remote folder children to prevent duplicate uploads/mkdirs."""

    def __init__(self, client: GDriveClient) -> None:
        self.client = client
        self._lock = threading.Lock()
        self._children_by_parent: dict[str, list[dict[str, Any]]] = {}

    def mark_empty(self, folder_id: str) -> None:
        with self._lock:
            self._children_by_parent[folder_id] = []

    def get_children(self, folder_id: str) -> list[dict[str, Any]]:
        with self._lock:
            cached = self._children_by_parent.get(folder_id)
            if cached is not None:
                return list(cached)
        fetched = self.client.ls(folder_id)
        with self._lock:
            self._children_by_parent[folder_id] = fetched
            return list(fetched)

    def find_child(self, folder_id: str, name: str, *, is_folder: bool) -> dict[str, Any] | None:
        for item in self.get_children(folder_id):
            if item.get("trashed"):
                continue
            if item.get("name") != name:
                continue
            mime = item.get("mimeType", "")
            if is_folder and mime == FOLDER_MIME:
                return item
            if not is_folder and mime != FOLDER_MIME:
                return item
        return None

    def register_child(self, folder_id: str, item: dict[str, Any]) -> None:
        with self._lock:
            if folder_id in self._children_by_parent:
                self._children_by_parent[folder_id].append(item)


def resolve_or_create_root_folder(
    client: GDriveClient,
    manifest: ManifestStore,
    folder_cache: RemoteFolderCache,
    folder_name: str,
    dry_run: bool,
) -> tuple[str, str, bool]:
    """Return (folder_id, web_url, created_new)."""
    existing_id = manifest.data.get("root_folder_id")
    if isinstance(existing_id, str) and existing_id:
        try:
            info = client.info(existing_id)
            if (
                info.get("mimeType") == FOLDER_MIME
                and not info.get("trashed", False)
                and info.get("name") == folder_name
            ):
                url = info.get("webViewLink") or f"https://drive.google.com/drive/folders/{existing_id}"
                manifest.set_root(existing_id, url)
                return existing_id, url, False
        except GDriveError:
            pass

    for item in client.ls("root"):
        if (
            not item.get("trashed", False)
            and item.get("mimeType") == FOLDER_MIME
            and item.get("name") == folder_name
            and item.get("id")
        ):
            found_id = str(item["id"])
            url = item.get("webViewLink") or f"https://drive.google.com/drive/folders/{found_id}"
            manifest.set_root(found_id, url)
            return found_id, url, False

    if dry_run:
        return "DRY_RUN_ROOT", "https://drive.google.com/drive/folders/DRY_RUN_ROOT", True

    created = client.mkdir(folder_name)
    created_id = str(created["id"])
    url = created.get("webViewLink") or f"https://drive.google.com/drive/folders/{created_id}"
    folder_cache.mark_empty(created_id)
    manifest.set_root(created_id, url)
    return created_id, url, True


def sync_single_file(
    *,
    client: GDriveClient,
    manifest: ManifestStore,
    folder_cache: RemoteFolderCache,
    stats: SyncStats,
    rel_key: str,
    local_path: Path,
    parent_id: str,
    dry_run: bool,
    is_archive: bool = False,
    fingerprint: str | None = None,
) -> None:
    digest, size = sha256_file(local_path)
    existing = manifest.get_archive(rel_key) if is_archive else manifest.get_file(rel_key)

    if existing and existing.get("id"):
        same_digest = existing.get("sha256") == digest
        same_fp = bool(fingerprint and existing.get("fingerprint") == fingerprint)
        same_parent = is_archive or existing.get("parent_id") == parent_id
        if same_parent and (same_digest or same_fp):
            stats.inc("archives_skipped" if is_archive else "files_skipped")
            return

    target_file_id: str | None = None
    if existing and existing.get("id") and (is_archive or existing.get("parent_id") == parent_id):
        target_file_id = str(existing["id"])
    elif not dry_run and not parent_id.startswith("DRY_RUN"):
        remote = folder_cache.find_child(parent_id, local_path.name, is_folder=False)
        if remote and remote.get("id"):
            target_file_id = str(remote["id"])

    if dry_run:
        if target_file_id:
            stats.inc("archives_updated" if is_archive else "files_updated")
        else:
            stats.inc("archives_uploaded" if is_archive else "files_uploaded")
        return

    updated_flag = False
    file_id: str
    if target_file_id:
        try:
            res = client.update(target_file_id, local_path)
            file_id = str(res["id"])
            updated_flag = True
        except GDriveError as exc:
            if not is_not_found_error(exc.stderr, str(exc)):
                raise
            res = client.upload(local_path, parent_id)
            file_id = str(res["id"])
            folder_cache.register_child(parent_id, res)
    else:
        res = client.upload(local_path, parent_id)
        file_id = str(res["id"])
        folder_cache.register_child(parent_id, res)

    record: dict[str, Any] = {
        "id": file_id,
        "parent_id": parent_id,
        "sha256": digest,
        "size": size,
        "updated_at_utc": utc_now_iso(),
    }
    if fingerprint:
        record["fingerprint"] = fingerprint

    if is_archive:
        manifest.set_archive(rel_key, record)
        stats.inc("archives_updated" if updated_flag else "archives_uploaded")
    else:
        manifest.set_file(rel_key, record)
        stats.inc("files_updated" if updated_flag else "files_uploaded")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Idempotently back up startup-research-rag to Google Drive."
    )
    parser.add_argument(
        "--folder-name",
        default="startup-research-rag",
        help="Destination folder name inside My Drive root (default: startup-research-rag)",
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST_PATH),
        help=f"Checkpoint manifest JSON path (default: {DEFAULT_MANIFEST_PATH})",
    )
    parser.add_argument(
        "--mode",
        choices=("full", "archives-only"),
        default="full",
        help="Sync mode: full (archives + tracked source tree) or archives-only (default: full)",
    )
    parser.add_argument(
        "--workers",
        type=validate_workers,
        default=2,
        help="Concurrent file upload workers, 1..4 (default: 2)",
    )
    parser.add_argument(
        "--repo-root",
        default=None,
        help="Path to git repository root (default: auto-detected via git rev-parse)",
    )
    parser.add_argument(
        "--gdrive-bin",
        default=None,
        help="Path to gdrive CLI executable (default: auto-detected)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect state and plan operations without mutating Google Drive or the manifest",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    started = time.monotonic()
    args = parse_args(argv)

    repo_root = detect_repo_root(args.repo_root)
    gdrive_bin = detect_gdrive_bin(args.gdrive_bin)
    manifest_path = Path(args.manifest).expanduser().resolve()

    client = GDriveClient(gdrive_bin)
    folder_cache = RemoteFolderCache(client)
    manifest = ManifestStore(manifest_path, args.folder_name, dry_run=args.dry_run)
    stats = SyncStats()

    # Validate gdrive auth & My Drive root access before mutating anything.
    try:
        root_drive_info = client.info("root")
    except GDriveError:
        if not args.dry_run:
            raise
        # Dry-run is read-only: tolerate an unparseable root payload.
        root_drive_info = {"id": "DRY_RUN_ROOT"}
    if not root_drive_info.get("id"):
        raise SystemExit("Error: gdrive auth validation failed (missing root Drive ID).")

    root_folder_id, root_folder_url, created_root = resolve_or_create_root_folder(
        client=client,
        manifest=manifest,
        folder_cache=folder_cache,
        folder_name=args.folder_name,
        dry_run=args.dry_run,
    )
    if created_root:
        stats.inc("folders_created")
    else:
        stats.inc("folders_reused")

    # 1. Build and upload/update root archives from a temporary directory.
    with tempfile.TemporaryDirectory(prefix="gdrive-rag-backup-") as tmp_dir_str:
        archives = build_archives(repo_root, Path(tmp_dir_str))
        for archive_name, archive_path, fingerprint in archives:
            sync_single_file(
                client=client,
                manifest=manifest,
                folder_cache=folder_cache,
                stats=stats,
                rel_key=archive_name,
                local_path=archive_path,
                parent_id=root_folder_id,
                dry_run=args.dry_run,
                is_archive=True,
                fingerprint=fingerprint,
            )

    # 2. Mirror full tracked repository tree when --mode full.
    tracked_files: list[str] = []
    subdirs: list[str] = []
    if args.mode == "full":
        tracked_files = list_tracked_files(repo_root)
        subdirs = compute_required_subdirs(tracked_files)

        dir_ids: dict[str, str] = {"": root_folder_id, ".": root_folder_id}
        for rel_dir in subdirs:
            parent_rel = str(PurePosixPath(rel_dir).parent)
            parent_id = dir_ids[parent_rel]
            dir_name = PurePosixPath(rel_dir).name

            existing_dir_id = manifest.get_folder(rel_dir)
            if existing_dir_id:
                dir_ids[rel_dir] = existing_dir_id
                stats.inc("folders_reused")
                continue

            remote_dir = None
            if not args.dry_run and not parent_id.startswith("DRY_RUN"):
                remote_dir = folder_cache.find_child(parent_id, dir_name, is_folder=True)

            if remote_dir and remote_dir.get("id"):
                found_dir_id = str(remote_dir["id"])
                dir_ids[rel_dir] = found_dir_id
                manifest.set_folder(rel_dir, found_dir_id)
                stats.inc("folders_reused")
                continue

            if args.dry_run:
                dir_ids[rel_dir] = f"DRY_RUN_DIR:{rel_dir}"
                stats.inc("folders_created")
                continue

            created_dir = client.mkdir(dir_name, parent_id=parent_id)
            created_dir_id = str(created_dir["id"])
            folder_cache.mark_empty(created_dir_id)
            folder_cache.register_child(parent_id, created_dir)
            dir_ids[rel_dir] = created_dir_id
            manifest.set_folder(rel_dir, created_dir_id)
            stats.inc("folders_created")

        def _upload_worker(rel_path: str) -> None:
            parent_rel = str(PurePosixPath(rel_path).parent)
            parent_id = dir_ids[parent_rel]
            sync_single_file(
                client=client,
                manifest=manifest,
                folder_cache=folder_cache,
                stats=stats,
                rel_key=rel_path,
                local_path=repo_root / rel_path,
                parent_id=parent_id,
                dry_run=args.dry_run,
                is_archive=False,
            )

        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(_upload_worker, rel): rel for rel in tracked_files}
            for fut in as_completed(futures):
                rel = futures[fut]
                try:
                    fut.result()
                except Exception as exc:
                    stats.add_error(f"{rel}: {exc}")

    manifest.save()
    elapsed = round(time.monotonic() - started, 2)

    summary = {
        "status": "ok" if not stats.errors else "partial_error",
        "dry_run": args.dry_run,
        "mode": args.mode,
        "folder_name": args.folder_name,
        "folder_id": root_folder_id,
        "folder_url": root_folder_url,
        "manifest_path": str(manifest_path),
        "tracked_files_total": len(tracked_files),
        "subdirs_total": len(subdirs),
        "folders_created": stats.folders_created,
        "folders_reused": stats.folders_reused,
        "archives_uploaded": stats.archives_uploaded,
        "archives_updated": stats.archives_updated,
        "archives_skipped": stats.archives_skipped,
        "files_uploaded": stats.files_uploaded,
        "files_updated": stats.files_updated,
        "files_skipped": stats.files_skipped,
        "errors_count": len(stats.errors),
        "errors": stats.errors[:20],
        "elapsed_seconds": elapsed,
    }
    print(json.dumps(summary, indent=2))
    return 0 if not stats.errors else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except GDriveError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(exc.returncode or 1)
