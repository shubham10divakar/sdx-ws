import json
import sys
import time
from pathlib import Path
from typing import Optional

import typer

from . import __version__
from .agent import SearchAgent, Step
from .config import Settings, SettingsError
from .model import LocalModel, ModelError
from .search import Searcher
from .wikipedia import SearchError

app = typer.Typer(help="Web research agent for open, local models.", no_args_is_help=True,
                  pretty_exceptions_enable=False)


def _show_version(on: bool) -> None:
    if on:
        typer.echo(f"sdx-ws {__version__}")
        raise typer.Exit()


@app.callback()
def main(version: bool = typer.Option(False, "--version", callback=_show_version, is_eager=True,
                                      help="Show the version.")):
    # Article text can hold characters an older Windows terminal can't show.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def ask_in_terminal(words: str, site: str) -> str | None:
    typer.echo(f'\nSend this search to {site}?\n  "{words}"')
    while True:
        choice = typer.prompt("[y]es, [e]dit or [n]o", default="y").strip().lower()
        if choice in ("y", "yes"):
            return words
        if choice in ("n", "no"):
            return None
        if choice in ("e", "edit"):
            return typer.prompt("New search words")


def _show_step(step: Step) -> None:
    typer.echo(f"\nRound {step.round}: {step.query}")
    typer.echo(f"  Found:   {', '.join(step.found) or 'nothing new'}")
    if step.known:
        typer.echo(f"  Known:   {step.known}")
    if step.missing and not step.enough:
        typer.echo(f"  Missing: {step.missing}")
    typer.echo("  Enough to answer." if step.enough else "  Not enough yet.")


@app.command()
def ask(
    question: str = typer.Argument(..., help="The question to research."),
    show_steps: bool = typer.Option(False, "--show-steps", help="Show each round of the research."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Send searches without asking."),
    rounds: Optional[int] = typer.Option(None, help="Most searches to do, 1 to 10."),
    model: Optional[str] = typer.Option(None, help="Model to use, e.g. qwen2.5:7b."),
    backend: Optional[str] = typer.Option(None, help="freeaiagent backend, e.g. ollama."),
    language: Optional[str] = typer.Option(None, help="Wikipedia language, e.g. en or hi."),
    config: Optional[Path] = typer.Option(None, help="Settings file to use."),
):
    """Research a question on Wikipedia and answer it with sources."""
    try:
        s = Settings.load(config, model=model, backend=backend, language=language,
                          max_rounds=rounds, approval="auto" if yes else None)
        typer.echo(f"Working with {s.model} on this computer. This can take a minute..."
                   if s.local_only else f"Working with {s.model}. This can take a minute...")
        with SearchAgent(s, ask=ask_in_terminal, on_step=_show_step if show_steps else None) as a:
            answer = a.ask(question)
    except (SettingsError, ModelError, SearchError, ValueError) as e:
        typer.echo(f"Problem: {e}", err=True)
        raise typer.Exit(1)
    typer.echo(f"\n{answer.text}")
    listed = answer.sources or answer.read
    if listed:
        typer.echo("\nSources:" if answer.sources else "\nArticles read, but not cited:")
        for src in listed:
            typer.echo(f"  [{src.number}] {src.title}  {src.url}")
    if answer.stopped:
        typer.echo(f"\nThis may be incomplete: {answer.stopped}.")


@app.command()
def search(
    words: str = typer.Argument(..., help="What to search for."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Send without asking."),
    language: Optional[str] = typer.Option(None, help="Wikipedia language, e.g. en or hi."),
    config: Optional[Path] = typer.Option(None, help="Settings file to use."),
):
    """Search Wikipedia and show the best-matching passages. Uses no model."""
    try:
        s = Settings.load(config, language=language, approval="auto" if yes else None)
        with Searcher(s, ask_in_terminal) as searcher:
            found = searcher.search(words)
    except (SettingsError, SearchError) as e:
        typer.echo(f"Problem: {e}", err=True)
        raise typer.Exit(1)
    if found is None:
        typer.echo("Cancelled. Nothing was sent.")
        return
    if not found:
        typer.echo("Nothing relevant was found.")
        return
    for i, p in enumerate(found, 1):
        typer.echo(f"\n[{i}] {p.title}" + (f" > {p.section}" if p.section else ""))
        typer.echo(f"{p.url}\n{p.text}")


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
