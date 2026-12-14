from pathlib import Path

import pytest
import yaml

from app.utils.config import Config, ConfigError, load_config

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def settings(tmp_path):
    return {
        "tracker": {
            "poll_interval_seconds": 1,
            "idle_threshold_seconds": 60,
            "checkpoint_interval_seconds": 30,
        },
        "dashboard": {"host": "127.0.0.1"},
        "paths": {"data_dir": str(tmp_path / "data"), "log_dir": str(tmp_path / "logs")},
    }


@pytest.fixture
def load(tmp_path):
    def _load(settings):
        path = tmp_path / "config.yaml"
        path.write_text(yaml.safe_dump(settings), encoding="utf-8")
        return load_config(path)

    return _load


def test_valid_config(settings, load, tmp_path):
    assert load(settings) == Config(
        poll_interval_seconds=1,
        idle_threshold_seconds=60,
        checkpoint_interval_seconds=30,
        dashboard_host="127.0.0.1",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
    )


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("tracker", "poll_interval_seconds"),
        ("tracker", "idle_threshold_seconds"),
        ("tracker", "checkpoint_interval_seconds"),
        ("dashboard", "host"),
        ("paths", "data_dir"),
        ("paths", "log_dir"),
    ],
)
def test_missing_setting_is_named_in_error(settings, load, section, key):
    del settings[section][key]
    with pytest.raises(ConfigError, match=f"{section}.{key}"):
        load(settings)


def test_missing_section(settings, load):
    del settings["paths"]
    with pytest.raises(ConfigError, match="paths"):
        load(settings)


def test_environment_variables_are_expanded(settings, load, monkeypatch, tmp_path):
    monkeypatch.setenv("STT_TEST_HOME", str(tmp_path))
    settings["paths"]["data_dir"] = r"%STT_TEST_HOME%\data"
    assert load(settings).data_dir == tmp_path / "data"


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("tracker", "poll_interval_seconds", 0),
        ("tracker", "poll_interval_seconds", -1),
        ("tracker", "poll_interval_seconds", True),
        ("tracker", "poll_interval_seconds", float("inf")),
        ("tracker", "poll_interval_seconds", float("nan")),
        ("tracker", "idle_threshold_seconds", "60"),
        ("tracker", "checkpoint_interval_seconds", 0),
        ("tracker", "checkpoint_interval_seconds", "60"),
        ("dashboard", "host", "0.0.0.0"),
        ("dashboard", "host", ["127.0.0.1"]),
        ("paths", "data_dir", "data"),
        ("paths", "data_dir", 5),
        ("paths", "log_dir", r"%STT_UNDEFINED_VARIABLE%\logs"),
        ("paths", "log_dir", r"C:\%STT_UNDEFINED_VARIABLE%\logs"),
    ],
)
def test_invalid_value_is_named_in_error(settings, load, section, key, value):
    settings[section][key] = value
    with pytest.raises(ConfigError, match=f"{section}.{key}"):
        load(settings)


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="Cannot read"):
        load_config(tmp_path / "missing.yaml")


@pytest.mark.parametrize("content", ["tracker: [", "", "just text"])
def test_malformed_file(tmp_path, content):
    path = tmp_path / "config.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_shipped_config_keeps_data_outside_the_project():
    config = load_config(PROJECT_ROOT / "config.yaml")
    assert config.poll_interval_seconds == 1
    assert config.idle_threshold_seconds == 60
    assert config.checkpoint_interval_seconds == 60
    assert config.dashboard_host == "127.0.0.1"
    for directory in (config.data_dir, config.log_dir):
        assert not directory.is_relative_to(PROJECT_ROOT)
