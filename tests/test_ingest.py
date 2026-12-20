from __future__ import annotations

import stat
from pathlib import Path, PurePosixPath

import httpx
import pytest

from ai_labor_signal.config import Source, SourcesConfig
from ai_labor_signal.ingest import (
    GitHubClient,
    IngestError,
    Ingestor,
    append_manifest,
    client_from_env,
    latest_inputs,
    read_manifest,
    sha256_bytes,
    write_snapshot,
)
from tests.conftest import FakeGitHub

CFG = SourcesConfig(
    user_agent="test/0",
    sources=(
        Source("ai_share", "hiring-lab/ai-tracker", "main", "AI_posting.csv", "CC-BY-4.0", ()),
        Source(
            "postings_index",
            "hiring-lab/data",
            "master",
            "{country}/agg_{country}.csv",
            "CC-BY-4.0",
            ("US",),
        ),
    ),
)
AI, IDX = "AI_posting.csv", "US/agg_US.csv"


def make(fake: FakeGitHub, data_dir: Path) -> Ingestor:
    client = GitHubClient("test/0", transport=fake.transport(), pause_s=0, sleep=lambda _: None)
    return Ingestor(CFG, data_dir, client)


def publish_both(fake: FakeGitHub, sha_ai: str, sha_idx: str, when: str, tag: bytes) -> None:
    fake.publish(AI, sha_ai, when, b"ai-" + tag)
    fake.publish(IDX, sha_idx, when, b"idx-" + tag)


def test_first_refresh_snapshots_everything(fake_github: FakeGitHub, tmp_path: Path) -> None:
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    changed = make(fake_github, tmp_path).refresh()

    assert [(c.previous, c.current.path) for c in changed] == [(None, AI), (None, IDX)]
    rows = read_manifest(tmp_path / "manifest.csv")
    assert [(r.path, r.upstream_sha, r.country) for r in rows] == [
        (AI, "a1", ""),
        (IDX, "i1", "US"),
    ]
    snap = tmp_path / "snapshots" / "ai_share" / "a1" / "AI_posting.csv"
    assert snap.read_bytes() == b"ai-v1"
    assert rows[0].sha256 == sha256_bytes(b"ai-v1")
    assert not snap.stat().st_mode & stat.S_IWUSR  # read-only
    # Downloads were pinned to the commit SHA, never the branch.
    raw = [str(r.url) for r in fake_github.requests if r.url.host == "raw.githubusercontent.com"]
    assert raw == [
        "https://raw.githubusercontent.com/hiring-lab/ai-tracker/a1/AI_posting.csv",
        "https://raw.githubusercontent.com/hiring-lab/data/i1/US/agg_US.csv",
    ]


def test_refresh_without_upstream_change_is_a_no_op(
    fake_github: FakeGitHub, tmp_path: Path
) -> None:
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    make(fake_github, tmp_path).refresh()
    assert make(fake_github, tmp_path).refresh() == []
    assert len(read_manifest(tmp_path / "manifest.csv")) == 2


def test_new_release_pairs_with_previous(fake_github: FakeGitHub, tmp_path: Path) -> None:
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    make(fake_github, tmp_path).refresh()
    fake_github.publish(AI, "a2", "2026-12-01T00:00:00Z", b"ai-v2")
    changed = make(fake_github, tmp_path).refresh()

    assert len(changed) == 1
    assert changed[0].previous is not None
    assert (changed[0].previous.upstream_sha, changed[0].current.upstream_sha) == ("a1", "a2")
    assert (tmp_path / "snapshots/ai_share/a1/AI_posting.csv").exists()  # old one kept
    assert len(read_manifest(tmp_path / "manifest.csv")) == 3


def test_backfill_snapshots_history_oldest_first(fake_github: FakeGitHub, tmp_path: Path) -> None:
    for i in range(1, 5):
        fake_github.publish(AI, f"a{i}", f"2026-0{i}-01T00:00:00Z", f"v{i}".encode())
    changed = make(fake_github, tmp_path).backfill("ai_share", 3)
    pairs = [
        (c.previous.upstream_sha if c.previous else None, c.current.upstream_sha) for c in changed
    ]
    assert pairs == [("a2", "a3"), ("a3", "a4")]
    # Running it again adds nothing to the manifest.
    make(fake_github, tmp_path).backfill("ai_share", 3)
    assert [r.upstream_sha for r in read_manifest(tmp_path / "manifest.csv")] == ["a2", "a3", "a4"]


def test_backfill_unknown_source(fake_github: FakeGitHub, tmp_path: Path) -> None:
    with pytest.raises(IngestError, match="unknown source"):
        make(fake_github, tmp_path).backfill("nope", 2)


def test_fetch_latest_redownloads_missing_snapshots(
    fake_github: FakeGitHub, tmp_path: Path
) -> None:
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    make(fake_github, tmp_path).refresh()
    snap = tmp_path / "snapshots/ai_share/a1/AI_posting.csv"
    snap.chmod(0o644)
    snap.unlink()
    paths = make(fake_github, tmp_path).fetch_latest()
    assert paths[AI].read_bytes() == b"ai-v1"


