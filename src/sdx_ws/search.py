"""One approved, logged search. Nothing is sent before approval."""
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .passages import Passage, best, clean_line
from .wikipedia import MAX_WORDS, SearchError, Wikipedia

# Gets the exact words and the site. Returns the words to send, or None to cancel.
Ask = Callable[[str, str], str | None]


def log_file() -> Path:
    return Path.home() / ".sdx-ws" / "searches.jsonl"


class Searcher:
    def __init__(self, settings: Settings | None = None, ask: Ask | None = None, *,
                 _transport=None):
        self.settings = settings or Settings()
        self._ask = ask
        self._approved_once = False
        self._site = Wikipedia(self.settings.language, _transport=_transport)

    def close(self) -> None:
        self._site.close()

    def __enter__(self) -> "Searcher":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _approve(self, words: str) -> str | None:
        mode = self.settings.approval
        if mode == "auto" or (mode == "first" and self._approved_once):
            return words
        if self._ask is None:
            raise SearchError(
                "This search needs approval. Pass an ask function, or set approval to 'auto'."
            )
        answer = self._ask(words, self._site.host)
        self._approved_once = self._approved_once or bool(answer)
        return answer

    def _log(self, words: str) -> None:
        if not self.settings.log_searches:
            return
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "site": self._site.host, "words": words}
        try:
            log_file().parent.mkdir(parents=True, exist_ok=True)
            with log_file().open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError as e:
            raise SearchError(f"Not searching, because the search log can't be written: {e}") from e

    def search(self, words: str, question: str = "") -> list[Passage] | None:
        """Passages for ``words``, or None if the user cancelled.

        ``question`` stays on this computer: it only helps to rank the passages.
        """
        words = clean_line(words)[:MAX_WORDS].strip()
        if not words:
            raise SearchError("There is nothing to search for.")
        approved = self._approve(words)
        approved = clean_line(approved or "")[:MAX_WORDS].strip()
        if not approved:
            return None
        self._log(approved)
        pages = self._site.search(approved, self.settings.results)
        return best(pages, f"{approved} {question}", self.settings.evidence_chars)
