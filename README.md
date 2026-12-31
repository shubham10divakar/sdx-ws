# sdx-ws

A web research agent for open models that run on your own computer. It searches, works out what is
missing, searches again, then answers with real sources.

**In development.** The research loop works, but its quality hasn't been measured yet. See
[PLAN.md](PLAN.md).

## Try it

You need Python 3.11+ and [Ollama](https://ollama.com).

```bash
ollama pull qwen2.5:7b
pip install -e .
sdx-ws check
```

`sdx-ws check` confirms that the model answers in the format the agent needs, and that it runs on your
computer. It does not search the web. The first run can be slow while the model loads.

### Ask a question

```bash
sdx-ws ask "Which medical school did the discoverer of penicillin attend?" --show-steps
```

The model writes a search, reads the results, decides what is missing and searches again, then answers
with source links. You approve each search first; add `--yes` to skip that. It takes about 10 to 30 seconds
on a graphics card with 12 GB of memory.

```python
from sdx_ws import SearchAgent

with SearchAgent(approval="auto") as agent:
    answer = agent.ask("Which medical school did the discoverer of penicillin attend?")
print(answer.text)
print(answer.sources, answer.complete, answer.stopped)
```

`approval="auto"` sends searches without asking. To decide in your own code, pass
`ask=lambda words, site: words`, and return `None` to refuse.

Small models make mistakes, so check the linked sources before you rely on an answer.

### Search Wikipedia only

```bash
sdx-ws search "Alexander Fleming medical school"
```

It shows the exact words and asks before sending them, then prints the best-matching passages with links.
No model is used. Add `--yes` to skip the question, or `--language hi` for another Wikipedia.

**What leaves your computer:** the approved search words and the articles requested, along with your IP
address and the name of this tool. Each search is also recorded in `~/.sdx-ws/searches.jsonl`, on your
computer only.

## Settings

Settings come from `~/.sdx-ws/config.toml`, or a file you name with `--config`. Command options win over
the file.

```toml
model = "qwen2.5:7b"
backend = "ollama"      # a freeaiagent backend: ollama, llamafile, sdx...
local_only = true       # refuse any model that isn't on this computer
model_timeout = 180     # seconds to wait for one model reply
start_server = true     # start freeaiagent when needed, and stop it afterwards
language = "en"          # which Wikipedia to search
approval = "each"        # ask before each search, only the "first", or never ("auto")
results = 3              # articles to read per search (1 to 10)
evidence_chars = 4000    # text to keep per search
max_rounds = 4           # searches per question (1 to 10)
time_limit = 180         # seconds; no new search starts after this
context_tokens = 4096    # text the model can hold; higher only if your model server allows it
log_searches = true      # record sent searches in ~/.sdx-ws/searches.jsonl
# server_url = "http://127.0.0.1:7731"   # by default the running server is found for you
```
