import json

import httpx2 as httpx
import pytest
from typer.testing import CliRunner

from sdx_ws import Searcher, SearchError, Settings, SettingsError, cli, search

TEXT = "Fleming discovered penicillin in 1928."


waits = []


class Wiki:
    def __init__(self, hits=("Penicillin",), url="https://en.wikipedia.org/wiki/P", reply=None):
        self.hits, self.url, self.reply, self.requests = hits, url, reply, []

    def __call__(self, request):
        self.requests.append(request)
        if self.reply is not None:
            return self.reply
        q = request.url.params
        if "srsearch" in q:
            return httpx.Response(200, json={"query": {
                "search": [{"pageid": i, "title": t} for i, t in enumerate(self.hits)]}})
        title = self.hits[int(q["pageids"])]
        return httpx.Response(200, json={"query": {"pages": [
            {"title": title, "fullurl": self.url, "extract": TEXT}]}})

    @property
    def sent(self):
        return [r.url.params["srsearch"] for r in self.requests if "srsearch" in r.url.params]


@pytest.fixture(autouse=True)
def log(tmp_path, monkeypatch):
    f = tmp_path / "x" / "searches.jsonl"
    monkeypatch.setattr(search, "log_file", lambda: f)
    monkeypatch.setattr("time.sleep", lambda s: waits.append(s))
    waits.clear()
    monkeypatch.setattr("sdx_ws.config.default_file", lambda: tmp_path / "none.toml")
    return f


def searcher(wiki, ask=None, **settings):
    return Searcher(Settings(**settings), ask, _transport=httpx.MockTransport(wiki))


def test_nothing_is_sent_or_logged_before_approval(log):
    wiki, seen = Wiki(), []

    def ask(words, site):
        assert wiki.requests == [] and not log.exists()
        seen.append((words, site))
        return None

    assert searcher(wiki, ask).search("who found penicillin") is None
    assert seen == [("who found penicillin", "en.wikipedia.org")]
    assert wiki.requests == [] and not log.exists()


def test_exactly_the_approved_words_are_sent_and_logged(log):
    wiki = Wiki()
    found = searcher(wiki, lambda w, s: "penicillin discovery").search(
        "my name is X", question="secret question")
    assert found[0].text == TEXT
    assert wiki.sent == ["penicillin discovery"]
    assert not any("secret" in str(r.url) or "name" in str(r.url) for r in wiki.requests)
    entry = json.loads(log.read_text("utf-8"))
    assert (entry["words"], entry["site"]) == ("penicillin discovery", "en.wikipedia.org")


def test_what_is_shown_is_what_is_sent():
    wiki, seen = Wiki(), []
    searcher(wiki, lambda w, s: seen.append(w) or w).search("a\x1b[2K\u202e  b" + "c" * 400)
    assert seen == wiki.sent
    assert "\x1b" not in seen[0] and len(seen[0]) <= 300


@pytest.mark.parametrize("mode,asked", [("each", 3), ("first", 1), ("auto", 0)])
def test_approval_modes(mode, asked):
    calls = []
    s = searcher(Wiki(), lambda w, site: calls.append(w) or w, approval=mode)
    for w in ("one", "two", "three"):
        s.search(w)
    assert len(calls) == asked


def test_first_mode_asks_again_after_a_cancel():
    answers = iter([None, "two"])
    wiki = Wiki()
    s = searcher(wiki, lambda w, site: next(answers), approval="first")
    assert s.search("one") is None
    s.search("two")
    s.search("three")
    assert wiki.sent == ["two", "three"]


def test_no_way_to_ask_means_no_search():
    wiki = Wiki()
    with pytest.raises(SearchError, match="needs approval"):
        searcher(wiki).search("x")
    assert wiki.requests == []


def test_no_log_no_search(log):
    log.parent.write_text("a file where the folder should be")
    wiki = Wiki()
    with pytest.raises(SearchError, match="log"):
        searcher(wiki, approval="auto").search("x")
    assert wiki.requests == []


def test_log_can_be_turned_off(log):
    searcher(Wiki(), approval="auto", log_searches=False).search("x")
    assert not log.exists()


def test_wikipedia_can_tell_which_tool_is_calling():
    wiki = Wiki()
    searcher(wiki, approval="auto").search("x")
    assert all(r.headers["user-agent"].startswith("sdx-ws/") and "https://" in
               r.headers["user-agent"] for r in wiki.requests)


def test_links_to_other_sites_are_dropped():
    for url in ("https://evil.com/", "http://en.wikipedia.org/x", "https://en.wikipedia.org.evil.com/"):
        assert searcher(Wiki(url=url), approval="auto").search("penicillin") == []


@pytest.mark.parametrize("reply,text", [
    (httpx.Response(429, headers={"Retry-After": "7"}), "in 7 seconds"),
    (httpx.Response(500), "error 500"), (httpx.Response(200, text="<html>"), "can't be read"),
    (httpx.Response(200, json=[]), "can't be read"),
    (httpx.Response(200, json={"error": {"info": "bad search"}}), "bad search"),
])
def test_wikipedia_problems_are_explained(reply, text):
    with pytest.raises(SearchError, match=text):
        searcher(Wiki(reply=reply), approval="auto").search("x")


BUSY = httpx.Response(200, json={"error": {"code": "cirrussearch-too-busy-error", "info": "busy"}})


@pytest.mark.parametrize("problem,waited", [
    (BUSY, [5]), (httpx.Response(503), [5]), (httpx.Response(429, headers={"Retry-After": "7"}), [7])])
def test_busy_wikipedia_is_tried_again(problem, waited):
    wiki, answers = Wiki(), [problem]
    found = searcher(lambda r: answers.pop() if answers else wiki(r), approval="auto").search(
        "penicillin")
    assert found and waits == waited


def test_retries_stop():
    wiki = Wiki(reply=BUSY)
    with pytest.raises(SearchError, match="busy"):
        searcher(wiki, approval="auto").search("x")
    assert len(wiki.requests) == 3
    wiki = Wiki(reply=httpx.Response(429, headers={"Retry-After": "600"}))
    with pytest.raises(SearchError, match="600 seconds"):
        searcher(wiki, approval="auto").search("x")
    assert len(wiki.requests) == 1


def test_offline():
    def down(request):
        raise httpx.ConnectError("x", request=request)
    with pytest.raises(SearchError, match="internet connection"):
        searcher(down, approval="auto").search("x")


@pytest.mark.parametrize("bad", [
    {"language": "evil.com/"}, {"language": "en.evil"}, {"language": ""}, {"approval": "never"},
    {"results": 0}, {"results": True}, {"results": 2.5}, {"evidence_chars": 1}])
def test_bad_settings(bad):
    with pytest.raises(SettingsError):
        Settings(**bad)


@pytest.mark.parametrize("typed,sent", [
    ("y\n", ["penicillin"]), ("\n", ["penicillin"]), ("n\n", []), ("", []),
    ("what\ne\nmould\n", ["mould"])])
def test_search_command(monkeypatch, typed, sent):
    wiki = Wiki()
    monkeypatch.setattr(cli, "Searcher", lambda s, ask: Searcher(
        s, ask, _transport=httpx.MockTransport(wiki)))
    r = CliRunner().invoke(cli.app, ["search", "penicillin"], input=typed)
    assert wiki.sent == sent
    assert "en.wikipedia.org" in r.output
    if typed == "n\n":
        assert "Nothing was sent" in r.output