def test_fetch_latest_requires_manifest(fake_github: FakeGitHub, tmp_path: Path) -> None:
    with pytest.raises(IngestError, match="not in the manifest"):
        make(fake_github, tmp_path).fetch_latest()


def test_rewritten_upstream_history_is_detected(fake_github: FakeGitHub, tmp_path: Path) -> None:
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    make(fake_github, tmp_path).refresh()
    snap = tmp_path / "snapshots/ai_share/a1/AI_posting.csv"
    snap.chmod(0o644)
    snap.unlink()
    fake_github.files[("a1", AI)] = b"tampered"
    with pytest.raises(IngestError, match="no longer matches"):
        make(fake_github, tmp_path).fetch_latest()


def test_corrupted_local_snapshot_is_detected(fake_github: FakeGitHub, tmp_path: Path) -> None:
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    make(fake_github, tmp_path).refresh()
    snap = tmp_path / "snapshots/ai_share/a1/AI_posting.csv"
    snap.chmod(0o644)
    snap.write_bytes(b"bit rot")
    with pytest.raises(IngestError, match="corrupted"):
        make(fake_github, tmp_path).fetch_latest()


def test_snapshots_are_never_overwritten(tmp_path: Path) -> None:
    rel = PurePosixPath("snapshots/x/sha/f.csv")
    write_snapshot(tmp_path, rel, b"one")
    write_snapshot(tmp_path, rel, b"one")  # identical bytes: fine
    with pytest.raises(IngestError, match="refusing to overwrite"):
        write_snapshot(tmp_path, rel, b"two")


def test_retries_then_succeeds(fake_github: FakeGitHub, tmp_path: Path) -> None:
    sleeps: list[float] = []
    fake_github.publish(AI, "a1", "2026-11-01T00:00:00Z", b"x")
    fake_github.fail_next = [503, 429]
    client = GitHubClient(
        "t/0", transport=fake_github.transport(), pause_s=0.5, sleep=sleeps.append
    )
    assert client.download("hiring-lab/ai-tracker", "a1", AI) == b"x"
    assert sleeps == [1.0, 0.5, 2.0, 0.5]  # backoff 1s, pause, backoff 2s, pause


def test_http_error_is_reported(fake_github: FakeGitHub) -> None:
    client = GitHubClient("t/0", transport=fake_github.transport(), sleep=lambda _: None)
    with pytest.raises(IngestError, match="HTTP 404"):
        client.download("hiring-lab/ai-tracker", "nope", AI)


def test_network_errors_retry_then_fail() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    calls: list[float] = []
    client = GitHubClient(
        "t/0", transport=httpx.MockTransport(boom), max_retries=2, pause_s=0, sleep=calls.append
    )
    with pytest.raises(IngestError, match="network error"):
        client.download("o/r", "s", "p")
    assert len([c for c in calls if c >= 1.0]) == 2


def test_empty_commit_list_is_an_error(fake_github: FakeGitHub) -> None:
    client = GitHubClient("t/0", transport=fake_github.transport(), sleep=lambda _: None)
    with pytest.raises(IngestError, match="no commits"):
        client.commits_for_path("o/r", "main", "missing.csv")


def test_token_and_user_agent_headers(
    fake_github: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_github.publish(AI, "a1", "2026-11-01T00:00:00Z", b"x")
    client = GitHubClient("ua/1", token="t0k", transport=fake_github.transport())
    client.commits_for_path("hiring-lab/ai-tracker", "main", AI)
    client.download("hiring-lab/ai-tracker", "a1", AI)
    api, raw = fake_github.requests
    assert api.headers["Authorization"] == "Bearer t0k"
    assert api.headers["User-Agent"] == raw.headers["User-Agent"] == "ua/1"
    assert "Authorization" not in raw.headers  # the token only goes to the API
    monkeypatch.setenv("GITHUB_TOKEN", "")
    client_from_env(CFG).close()


def test_manifest_with_wrong_columns_fails(tmp_path: Path) -> None:
    (tmp_path / "manifest.csv").write_text("a,b\n1,2\n")
    with pytest.raises(IngestError, match="manifest columns"):
        read_manifest(tmp_path / "manifest.csv")


def test_append_manifest_ignores_empty(tmp_path: Path) -> None:
    append_manifest(tmp_path / "manifest.csv", [])
    assert not (tmp_path / "manifest.csv").exists()


def test_latest_inputs(fake_github: FakeGitHub, tmp_path: Path) -> None:
    with pytest.raises(IngestError, match="run `refresh`"):
        latest_inputs(CFG, tmp_path)
    publish_both(fake_github, "a1", "i1", "2026-11-01T00:00:00Z", b"v1")
    make(fake_github, tmp_path).refresh()
    fake_github.publish(AI, "a2", "2026-12-01T00:00:00Z", b"ai-v2")
    make(fake_github, tmp_path).refresh()
    resolved = latest_inputs(CFG, tmp_path)
    assert resolved[AI] == (tmp_path / "snapshots/ai_share/a2/AI_posting.csv", "a2")
    resolved[AI][0].chmod(0o644)
    resolved[AI][0].unlink()
    with pytest.raises(IngestError, match="run `fetch`"):
        latest_inputs(CFG, tmp_path)
