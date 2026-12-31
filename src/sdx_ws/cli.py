import json
import time
from pathlib import Path
from typing import Optional

import typer

from . import __version__
from .config import Settings, SettingsError
from .model import LocalModel, ModelError

app = typer.Typer(help="Web research agent for open, local models.", no_args_is_help=True,
                  pretty_exceptions_enable=False)


def _show_version(on: bool) -> None:
    if on:
        typer.echo(f"sdx-ws {__version__}")
        raise typer.Exit()


@app.callback()
def main(version: bool = typer.Option(False, "--version", callback=_show_version, is_eager=True,
                                      help="Show the version.")):
    pass


@app.command()
def check(
    model: Optional[str] = typer.Option(None, help="Model to use, e.g. qwen2.5:7b."),
    backend: Optional[str] = typer.Option(None, help="freeaiagent backend, e.g. ollama."),
    config: Optional[Path] = typer.Option(None, help="Settings file to use."),
):
    """Check that the model answers in the right format. Doesn't search the web."""
    try:
        s = Settings.load(config, model=model, backend=backend)
        with LocalModel(s) as m:
            typer.echo(f"freeaiagent {m.connect()} at {m.url}")
            typer.echo(f"Asking {s.model} on {s.backend}. The first time can be slow...")
            start = time.monotonic()
            text = m.chat(
                [{"role": "user", "content": "Is Paris the capital of France? Reply in JSON."}],
                schema={"type": "object", "properties": {"answer": {"type": "boolean"}},
                        "required": ["answer"]},
                max_tokens=40,
            )
            took = time.monotonic() - start
    except (SettingsError, ModelError) as e:
        typer.echo(f"Problem: {e}", err=True)
        raise typer.Exit(1)
    try:
        answer = json.loads(text)["answer"]
    except (ValueError, KeyError, TypeError):
        answer = None
    if not isinstance(answer, bool):
        typer.echo(f"Problem: {s.model} didn't answer in the right format: {text!r}", err=True)
        raise typer.Exit(1)
    typer.echo(f"Ready: {s.model} answered in the right format in {took:.1f} s.")
    typer.echo("The model ran on this computer." if s.local_only else
               "Local-only is off, so the model may run elsewhere.")
    if not answer:
        typer.echo("But it got an easy question wrong, so consider a larger model.")
