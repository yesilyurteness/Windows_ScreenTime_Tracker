"""Language and theme of the dashboard, remembered in a small JSON file."""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

FILE_NAME = "dashboard.json"
LANGUAGES = ("en", "tr")
THEMES = ("light", "dark")


@dataclass(frozen=True)
class Settings:
    language: str = "en"
    theme: str = "light"


def load_settings(data_dir: Path) -> Settings:
    """A missing or damaged file, or an unknown value, gives the default."""
    try:
        raw = json.loads((data_dir / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(raw, dict):
        return Settings()
    language, theme = raw.get("language"), raw.get("theme")
    return Settings(
        language if language in LANGUAGES else Settings.language,
        theme if theme in THEMES else Settings.theme,
    )


def save_settings(data_dir: Path, settings: Settings) -> None:
    """Replace the file in one step, so that it is never half written."""
    data_dir.mkdir(parents=True, exist_ok=True)
    temporary = data_dir / f"{FILE_NAME}.tmp"
    temporary.write_text(json.dumps(asdict(settings)), encoding="utf-8")
    os.replace(temporary, data_dir / FILE_NAME)
