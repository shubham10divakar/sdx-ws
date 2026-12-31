"""The connection to an open model, through a freeaiagent server."""
import json
import subprocess
import sys
import time
from typing import Any

import httpx2 as httpx
from freeaiagent.privacy import is_loopback
from freeaiagent.server import discover_port

from .config import Settings

# Older versions silently ignore local_only and JSON output.
MIN_FREEAIAGENT = (1, 4, 0)


class ModelError(RuntimeError):
    """The model can't be used, or didn't answer."""


def _version(text: str) -> tuple[int, ...]:
    parts = []
    for p in text.split(".")[:3]:
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts)


class LocalModel:
    """Sends chats to one model on one freeaiagent backend, with no fallback.

    Use it as a context manager, so a server it started is stopped again.
    """

    def __init__(self, settings: Settings | None = None, *, _transport=None):
        self.settings = settings or Settings()
        self.url = (self.settings.server_url or f"http://127.0.0.1:{discover_port()}").rstrip("/")
        local = is_loopback(self.url)
        if self.settings.local_only and not local:
            raise ModelError(
                f"Local-only is on, but the freeaiagent server {self.url} is not on this computer."
            )
        self._own_server = self.settings.start_server and not self.settings.server_url
        self._proc: subprocess.Popen | None = None
        # trust_env off: a system proxy must not see requests meant for this computer.
        self._http = httpx.Client(
            base_url=self.url, trust_env=not local, transport=_transport,
            timeout=httpx.Timeout(self.settings.model_timeout, connect=5),
        )
        self._ready = False

    def __enter__(self) -> "LocalModel":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    # ── server ───────────────────────────────────────────────────────────────

    def server_version(self) -> str | None:
        """The server's version, or None if nothing is answering."""
        try:
            # Not /health: that can make freeaiagent load its own default model.
            r = self._http.get("/openapi.json", timeout=5)
        except httpx.TransportError:
            return None
        try:
            info = r.json()["info"]
            title, version = info["title"], info["version"]
        except (ValueError, KeyError, TypeError):
            title = version = ""
        if title != "freeaiagent":
            raise ModelError(f"Something other than freeaiagent is answering at {self.url}.")
        return version

    def connect(self) -> str:
        """Make sure a recent enough server is running; return its version."""
        version = self.server_version()
        if version is None and self._own_server:
            version = self._start_server()
        if version is None:
            raise ModelError(
                f"freeaiagent is not running at {self.url}. Start it with: freeaiagent start"
            )
        if _version(version) < MIN_FREEAIAGENT:
            raise ModelError(
                f"The running freeaiagent server is version {version}, but 1.4.0 or later is "
                "needed. Update it with: pip install -U freeaiagent. Then restart the server."
            )
        self._ready = True
        return version

    def _start_server(self) -> str | None:
        port = str(httpx.URL(self.url).port)
        self._proc = subprocess.Popen(
            [sys.executable, "-m", "freeaiagent", "start", "--port", port],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and self._proc.poll() is None:
            if version := self.server_version():
                return version
            time.sleep(0.3)
        return None

    # ── chat ─────────────────────────────────────────────────────────────────

    def chat(self, messages: list[dict], *, schema: dict | None = None,
             max_tokens: int = 512, temperature: float = 0.0) -> str:
        """Return the model's reply; with ``schema``, JSON text in that shape.

        A reply that reaches ``max_tokens`` is cut off, so JSON can be incomplete.
        """
        if not self._ready:
            self.connect()
        s = self.settings
        body: dict[str, Any] = {
            "model": s.model, "backend": s.backend, "local_only": s.local_only,
            "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
        }
        if schema:
            body["response_format"] = {
                "type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}
        try:
            r = self._http.post("/v1/chat/completions", json=body)
        except httpx.TimeoutException as e:
            raise ModelError(
                f"'{s.model}' didn't answer within {s.model_timeout:g} seconds. It may still be "
                "loading, so try again, or raise model_timeout."
            ) from e
        except httpx.TransportError as e:
            raise ModelError(f"Lost the connection to freeaiagent: {e}") from e
        if r.status_code != 200:
            raise ModelError(self._explain(r))
        try:
            reply = r.json()
            text = reply["choices"][0]["message"]["content"]
            ran = reply["freeaiagent"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise ModelError("freeaiagent sent a reply that can't be read.") from e
        # Second check on the promise, in case the server got it wrong.
        if s.local_only and ran.get("local") is not True:
            raise ModelError("freeaiagent didn't confirm that the model ran on this computer.")
        if not isinstance(text, str):
            raise ModelError(f"'{s.model}' sent an empty reply.")
        return text

    def _explain(self, r) -> str:
        try:
            detail = r.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detail = ""
        if detail:
            text = detail if isinstance(detail, str) else json.dumps(detail)
            if "not confirmed" in text and self.settings.backend == "ollama":
                text += (f" If it just isn't installed, run: ollama pull {self.settings.model}. "
                         "Ollama's cloud models can't be used while local-only is on.")
            return text
        return (
            f"freeaiagent failed with error {r.status_code}. Check that '{self.settings.model}' is "
            f"installed for the '{self.settings.backend}' backend. If it is large, it may still "
            "be loading, so try again."
        )
