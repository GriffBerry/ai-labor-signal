from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
UPSTREAM = FIXTURES / "upstream"


class FakeGitHub:
    """In-memory stand-in for api.github.com and raw.githubusercontent.com.

    `history[path]` lists (sha, committed_at) newest first; `files[(sha, path)]` holds bytes.
    """

    def __init__(self) -> None:
        self.history: dict[str, list[tuple[str, str]]] = {}
        self.files: dict[tuple[str, str], bytes] = {}
        self.requests: list[httpx.Request] = []
        self.fail_next: list[int] = []  # status codes to return before serving normally

    def publish(self, path: str, sha: str, committed_at: str, content: bytes) -> None:
        self.history.setdefault(path, []).insert(0, (sha, committed_at))
        self.files[(sha, path)] = content

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_next:
            return httpx.Response(self.fail_next.pop(0))
        url = request.url
        if url.host == "api.github.com":
            qs = parse_qs(url.query.decode())
            path = qs["path"][0]
            limit = int(qs["per_page"][0])
            commits = [
                {"sha": sha, "commit": {"committer": {"date": when}}}
                for sha, when in self.history.get(path, [])[:limit]
            ]
            return httpx.Response(200, content=json.dumps(commits).encode())
        if url.host == "raw.githubusercontent.com":
            # /{owner}/{repo}/{sha}/{path...}
            parts = url.path.lstrip("/").split("/")
            sha, path = parts[2], "/".join(parts[3:])
            if (sha, path) in self.files:
                return httpx.Response(200, content=self.files[(sha, path)])
        return httpx.Response(404)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


@pytest.fixture
def fake_github() -> FakeGitHub:
    return FakeGitHub()
