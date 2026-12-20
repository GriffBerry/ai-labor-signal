"""Download upstream files into immutable, hashed snapshots (ADR-0002).

Flow for one file: ask the GitHub API for the commit that last touched it, download the
raw file *pinned to that commit SHA*, write it to `snapshots/{source}/{sha}/{name}` and
record it in the committed manifest. A SHA-pinned URL never changes, so the manifest is
enough to rebuild exactly the same inputs later.
"""

from __future__ import annotations

import csv
import hashlib
import itertools
import json
import os
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import httpx

from ai_labor_signal.config import SourceFile, SourcesConfig

API_BASE = "https://api.github.com"
RAW_BASE = "https://raw.githubusercontent.com"
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class IngestError(RuntimeError):
    """Raised when an upstream file can't be fetched or a snapshot fails its integrity check."""


@dataclass(frozen=True)
class UpstreamVersion:
    sha: str
    committed_at: str  # ISO 8601, UTC, as GitHub reports it


@dataclass(frozen=True)
class ManifestRow:
    source: str
    path: str
    country: str
    repo: str
    upstream_sha: str
    upstream_committed_at: str
    sha256: str
    bytes: int
    fetched_at: str
    snapshot: str  # relative to the data directory, POSIX separators


MANIFEST_FIELDS = [f.name for f in fields(ManifestRow)]


