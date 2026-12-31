"""Settings: built-in defaults, then a TOML file, then explicit overrides."""
import re
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any


class SettingsError(ValueError):
    """A setting is unknown or has a value that can't be used."""


def default_file() -> Path:
    return Path.home() / ".sdx-ws" / "config.toml"


@dataclass(frozen=True)
class Settings:
    model: str = "qwen2.5:7b"
    backend: str = "ollama"
    local_only: bool = True
    model_timeout: float = 180.0
    start_server: bool = True
    server_url: str = ""  # empty = find the running freeaiagent server
    language: str = "en"  # which Wikipedia to search
    approval: str = "each"  # ask before: each search, the first one, or none (auto)
    results: int = 3  # articles to read per search
    evidence_chars: int = 4000  # text to keep per search
    log_searches: bool = True
    max_rounds: int = 4  # searches per question
    time_limit: float = 180.0  # seconds; after this, no new search is started
    context_tokens: int = 4096  # how much text the model can hold; Ollama's usual default

    def __post_init__(self):
        for f in fields(self):
            value = getattr(self, f.name)
            # bool is a kind of int in Python, so `true` must not pass as a number.
            if f.type in (int, float):
                ok = isinstance(value, (int, f.type)) and not isinstance(value, bool)
            else:
                ok = isinstance(value, f.type)
            if not ok:
                raise SettingsError(f"'{f.name}' must be a {f.type.__name__}, not {value!r}.")
        for name in ("model", "backend"):
            if not getattr(self, name).strip():
                raise SettingsError(f"'{name}' can't be empty.")
        if not 0 < self.model_timeout < float("inf"):
            raise SettingsError("'model_timeout' must be more than 0 seconds.")
        # The language becomes part of a web address, so nothing else may get in.
        if not re.fullmatch(r"[a-z]{2,12}(-[a-z]{2,12})*", self.language):
            raise SettingsError(f"'language' must be a Wikipedia code like en or hi, not {self.language!r}.")
        if self.approval not in ("each", "first", "auto"):
            raise SettingsError("'approval' must be each, first or auto.")
        if not 1 <= self.results <= 10:
            raise SettingsError("'results' must be from 1 to 10.")
        if not 1000 <= self.evidence_chars <= 100_000:
            raise SettingsError("'evidence_chars' must be from 1000 to 100000.")
        if not 1 <= self.max_rounds <= 10:
            raise SettingsError("'max_rounds' must be from 1 to 10.")
        if not 0 < self.time_limit < float("inf"):
            raise SettingsError("'time_limit' must be more than 0 seconds.")
        if self.context_tokens < 2048:
            raise SettingsError("'context_tokens' must be at least 2048.")

    @classmethod
    def load(cls, file: str | Path | None = None, **overrides: Any) -> "Settings":
        """Read ``file``, or the default file if there is one, then apply overrides.

        A settings file in the current folder is deliberately not picked up: a
        downloaded project could otherwise switch local-only off.
        """
        path = Path(file) if file else default_file()
        values: dict[str, Any] = {}
        if file or path.is_file():
            try:
                values = tomllib.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
                raise SettingsError(f"Can't read settings from {path}: {e}") from e
        values |= {k: v for k, v in overrides.items() if v is not None}
        unknown = sorted(set(values) - {f.name for f in fields(cls)})
        if unknown:
            raise SettingsError(f"Unknown setting: {', '.join(unknown)}.")
        return cls(**values)
