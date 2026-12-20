"""Load and check `config/sources.toml`.

The config is the single place that names upstream files. It fails loudly on anything
unexpected, so a typo can never quietly drop a country from the pipeline.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

_COUNTRY = re.compile(r"^[A-Z]{2}$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SOURCE_KEYS = frozenset({"name", "repo", "branch", "path", "license", "countries"})


class ConfigError(ValueError):
    """Raised when a config file is missing a key, has an unknown key or holds a bad value."""


@dataclass(frozen=True)
class SourceFile:
    """One upstream file to download."""

    source: str
    repo: str
    branch: str
    path: str
    country: str | None


@dataclass(frozen=True)
class Source:
    """One upstream dataset; `path` may contain `{country}`."""

    name: str
    repo: str
    branch: str
    path: str
    license: str
    countries: tuple[str, ...]

    def files(self) -> list[SourceFile]:
        """Expand the path template into one file per country (or one file if no countries)."""
        if not self.countries:
            return [SourceFile(self.name, self.repo, self.branch, self.path, None)]
        return [
            SourceFile(self.name, self.repo, self.branch, self.path.format(country=c), c)
            for c in self.countries
        ]


@dataclass(frozen=True)
class SourcesConfig:
    user_agent: str
    sources: tuple[Source, ...]

    def files(self) -> list[SourceFile]:
        return [f for s in self.sources for f in s.files()]


def _parse_source(raw: dict[str, object]) -> Source:
    keys = set(raw)
    if missing := _SOURCE_KEYS - keys:
        raise ConfigError(f"source missing keys: {sorted(missing)}")
    if unknown := keys - _SOURCE_KEYS:
        raise ConfigError(f"source has unknown keys: {sorted(unknown)}")

    strings: dict[str, str] = {}
    for key in ("name", "repo", "branch", "path", "license"):
        value = raw[key]
        if not isinstance(value, str) or not value:
            raise ConfigError(f"source key {key!r} must be a non-empty string")
        strings[key] = value

    countries = raw["countries"]
    if not isinstance(countries, list) or not all(isinstance(c, str) for c in countries):
        raise ConfigError(f"source {strings['name']!r}: countries must be a list of strings")
    for c in countries:
        if not _COUNTRY.match(c):
            raise ConfigError(f"source {strings['name']!r}: bad country code {c!r}")
    if len(set(countries)) != len(countries):
        raise ConfigError(f"source {strings['name']!r}: duplicate country codes")

    if not _REPO.match(strings["repo"]):
        raise ConfigError(f"source {strings['name']!r}: repo must look like 'owner/name'")
    templated = "{country}" in strings["path"]
    if templated != bool(countries):
        raise ConfigError(
            f"source {strings['name']!r}: path uses {{country}} if and only if countries is set"
        )

    return Source(countries=tuple(countries), **strings)


def load_sources(path: Path) -> SourcesConfig:
    """Read and check a sources TOML file."""
    with path.open("rb") as fh:
        raw = tomllib.load(fh)

    user_agent = raw.get("user_agent")
    if not isinstance(user_agent, str) or not user_agent:
        raise ConfigError("user_agent must be a non-empty string")
    raw_sources = raw.get("sources")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ConfigError("at least one [[sources]] entry is required")

    sources = tuple(_parse_source(s) for s in raw_sources)
    names = [s.name for s in sources]
    if len(set(names)) != len(names):
        raise ConfigError("source names must be unique")
    return SourcesConfig(user_agent=user_agent, sources=sources)
