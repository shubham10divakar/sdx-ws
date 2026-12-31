"""The research loop: plan, search, reason, repeat, answer."""
import atexit
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import prompts
from .config import Settings
from .model import LocalModel
from .passages import Passage, clean_line, terms
from .search import Ask, Searcher
from .wikipedia import SearchError

ANSWER_TOKENS = 500
STEP_TOKENS = 250


@dataclass(frozen=True)
class Source:
    number: int
    title: str
    url: str


@dataclass(frozen=True)
class Step:
    """One round. The last three are empty if the model didn't get to judge it."""

    round: int
    query: str
    found: list[str]  # titles of the articles that gave something new
    known: str = ""
    missing: str = ""
    enough: bool = False


@dataclass(frozen=True)
class Answer:
    text: str
    sources: list[Source] = field(default_factory=list)  # the articles the answer cites
    read: list[Source] = field(default_factory=list)     # every article used as evidence
    steps: list[Step] = field(default_factory=list)
    complete: bool = True  # False: a limit or problem stopped the research early
    stopped: str = ""      # why it stopped, when not complete


class SearchAgent:
    """Answers questions with web research, using a model on this computer.

    ``ask`` is called with the words and the site before a search is sent. It returns
    the words to send, or None to refuse. Without it, set ``approval="auto"``.
    """

    def __init__(self, settings: Settings | None = None, *, ask: Ask | None = None,
                 on_step: Callable[[Step], None] | None = None,
                 _model: Any = None, _searcher: Any = None, **overrides):
        if settings and overrides:
            raise TypeError("Pass either a Settings object or single settings, not both.")
        self.settings = settings or Settings.load(**overrides)
        self._on_step = on_step
        self._waiting = 0.0  # seconds the user spent deciding; not counted as research time
        self._model = _model or LocalModel(self.settings)
        self._searcher = _searcher or Searcher(self.settings, self._timed(ask) if ask else None)
        atexit.register(self.close)

    def close(self) -> None:
        atexit.unregister(self.close)
        self._model.close()
        self._searcher.close()

    def __enter__(self) -> "SearchAgent":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _timed(self, ask: Ask) -> Ask:
        def timed(words: str, site: str) -> str | None:
            start = time.monotonic()
            try:
                return ask(words, site)
            finally:
                self._waiting += time.monotonic() - start
        return timed

    # ── the loop ─────────────────────────────────────────────────────────────

    def ask(self, question: str) -> Answer:
        s = self.settings
        question = clean_line(question)
        if not question:
            raise ValueError("The question is empty.")
        if prompts.estimate_tokens(question) > s.context_tokens // 5:
            raise ValueError("The question is too long for the model. Please shorten it.")

        self._model.connect()  # find out about model problems before searching
        self._waiting, start = 0.0, time.monotonic()
        steps: list[Step] = []
        rounds: list[list[Passage]] = []
        numbers: dict[str, int] = {}  # article link -> source number
        searches: list[str] = []
        stopped = ""

        plan = self._json(prompts.PLAN, prompts.QUERY_SCHEMA, question)
        query = _text(plan, "query") or question

        while True:
            try:
                found = self._searcher.search(query, question)
            except SearchError as e:
                if not rounds:
                    raise
                stopped = f"a search failed ({e})"
                break
            if found is None:
                stopped = "a search was not approved"
                break
            searches.append(query)

            old = {p for r in rounds for p in r}
            new = [p for p in found if p not in old]
            for p in new:
                numbers.setdefault(p.url, len(numbers) + 1)
            if new:
                rounds.append(new)
            titles = list(dict.fromkeys(p.title for p in new))

            verdict = self._json(prompts.REASON, prompts.STEP_SCHEMA, question,
                                 rounds=rounds, numbers=numbers, searches=searches)
            step = Step(len(steps) + 1, query, titles, _text(verdict, "known"),
                        _text(verdict, "missing"),
                        # Nothing found can never be enough, whatever the model says.
                        bool(verdict and verdict.get("enough") is True and rounds))
            steps.append(step)
            if self._on_step:
                self._on_step(step)

            if step.enough:
                break
            query = _text(verdict, "next_query")
            if verdict is None:
                stopped = "the model's reply couldn't be read"
            elif len(steps) >= s.max_rounds:
                stopped = f"it reached the limit of {s.max_rounds} searches"
            elif time.monotonic() - start - self._waiting >= s.time_limit:
                stopped = f"it reached the time limit of {s.time_limit:g} seconds"
            elif len(steps) >= 2 and not steps[-1].found and not steps[-2].found:
                stopped = "two searches in a row found nothing new"
            elif _used(query, searches):
                # Small models often give up here. Ask once more, for a search only.
                query = _text(self._json(prompts.NEXT, prompts.QUERY_SCHEMA, question,
                                         rounds=rounds, numbers=numbers, searches=searches),
                              "query")
                if _used(query, searches):
                    stopped = "the model had no new search to try"
            if stopped:
                break

        if not rounds:
            text = ("No search was approved, so there is no answer." if not searches else
                    "Nothing relevant was found.")
            return Answer(text, steps=steps, complete=False, stopped=stopped)
        return self._answer(question, rounds, numbers, steps, stopped)

    def _answer(self, question, rounds, numbers, steps, stopped) -> Answer:
        raw = self._model.chat(
            self._messages(prompts.ANSWER, question, ANSWER_TOKENS, rounds, numbers),
            max_tokens=ANSWER_TOKENS)
        text, cited = _check_answer(raw, len(numbers))
        titles = {p.url: p.title for r in rounds for p in r}
        read = [Source(n, titles[url], url) for url, n in numbers.items()]
        if not text:
            text, stopped = "The model gave no answer.", stopped or "the model gave no answer"
        elif not cited:
            stopped = stopped or "the answer names no source, so it can't be traced"
        return Answer(text, [s for s in read if s.number in cited], read, steps,
                      not stopped, stopped)

    # ── talking to the model ─────────────────────────────────────────────────

    def _messages(self, system, question, reply_tokens, rounds=None, numbers=None, searches=None):
        def build(evidence):
            return prompts.messages(system, question, self.settings.language,
                                    evidence=evidence, searches=searches)
        if rounds is None:
            return build(None)
        used = sum(prompts.estimate_tokens(m["content"]) for m in build(""))
        room = self.settings.context_tokens - reply_tokens - used - 50  # 50: chat markup
        return build(prompts.fit_evidence(rounds, numbers, max(room, 0)))

    def _json(self, system, schema, question, **evidence) -> dict | None:
        """The model's JSON reply, or None if two tries can't be read."""
        for temperature, tokens in ((0.0, STEP_TOKENS), (0.4, STEP_TOKENS * 2)):
            raw = self._model.chat(self._messages(system, question, tokens, **evidence),
                                   schema=schema, max_tokens=tokens, temperature=temperature)
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if isinstance(data, dict) and all(k in data for k in schema["required"]):
                return data
        return None


def _text(data: dict | None, key: str) -> str:
    value = (data or {}).get(key)
    return clean_line(value) if isinstance(value, str) else ""


def _used(query: str, searches: list[str]) -> bool:
    """True if there is no search to do, or it was already done in other words."""
    words = set(terms(query))
    return not query or any(
        query.casefold() == s.casefold() or (words and words == set(terms(s))) for s in searches)


def _check_answer(raw: str, count: int) -> tuple[str, set[int]]:
    """Remove links and source numbers that the model made up; return what it cited."""
    raw = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", raw)     # [text](link), ![image](link)
    raw = re.sub(r"(?i)\b(?:https?://|www\.)\S+", "", raw)
    cited: set[int] = set()

    def check(m: re.Match) -> str:
        real = [n for n in map(int, re.findall(r"\d+", m[1])) if 1 <= n <= count]
        cited.update(real)
        return "".join(f"[{n}]" for n in dict.fromkeys(real))

    raw = re.sub(r"\[(\d{1,4}(?:\s*,\s*\d{1,4})*)\]", check, raw)
    lines = [clean_line(line) for line in raw.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), cited
