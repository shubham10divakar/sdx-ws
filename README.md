# sdx-ws

A web research agent for open models that run on your own computer. It searches, works out what is
missing, searches again, then answers with real sources.

**In development.** The model check and Wikipedia search work; the agent itself comes next. See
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

### Search Wikipedia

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
log_searches = true      # record sent searches in ~/.sdx-ws/searches.jsonl
# server_url = "http://127.0.0.1:7731"   # by default the running server is found for you
```
