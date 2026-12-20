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


@dataclass(frozen=True)
class RevisionSettings:
    ai_share_noise_floor_pp: float
    ai_share_alert_pp: float
    index_noise_floor_points: float
    index_alert_points: float
    min_age_days: int


@dataclass(frozen=True)
class ValidationSettings:
    seeds: int
    bootstrap_draws: int
    block_weeks: int
    interval: float
    seed: int
    noise_sd: float
    noise_ar_daily: float
    true_break: str
    slopes_no_break: tuple[float, ...]
    slopes_break: tuple[float, ...]


@dataclass(frozen=True)
class BreakSettings:
    sample_start: str
    sensitivity_sample_starts: tuple[str, ...]
    frequency_days: int
    trim: float
    seasonal_harmonics: int
    validation: ValidationSettings


@dataclass(frozen=True)
class GrowthSettings:
    years: tuple[int, ...]
    point_years: int


@dataclass(frozen=True)
class AnalysisConfig:
    base_date: str
    total_index_column: str
    total_index_variable: str
    yoy_lag_days: int
    endpoint_window_days: int
    endpoint_window_sensitivity_days: tuple[int, ...]
    reference_dates: tuple[str, ...]
    sector_names: tuple[str, ...]
    sector_variable: str
    sectors_not_published: dict[str, tuple[str, ...]]
    revisions: RevisionSettings
    revision_statistic: str
    breaks: BreakSettings
    growth: GrowthSettings
    convergence_anchor_dates: tuple[str, ...]
    rank_anchor_dates: tuple[str, ...]

    def sectors_for(self, country: str) -> tuple[str, ...]:
        """Focus sectors a country publishes (config minus its known gaps)."""
        missing = set(self.sectors_not_published.get(country, ()))
        return tuple(s for s in self.sector_names if s not in missing)


def _not_published(table: dict[str, object], names: tuple[str, ...]) -> dict[str, tuple[str, ...]]:
    raw = table.get("not_published", {})
    if not isinstance(raw, dict):
        raise ConfigError("'not_published' must be a table of country = [sectors]")
    out: dict[str, tuple[str, ...]] = {}
    for country, sectors in raw.items():
        if not _COUNTRY.match(country):
            raise ConfigError(f"not_published: bad country code {country!r}")
        if not isinstance(sectors, list) or not all(isinstance(x, str) for x in sectors):
            raise ConfigError(f"not_published.{country} must be a list of strings")
        if unknown := set(sectors) - set(names):
            raise ConfigError(f"not_published.{country} names non-focus sectors: {sorted(unknown)}")
        out[country] = tuple(sectors)
    return out


def _table(raw: dict[str, object], key: str) -> dict[str, object]:
    value = raw.get(key)
    if not isinstance(value, dict):
        raise ConfigError(f"[{key}] table is required")
    return value


def _get[T](table: dict[str, object], key: str, kind: type[T]) -> T:
    value = table.get(key)
    # bool is a subclass of int; never accept it where a number is expected.
    if isinstance(value, bool) and kind is not bool:
        raise ConfigError(f"{key!r} must be {kind.__name__}, got bool")
    if kind is float and isinstance(value, int):
        value = float(value)
    if not isinstance(value, kind):
        raise ConfigError(f"{key!r} must be {kind.__name__}, got {type(value).__name__}")
    return value


def _get_list[T](table: dict[str, object], key: str, kind: type[T]) -> tuple[T, ...]:
    value = table.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(v, kind) for v in value):
        raise ConfigError(f"{key!r} must be a non-empty list of {kind.__name__}")
    return tuple(value)


def load_analysis(path: Path) -> AnalysisConfig:
    """Read `config/analysis.toml`. Every key is required; missing or mistyped keys fail."""
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    dec = _table(raw, "decomposition")
    sec = _table(raw, "sectors")
    rev = _table(raw, "revisions")
    rng = _table(raw, "ranges")
    revision_statistic = _get(rng, "revision_statistic", str)
    if revision_statistic != "max":
        raise ConfigError("ranges.revision_statistic: only 'max' is supported")
    names = _get_list(sec, "names", str)
    revisions = RevisionSettings(
        ai_share_noise_floor_pp=_get(rev, "ai_share_noise_floor_pp", float),
        ai_share_alert_pp=_get(rev, "ai_share_alert_pp", float),
        index_noise_floor_points=_get(rev, "index_noise_floor_points", float),
        index_alert_points=_get(rev, "index_alert_points", float),
        min_age_days=_get(rev, "min_age_days", int),
    )
    brk = _table(raw, "breaks")
    val = _table(brk, "validation")
    validation = ValidationSettings(
        seeds=_get(val, "seeds", int),
        bootstrap_draws=_get(val, "bootstrap_draws", int),
        block_weeks=_get(val, "block_weeks", int),
        interval=_get(val, "interval", float),
        seed=_get(val, "seed", int),
        noise_sd=_get(val, "noise_sd", float),
        noise_ar_daily=_get(val, "noise_ar_daily", float),
        true_break=_get(val, "true_break", str),
        slopes_no_break=_get_list(val, "slopes_no_break", float),
        slopes_break=_get_list(val, "slopes_break", float),
    )
    breaks = BreakSettings(
        sample_start=_get(brk, "sample_start", str),
        sensitivity_sample_starts=_get_list(brk, "sensitivity_sample_starts", str),
        frequency_days=_get(brk, "frequency_days", int),
        trim=_get(brk, "trim", float),
        seasonal_harmonics=_get(brk, "seasonal_harmonics", int),
        validation=validation,
    )
    if not 0 < breaks.trim < 0.5 or not 0 < validation.interval < 1:
        raise ConfigError("breaks.trim must be in (0, 0.5) and validation.interval in (0, 1)")
    grw = _table(raw, "growth")
    growth = GrowthSettings(
        years=_get_list(grw, "years", int), point_years=_get(grw, "point_years", int)
    )
    if growth.point_years not in growth.years:
        raise ConfigError("growth.point_years must be one of growth.years")
    convergence_anchors = _get_list(_table(raw, "convergence"), "anchor_dates", str)
    rank_anchors = _get_list(_table(raw, "ranks"), "anchor_dates", str)
    return AnalysisConfig(
        base_date=_get(dec, "base_date", str),
        total_index_column=_get(dec, "total_index_column", str),
        total_index_variable=_get(dec, "total_index_variable", str),
        yoy_lag_days=_get(dec, "yoy_lag_days", int),
        endpoint_window_days=_get(dec, "endpoint_window_days", int),
        endpoint_window_sensitivity_days=_get_list(dec, "endpoint_window_sensitivity_days", int),
        reference_dates=_get_list(dec, "reference_dates", str),
        sector_names=names,
        sector_variable=_get(sec, "variable", str),
        sectors_not_published=_not_published(sec, names),
        revisions=revisions,
        revision_statistic=revision_statistic,
        breaks=breaks,
        growth=growth,
        convergence_anchor_dates=convergence_anchors,
        rank_anchor_dates=rank_anchors,
    )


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
