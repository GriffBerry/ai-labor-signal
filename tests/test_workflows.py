"""Guard the workflow invariants that matter most; the decisions themselves are tested in Python."""

from __future__ import annotations

from typing import Any

import yaml

from tests.conftest import REPO_ROOT

WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def load(name: str) -> dict[Any, Any]:
    data: dict[Any, Any] = yaml.safe_load((WORKFLOWS / name).read_text())
    return data


def steps(workflow: dict[Any, Any], job: str) -> dict[str, dict[str, Any]]:
    return {s.get("name", s.get("uses", "")): s for s in workflow["jobs"][job]["steps"]}


def test_refresh_runs_weekly_and_on_demand() -> None:
    wf = load("refresh.yml")
    triggers = wf[True]  # YAML 1.1 reads the key `on` as boolean True
    assert triggers["schedule"] == [{"cron": "23 14 * * 1"}]
    assert "simulate_failure" in triggers["workflow_dispatch"]["inputs"]


def test_failed_refresh_never_commits_or_deploys() -> None:
    wf = load("refresh.yml")
    s = steps(wf, "refresh")
    assert s["Commit refreshed data and README"]["if"] == "steps.outcome.outputs.status != 'failed'"
    deploy_if = wf["jobs"]["deploy"]["if"]
    assert deploy_if.startswith("needs.refresh.outputs.committed == 'true'")
    assert "needs.refresh.outputs.status != 'failed'" in deploy_if  # forced deploys too
    assert "exit 1" in s["Mark the run failed if the refresh failed"]["run"]


def test_refresh_commits_as_the_owner_with_only_data_files() -> None:
    run = steps(load("refresh.yml"), "refresh")["Commit refreshed data and README"]["run"]
    assert 'git config user.name "Griff Berry"' in run
    assert "228808114+GriffBerry@users.noreply.github.com" in run
    assert (
        "git add data/manifest.csv data/revision_log.csv README.md docs/img/decomposition.svg"
        in run
    )
    assert "git add -A" not in run and "--force" not in run


def test_pages_is_callable_and_checks_readme() -> None:
    wf = load("pages.yml")
    assert "workflow_call" in wf[True]
    s = steps(wf, "build")
    assert s["README numbers match the code"]["run"] == "git diff --exit-code README.md"


def test_release_step_runs_only_after_a_commit() -> None:
    step = steps(load("refresh.yml"), "refresh")[
        "Attach new snapshots to a GitHub Release (ADR-0002)"
    ]
    assert step["if"] == "steps.commit.outputs.committed == 'true'"
