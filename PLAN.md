# sdx-ws plan

A pip-installable web research agent for open, local models. It searches, works out what is missing,
searches again, then answers with real sources.

**Status:** building v0.1, one step at a time. Not on PyPI yet.

## How it works

```
 question
    |
 PLAN      the model writes the first search
    |
 SEARCH    you approve it -> Wikipedia -> relevant passages -> numbered evidence  <--+
    |                                                                                |
 REASON    the model returns {missing, enough, next_query} ------- not yet ----------+
    |  enough, or a limit is hit
 ANSWER    from the evidence only; the code adds the source links
```

The loop stops when the evidence is enough, or at a limit: 4 rounds, a time limit, a repeated search, or
nothing new found. If it stops at a limit, the answer says that the evidence is incomplete.

## Decisions

- **Plain Python loop,** no LangChain or LangGraph. The install stays light, and the code that sends data
  out stays easy to check.
- **Models run through [`freeaiagent`](https://pypi.org/project/freeaiagent/) 1.4.0 or later,** which
  handles Ollama and its own built-in models. Default: `qwen2.5:7b` on Ollama.
- **Local only by default.** `sdx-ws` refuses versions of `freeaiagent` that would ignore this setting, and
  checks in every reply that the model ran on this computer.
- **You approve each search by default,** because the model writes the search words. Every search sent is
  logged on your computer.
- **Wikipedia only in v0.1.** It needs no key, but can't answer news or price questions.
- **Passages, not just introductions.** The introduction of an article often lacks the fact needed, so the
  code picks the paragraphs that match the question and the search. The introduction of the
  best-fitting article is always included, because a matching paragraph deep inside can be out of date.
- **The code guards the loop,** because small models slip. It keeps evidence within the model's memory with
  a fair share for each search, asks once more when the model gives up early, and removes links and source
  numbers that the model made up.
- **Known gap:** Wikipedia's plain text leaves out tables and info boxes, so facts found only there are
  missed.
- **Sources come from the search results,** never from the model.

## Settings

From `sdx-ws.toml`, command options or Python: model, backend, language, rounds, time limit, results per
search, evidence size, approval mode (`each`, `first`, `auto`) and local only.

## Safety

- Web text is untrusted. It can skew an answer or the next search words, but the model can only choose
  search words. It can't open links or run anything.
- Local only covers the model. Approved search words still go to Wikipedia, along with your IP address.

## Steps

- [x] **1. Base:** package, settings, connection to `freeaiagent`, and `sdx-ws check`
- [x] **2. Search:** Wikipedia, relevant passages, approval and the local log, and `sdx-ws search`
- [x] **3. Loop:** plan, search, reason, answer; `sdx-ws ask`, `--show-steps` and the Python API
- [ ] **4. Hard cases:** broken or cut-off JSON, no results, offline, and fake instructions in web pages
- [ ] **5. Comparison:** one search against the loop on 20 questions, for correctness and time. If the loop
      doesn't win, rethink it
- [ ] **6. Release:** README, then PyPI once the owner approves

**Later:** full web search with Tavily and the user's own key, a server mode, and a phone version.
