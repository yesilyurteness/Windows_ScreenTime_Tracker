"""YAML configuration loading and validation."""

import math
import os
from dataclasses import dataclass
from pathlib import Path

import yaml

LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
DEFAULT_BROWSERS = ("chrome.exe", "msedge.exe")
DEFAULT_EVENT_IMPORT_MINUTES = 15


class ConfigError(Exception):
    """The configuration file is missing, malformed or contains invalid values."""


@dataclass(frozen=True)
class Config:
    poll_interval_seconds: float
    idle_threshold_seconds: float
    checkpoint_interval_seconds: float
    dashboard_host: str
    data_dir: Path
    log_dir: Path
    # Optional in the file. Process names in lower case.
    browsers: tuple[str, ...] = DEFAULT_BROWSERS
    event_import_interval_minutes: float = DEFAULT_EVENT_IMPORT_MINUTES


def load_config(path: Path) -> Config:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ConfigError(f"Cannot read config file {path}: {error.strerror}") from error
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise ConfigError(f"Config file {path} is not valid YAML: {error}") from error

    return Config(
        poll_interval_seconds=_positive_number(raw, "tracker", "poll_interval_seconds"),
        idle_threshold_seconds=_positive_number(raw, "tracker", "idle_threshold_seconds"),
        checkpoint_interval_seconds=_positive_number(
            raw, "tracker", "checkpoint_interval_seconds"
        ),
        dashboard_host=_loopback_host(raw, "dashboard", "host"),
        data_dir=_absolute_path(raw, "paths", "data_dir"),
        log_dir=_absolute_path(raw, "paths", "log_dir"),
        browsers=_browsers(raw, "tracker", "browsers"),
        event_import_interval_minutes=(
            _positive_number(raw, "tracker", "event_import_interval_minutes")
            if _has(raw, "tracker", "event_import_interval_minutes")
            else DEFAULT_EVENT_IMPORT_MINUTES
        ),
    )


def _has(raw: object, section: str, key: str) -> bool:
    values = raw.get(section) if isinstance(raw, dict) else None
    return isinstance(values, dict) and values.get(key) is not None


def _browsers(raw: object, section: str, key: str) -> tuple[str, ...]:
    if not _has(raw, section, key):
        return DEFAULT_BROWSERS
    value = raw[section][key]
    if not isinstance(value, list) or not all(
        isinstance(name, str) and name.strip() for name in value
    ):
        raise ConfigError(f"{section}.{key} must be a list of process names, got {value!r}")
    return tuple(name.strip().lower() for name in value)


def _get(raw: object, section: str, key: str) -> object:
    values = raw.get(section) if isinstance(raw, dict) else None
    if not isinstance(values, dict) or values.get(key) is None:
        raise ConfigError(f"Missing required setting: {section}.{key}")
    return values[key]


def _positive_number(raw: object, section: str, key: str) -> float:
    value = _get(raw, section, key)
    # bool is a subclass of int, so "true" would otherwise be accepted as 1.
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if not is_number or not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{section}.{key} must be a positive number, got {value!r}")
    return value


def _loopback_host(raw: object, section: str, key: str) -> str:
    value = _get(raw, section, key)
    if value not in LOOPBACK_HOSTS:
        raise ConfigError(
            f"{section}.{key} must be one of {', '.join(LOOPBACK_HOSTS)}, got {value!r}"
        )
    return value


def _absolute_path(raw: object, section: str, key: str) -> Path:
    value = _get(raw, section, key)
    if not isinstance(value, str):
        raise ConfigError(f"{section}.{key} must be a path, got {value!r}")
    expanded = os.path.expandvars(value)
    # expandvars leaves undefined variables unchanged.
    if "%" in expanded:
        raise ConfigError(f"{section}.{key} contains an undefined variable: {value!r}")
    directory = Path(expanded)
    if not directory.is_absolute():
        raise ConfigError(f"{section}.{key} must be an absolute path, got {value!r}")
    return directory