class GitHubClient:
    """Small, polite HTTP client: descriptive User-Agent, pause between calls, retries."""

    def __init__(
        self,
        user_agent: str,
        token: str | None = None,
        transport: httpx.BaseTransport | None = None,
        pause_s: float = 1.0,
        max_retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        headers = {"User-Agent": user_agent}
        self._api_headers = {"Accept": "application/vnd.github+json"}
        if token:
            self._api_headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(
            headers=headers, transport=transport, timeout=60.0, follow_redirects=True
        )
        self._pause_s = pause_s
        self._max_retries = max_retries
        self._sleep = sleep
        self._calls = 0

    def close(self) -> None:
        self._client.close()

    def _get(self, url: str, params: dict[str, str] | None = None, api: bool = False) -> bytes:
        headers = self._api_headers if api else {}
        for attempt in range(self._max_retries + 1):
            if self._calls:
                self._sleep(self._pause_s)
            self._calls += 1
            try:
                resp = self._client.get(url, params=params, headers=headers)
            except httpx.TransportError as exc:
                if attempt == self._max_retries:
                    raise IngestError(f"network error for {url}: {exc}") from exc
                self._sleep(2.0**attempt)
                continue
            if resp.status_code in _RETRY_STATUS and attempt < self._max_retries:
                self._sleep(2.0**attempt)
                continue
            if resp.status_code != 200:
                raise IngestError(f"HTTP {resp.status_code} for {url}")
            return resp.content
        raise IngestError(f"gave up on {url}")  # pragma: no cover - loop always returns or raises

    def commits_for_path(
        self, repo: str, branch: str, path: str, limit: int = 1
    ) -> list[UpstreamVersion]:
        """Most recent commits touching `path`, newest first."""
        body = self._get(
            f"{API_BASE}/repos/{repo}/commits",
            params={"sha": branch, "path": path, "per_page": str(limit)},
            api=True,
        )
        data = json.loads(body)
        if not isinstance(data, list) or not data:
            raise IngestError(f"no commits found for {repo}:{path} on {branch}")
        return [
            UpstreamVersion(sha=c["sha"], committed_at=c["commit"]["committer"]["date"])
            for c in data
        ]

    def download(self, repo: str, sha: str, path: str) -> bytes:
        return self._get(f"{RAW_BASE}/{repo}/{sha}/{path}")


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def snapshot_relpath(f: SourceFile, sha: str) -> PurePosixPath:
    return PurePosixPath("snapshots") / f.source / sha / PurePosixPath(f.path).name


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def write_snapshot(data_dir: Path, rel: PurePosixPath, content: bytes) -> None:
    """Write once. An existing snapshot must hold identical bytes, or we stop."""
    target = data_dir / Path(rel)
    if target.exists():
        if sha256_bytes(target.read_bytes()) != sha256_bytes(content):
            raise IngestError(
                f"snapshot {rel} exists with different content; refusing to overwrite"
            )
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    tmp.write_bytes(content)
    tmp.replace(target)  # atomic rename: a crash never leaves a half-written snapshot
    target.chmod(0o444)  # read-only, as a reminder that snapshots are immutable


def _row_from_csv(r: dict[str, str]) -> ManifestRow:
    return ManifestRow(
        source=r["source"],
        path=r["path"],
        country=r["country"],
        repo=r["repo"],
        upstream_sha=r["upstream_sha"],
        upstream_committed_at=r["upstream_committed_at"],
        sha256=r["sha256"],
        bytes=int(r["bytes"]),
        fetched_at=r["fetched_at"],
        snapshot=r["snapshot"],
    )


def read_manifest(path: Path) -> list[ManifestRow]:
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != MANIFEST_FIELDS:
            raise IngestError(f"manifest columns {reader.fieldnames} != {MANIFEST_FIELDS}")
        return [_row_from_csv(r) for r in reader]


def append_manifest(path: Path, rows: Iterable[ManifestRow]) -> None:
    rows = list(rows)
    if not rows:
        return
    new_file = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        if new_file:
            writer.writeheader()
        for r in rows:
            writer.writerow(asdict(r))


def versions_by_path(rows: Iterable[ManifestRow]) -> dict[str, list[ManifestRow]]:
    """Manifest rows grouped by upstream path, oldest upstream commit first."""
    out: dict[str, list[ManifestRow]] = {}
    for r in rows:
        out.setdefault(r.path, []).append(r)
    for versions in out.values():
        versions.sort(key=lambda r: r.upstream_committed_at)
    return out


@dataclass(frozen=True)
class ChangedFile:
    """A file whose upstream version moved; `previous` is None the first time we see it."""

    previous: ManifestRow | None
    current: ManifestRow


class Ingestor:
    def __init__(self, cfg: SourcesConfig, data_dir: Path, client: GitHubClient) -> None:
        self.cfg = cfg
        self.data_dir = data_dir
        self.client = client
        self.manifest_path = data_dir / "manifest.csv"

    def _store(self, f: SourceFile, version: UpstreamVersion) -> ManifestRow:
        content = self.client.download(f.repo, version.sha, f.path)
        rel = snapshot_relpath(f, version.sha)
        write_snapshot(self.data_dir, rel, content)
        return ManifestRow(
            source=f.source,
            path=f.path,
            country=f.country or "",
            repo=f.repo,
            upstream_sha=version.sha,
            upstream_committed_at=version.committed_at,
            sha256=sha256_bytes(content),
            bytes=len(content),
            fetched_at=utc_now_iso(),
            snapshot=str(rel),
        )

    def ensure_local(self, row: ManifestRow) -> Path:
        """Make sure a manifest snapshot exists on disk, re-downloading it by SHA if needed.

        The re-downloaded bytes must hash to the manifest's sha256. If they don't, upstream
        history was rewritten, and we stop rather than silently use different data.
        """
        target = self.data_dir / Path(row.snapshot)
        if not target.exists():
            content = self.client.download(row.repo, row.upstream_sha, row.path)
            if sha256_bytes(content) != row.sha256:
                raise IngestError(
                    f"{row.path}@{row.upstream_sha[:10]} no longer matches the manifest hash"
                )
            write_snapshot(self.data_dir, PurePosixPath(row.snapshot), content)
        elif sha256_bytes(target.read_bytes()) != row.sha256:
            raise IngestError(f"local snapshot {row.snapshot} is corrupted (hash mismatch)")
        return target

    def refresh(self) -> list[ChangedFile]:
        """Snapshot the latest upstream version of every configured file."""
        manifest = versions_by_path(read_manifest(self.manifest_path))
        new_rows: list[ManifestRow] = []
        changed: list[ChangedFile] = []
        for f in self.cfg.files():
            (latest,) = self.client.commits_for_path(f.repo, f.branch, f.path, limit=1)
            known = manifest.get(f.path, [])
            match = next((r for r in known if r.upstream_sha == latest.sha), None)
            if match is not None:
                self.ensure_local(match)
                continue
            row = self._store(f, latest)
            new_rows.append(row)
            previous = known[-1] if known else None
            if previous is not None:
                self.ensure_local(previous)
            changed.append(ChangedFile(previous=previous, current=row))
        append_manifest(self.manifest_path, new_rows)
        return changed

    def backfill(self, source: str, releases: int) -> list[ChangedFile]:
        """Snapshot the last `releases` upstream versions of every file in one source."""
        files = [f for f in self.cfg.files() if f.source == source]
        if not files:
            raise IngestError(f"unknown source {source!r}")
        manifest = versions_by_path(read_manifest(self.manifest_path))
        new_rows: list[ManifestRow] = []
        changed: list[ChangedFile] = []
        for f in files:
            versions = self.client.commits_for_path(f.repo, f.branch, f.path, limit=releases)
            known = {r.upstream_sha: r for r in manifest.get(f.path, [])}
            rows: list[ManifestRow] = []
            for v in reversed(versions):  # oldest first
                if v.sha in known:
                    self.ensure_local(known[v.sha])
                    rows.append(known[v.sha])
                else:
                    row = self._store(f, v)
                    new_rows.append(row)
                    rows.append(row)
            changed.extend(ChangedFile(previous=a, current=b) for a, b in itertools.pairwise(rows))
        append_manifest(self.manifest_path, new_rows)
        return changed

    def fetch_history(self, source: str) -> int:
        """Make sure every manifest version of one source is local (revision ranges need them)."""
        rows = [r for r in read_manifest(self.manifest_path) if r.source == source]
        for r in rows:
            self.ensure_local(r)
        return len(rows)

    def fetch_latest(self) -> dict[str, Path]:
        """Rebuild local inputs from the committed manifest only (no 'latest' lookup).

        A fresh clone uses this, so it reproduces exactly the versions in git.
        """
        manifest = versions_by_path(read_manifest(self.manifest_path))
        out: dict[str, Path] = {}
        for f in self.cfg.files():
            versions = manifest.get(f.path)
            if not versions:
                raise IngestError(f"{f.path} is not in the manifest; run `refresh` first")
            out[f.path] = self.ensure_local(versions[-1])
        return out


def latest_inputs(cfg: SourcesConfig, data_dir: Path) -> dict[str, tuple[Path, str]]:
    """Map each configured upstream path to (local snapshot, upstream SHA), from the manifest."""
    manifest = versions_by_path(read_manifest(data_dir / "manifest.csv"))
    out: dict[str, tuple[Path, str]] = {}
    for f in cfg.files():
        versions = manifest.get(f.path)
        if not versions:
            raise IngestError(f"{f.path} is not in the manifest; run `refresh` first")
        row = versions[-1]
        local = data_dir / Path(row.snapshot)
        if not local.exists():
            raise IngestError(f"{row.snapshot} missing locally; run `fetch` first")
        out[f.path] = (local, row.upstream_sha)
    return out


def client_from_env(cfg: SourcesConfig, pause_s: float = 1.0) -> GitHubClient:
    return GitHubClient(
        cfg.user_agent, token=os.environ.get("GITHUB_TOKEN") or None, pause_s=pause_s
    )
