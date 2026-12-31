# sdx-ws

A web research agent for open models that run on your own computer. It searches, works out what is
missing, searches again, then answers with real sources.

**In development.** Only the base is ready; see [PLAN.md](PLAN.md).

## Try it

You need Python 3.11+ and [Ollama](https://ollama.com).

```bash
ollama pull qwen2.5:7b
pip install -e .
sdx-ws check
```

`sdx-ws check` confirms that the model answers in the format the agent needs, and that it runs on your
computer. It does not search the web. The first run can be slow while the model loads.

## Settings

Settings come from `~/.sdx-ws/config.toml`, or a file you name with `--config`. Command options win over
the file.

```toml
model = "qwen2.5:7b"
backend = "ollama"      # a freeaiagent backend: ollama, llamafile, sdx...
local_only = true       # refuse any model that isn't on this computer
model_timeout = 180     # seconds to wait for one model reply
start_server = true     # start freeaiagent when needed, and stop it afterwards
# server_url = "http://127.0.0.1:7731"   # by default the running server is found for you
```
