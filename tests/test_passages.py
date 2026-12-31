import pytest

from sdx_ws.passages import MAX_CHUNK, Page, best, clean_line, split, terms

FLEMING = Page("Alexander Fleming", "https://en.wikipedia.org/wiki/Alexander_Fleming", """
Sir Alexander Fleming was a Scottish physician who discovered penicillin.

== Early life and education ==
Fleming was born in 1881 at a farm in Ayrshire.
At twenty he enrolled at St Mary's Hospital Medical School in Paddington.

== Death ==
He died of a heart attack in London and was buried in St Paul's Cathedral.

== References ==
medical school medical school medical school
=== Sources ===
medical school
""")


def test_finds_a_fact_the_introduction_lacks():
    intro, top = best([FLEMING], "Which medical school did Fleming attend?", 1000)[:2]
    assert intro.section == ""
    assert top.section == "Early life and education"
    assert "St Mary's Hospital Medical School" in top.text
    assert top.url == FLEMING.url


def test_introduction_of_the_article_that_fits_best_comes_first():
    top = Page("Mount Everest", "u1", "Everest is 8,848.86 m high.\n== 2005 ==\n" + "height metres " * 9)
    other = Page("1952 Mount Everest expedition", "u2", "It reached a height of 8,595 metres.")
    found = best([other, top], "height of Mount Everest metres", 1000)
    assert found[0].text == "Everest is 8,848.86 m high."
    assert len(found) == len(set(found)) == 3


def test_reference_sections_are_left_out():
    assert {p.section for p in split(FLEMING)} == {"", "Early life and education", "Death"}


def test_unrelated_text_is_not_returned():
    assert best([FLEMING], "zebra", 1000) == []
    assert best([], "zebra", 1000) == []


def test_limit_is_kept():
    page = Page("T", "u", "\n".join(f"penicillin {i} " + "x" * 590 for i in range(20)))
    found = best([page], "penicillin", 2000)
    assert 0 < sum(len(p.text) for p in found) <= 2000


@pytest.mark.parametrize("text", ["word " * 2000, "x" * 5000, "One sentence here. " * 300])
def test_long_paragraphs_are_split_without_losing_text(text):
    parts = [p.text for p in split(Page("T", "u", text))]
    assert max(map(len, parts)) <= MAX_CHUNK
    assert "".join("".join(parts).split()) == "".join(text.split())


def test_clean_line_drops_terminal_codes_and_hidden_text():
    assert clean_line("a\x1b[31mb\u202ec\u200bd\n e") == "a [31mb c d e"
    assert clean_line("क्\u200dष") == "क्\u200dष"


@pytest.mark.parametrize("query,text", [
    ("पेनिसिलिन की खोज", "पेनिसिलिन की खोज फ्लेमिंग ने की"),
    ("ผู้ค้นพบเพนิซิลลิน", "เฟลมมิงเป็นผู้ค้นพบเพนิซิลลิน"),
    ("青霉素发现者", "弗莱明是青霉素的发现者"),
    ("descubrió la penicilina", "Fleming DESCUBRIÓ la penicilina en 1928"),
])
def test_other_languages(query, text):
    page = Page("T", "u", f"== A ==\n12345\n== B ==\n{text}")
    assert [p.section for p in best([page], query, 1000)] == ["B"]


def test_word_endings_and_common_words():
    assert terms("Schools founded") == terms("school founding")
    assert terms("when was the") == []
    assert len(set(terms("discovered discovery discoverer discoverers discovering"))) == 1
