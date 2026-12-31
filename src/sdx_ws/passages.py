"""Clean article text and pick the parts that match what was asked."""
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

CHUNK = 500       # join short paragraphs up to about this many characters
MAX_CHUNK = 1000  # split anything longer

_JOINERS = "\u200c\u200d"  # needed to spell some Indian and Persian words
_HEADING = re.compile(r"^(=+)\s*(.+?)\s*\1$")
_SENTENCE_END = re.compile(r"(?<=[.!?。！？।])\s*")
# Scripts written without spaces between words: compare pairs of characters.
_NO_SPACES = re.compile(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff]")
_SKIP = {"references", "external links", "see also", "further reading", "notes", "bibliography"}
_COMMON = frozenset(
    "a an and are as at be by did do does for from had has have he her his how in is it its of on "
    "or she that the their they this to was were what when where which who whom whose why will "
    "with".split())


@dataclass(frozen=True)
class Page:
    title: str
    url: str
    text: str


@dataclass(frozen=True)
class Passage:
    title: str
    url: str
    section: str
    text: str


def clean_line(text: str) -> str:
    """One line, without control or invisible characters."""
    kept = (c if c in _JOINERS or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cs") else " "
            for c in text)
    return " ".join("".join(kept).split())


def terms(text: str) -> list[str]:
    """Comparable words. Works for scripts with marks (Hindi) or no spaces (Thai, Chinese)."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    words = "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in folded).split()
    out: list[str] = []
    for w in words:
        if _NO_SPACES.search(w):
            out += [w[i:i + 2] for i in range(max(1, len(w) - 1))]
        elif w not in _COMMON:
            # Rough English endings, removed until none is left, so that "discovered",
            # "discovery" and "discoverers" all end up the same.
            while end := next((e for e in ("ing", "ed", "es", "er", "s", "y")
                               if w.endswith(e) and len(w) - len(e) >= 4), None):
                w = w[:-len(end)]
            out.append(w)
    return out


def _pieces(text: str) -> list[str]:
    if len(text) <= MAX_CHUNK:
        return [text]
    out = [""]
    for sentence in _SENTENCE_END.split(text):
        if out[-1] and len(out[-1]) + len(sentence) >= MAX_CHUNK:
            out.append("")
        out[-1] = f"{out[-1]} {sentence}".strip()
        while len(out[-1]) > MAX_CHUNK:  # no sentence ends to split on
            out[-1:] = [out[-1][:MAX_CHUNK], out[-1][MAX_CHUNK:]]
    return [p for p in out if p]


def split(page: Page) -> list[Passage]:
    out: list[Passage] = []
    section, waiting, skipping = "", "", False

    def flush():
        nonlocal waiting
        out.extend(Passage(page.title, page.url, section, p) for p in _pieces(waiting) if p)
        waiting = ""

    for raw in page.text.splitlines():
        line = clean_line(raw)
        if m := _HEADING.match(line):
            flush()
            section = m[2]
            if len(m[1]) == 2:
                skipping = section.casefold() in _SKIP
        elif line and not skipping:
            if waiting and len(waiting) + len(line) > MAX_CHUNK:
                flush()
            waiting = f"{waiting} {line}".strip()
            if len(waiting) >= CHUNK:
                flush()
    flush()
    return out


def best(pages: list[Page], query: str, limit: int) -> list[Passage]:
    """The best-matching passages, best first, within ``limit`` characters.

    Scored with BM25: rare words count more, and long passages get no advantage.
    The introduction of the article whose title fits best always comes first. It
    usually holds the current, main facts, while a passage deep inside can match
    better but be old.
    """
    passages = list(dict.fromkeys(p for page in pages for p in split(page)))
    # The title and section say what a paragraph is about, e.g. whom "he" means.
    counts = [Counter(terms(f"{p.title} {p.section} {p.text}")) for p in passages]
    if not passages:
        return []
    average = sum(c.total() for c in counts) / len(counts) or 1
    wanted = set(terms(query))
    weight = {}
    for w in wanted:
        n = sum(w in c for c in counts)
        weight[w] = math.log(1 + (len(counts) - n + 0.5) / (n + 0.5))

    def score(c: Counter) -> float:
        size = 0.25 + 0.75 * c.total() / average
        return sum(weight[w] * c[w] * 2.2 / (c[w] + 1.2 * size) for w in wanted if c[w])

    ranked = sorted(((score(c), -i) for i, c in enumerate(counts)), reverse=True)
    if ranked[0][0] > 0:
        def fit(page: Page) -> tuple[float, int]:
            title = set(terms(page.title))
            return len(title & wanted) / (len(title) or 1), len(title & wanted)

        main = max(pages, key=fit)  # the first one wins a tie
        intro = next((-i for i, p in enumerate(passages)
                      if p.url == main.url and not p.section), None)
        if intro is not None:
            ranked = [(1.0, intro)] + [r for r in ranked if r[1] != intro]
    chosen, used = [], 0
    for points, i in ranked:
        p = passages[-i]
        if points > 0 and used + len(p.text) <= limit:
            chosen.append(p)
            used += len(p.text)
    return chosen
